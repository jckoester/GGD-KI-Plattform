# Chat & Streaming

## Request-Struktur

Der Frontend-Client sendet `POST /api/chat` mit JSON-Body. Der Endpunkt
gibt eine `StreamingResponse` mit `Content-Type: text/event-stream` zurück.

**Request (Frontend → Backend):**
```json
{
  "messages": [
    { "role": "user", "content": "Erkläre mir die Fotosynthese." }
  ],
  "conversation_id": "uuid-oder-null",
  "model_id": "chat-standard",   // Name aus der LiteLLM-Config, nicht die Anbieter-ID
  "assistant_id": 3,
  "is_test": false,              // Testchat aus dem Assistenten-Editor
  "subject_id": 6,               // nur bei neuer Konversation
  "group_id": 12,                // nur bei neuer Konversation; nur eigene Gruppen
  "stunde_node_id": "uuid"       // nur bei neuer Konversation: Stundenbezug (0.15)
}
```

`messages` enthält den **ganzen Verlauf**, wie ihn die Oberfläche zeigt — das Backend lädt
ihn nicht aus der Datenbank. Die letzte Nachricht ist die neue Frage; nur sie wird
gespeichert.

Multimodaler Inhalt (Dateianhänge) wird als Liste in `content` kodiert:
```json
"content": [
  { "type": "text", "text": "Was steht auf dieser Seite?" },
  { "type": "image_url", "image_url": { "url": "data:image/png;base64,..." } }
]
```

## Ablauf im Backend (`app/chat/router.py`)

```
POST /chat
  1. JWT prüfen, Drossel (`rate_limit("chat")`), Anhang-Limit je Nachricht
  2. Neue Konversation: Assistent laden und Sichtbarkeit prüfen, Gruppe und Stundenbezug
       prüfen, Konversation anlegen.
     Bestehende: laden (nur eigene); Assistenten- oder Modellwechsel auflösen.
  3. Krisen-Erkennung auf der neuen Nachricht (lokal, blockiert nicht; ADR-008 Teil 3)
  4. Kontext aus dem Kontextspeicher (`kontext_fuer_frage`)
  5. Systemnachrichten zusammensetzen: schulweiter Guardrail-Prompt, Hintergrund-
       dokumente des Assistenten, `compose_system_content` (Präambel, Stufe, Stundenbezug,
       Kontext, Assistenten-Prompt), Ausgabeformat, ggf. Hausversuchs- und Krisen-Anweisung
  6. Verlauf aus der Anfrage anhängen
  7. Werkzeuge ermitteln (`tools_for`) — nur, wenn das Modell Function-Calling kann
  8. Erste Anfrage an LiteLLM (stream=True, `user` = Pseudonym, Virtual Key der Person).
       Abgelehnt → HTTPException (Budget: 429 mit lesbarem Satz), stumm → 504.
  9. Neue Konversation committen, Titelgenerierung parallel starten
 10. Strom an den Browser weiterreichen — mit Werkzeugrunden (s. u.)
 11. Titel abwarten (max. 3 s) → `event: title`
 12. Konversation und Nachrichten speichern (`_persist`) → `event: kontext`, `event: message`
 13. Kostennachtrag im Hintergrund starten (`kosten_nachtrag`), dann ggf. `event: fehler`,
       zuletzt `[DONE]`
```

### Datenbankverbindungen: keine über ein Warten (seit 0.88.3)

Eine `AsyncSession` hält ihre Verbindung vom ersten Lesen bis `commit`/`rollback`. Ein Chat wartet
oft Sekunden — auf das Modell, die Einbettung der Frage, einen Klassifikator, ein Werkzeug. Hält er
dabei seine Verbindung, ist der Pool bei vielen gleichzeitigen Chats erschöpft: Anfragen warten bis
zum Pool-Timeout und enden mit HTTP 500 (Lastprobe 10.12.2026: ab dem 16. gleichzeitigen Chat).

**Regel: Vor jedem Warten auf etwas außerhalb der Datenbank wird die Verbindung abgegeben** —
mit `app.db.session.freigeben(db)` (committet eine offene Transaktion; ohne offene tut es nichts).
Die Sitzung holt sich beim nächsten Zugriff von selbst eine neue.

| Wo | Worauf gewartet wird |
|---|---|
| `_vor_dem_warten()` in `_chat` | Einbettung der Frage (über `kontext_fuer_frage(vor_dem_warten=…)`), Klassifikator der Aufgaben-Weiterleitung, erstes Wort des Modells |
| Anfang von `_folgeanfrage` | nächste Runde nach einer Funktionsrunde |
| vor `aiter_lines` | der Strom des Modells |
| vor Titel und Vorschlag | die beiden Hintergrundaufgaben am Ende |
| `assistants/vorschlag.py` | der Klassifikator des Assistenten-Vorschlags (eigene Sitzung) |

- **Neue Konversation:** Sie wird beim ersten `_vor_dem_warten()` gespeichert und gilt als „zu
  verwerfen“ (`_NeueKonversation`), bis der Strom beginnt. Scheitert der Aufruf vorher, löscht der
  Chat sie wieder — sonst bliebe eine leere Konversation stehen. Hat die Krisen-Erkennung sie
  schon gespeichert, bleibt sie mit ihrem Flag.
- **Buchungen aus eigenem Pool.** `systemkonto.verbuche` bucht die Kosten der Systemmodelle aus
  `BuchungSessionLocal` (2 Verbindungen, kein Überlauf). Käme die Buchung aus dem Pool der
  Anfragen, wartete unter Last jede Anfrage, die selbst eine Verbindung hält, auf eine zweite —
  eine Selbstblockade bis zum Timeout, und die Buchung ginge verloren. Wer eine weitere Sitzung
  innerhalb einer Anfrage öffnet, prüft dieselbe Frage.
- **Wächter:** `tests/integration/test_chat_haelt_keine_verbindung.py` prüft an der echten Sitzung,
  dass beim Absenden, im Strom, nach einer Funktionsrunde und beim Warten auf die Einbettung keine
  Transaktion offen ist; `test_assistent_vorschlag.py::test_klassifikator_ohne_verbindung` dasselbe
  für den Vorschlag. Messen: [Lastprobe](lastprobe.md).

Drei Response-Header begleiten den Stream:

| Header | Inhalt |
|--------|--------|
| `X-Conversation-Id` | UUID der Konversation (neu oder bestehend) |
| `X-Model-Id` | Tatsächlich verwendetes Modell für diese Antwort |
| `X-Assistant-Id` | ID des aktiven Assistenten (leer wenn keiner) |

Das Frontend kann die URL aktualisieren, bevor der erste Token eintrifft, und den Modell-/Assistent-Wechsel im UI anzeigen.

## Modellwahl (`app/chat/modellwahl.py`, seit 0.51)

Welches Modell eine Antwort schreibt, entscheiden drei Stellen nacheinander:

1. **Wer darf wählen.** `wahl_im_assistenten(model_id, user, assistant_id)`: Bei aktivem
   Assistenten zählt ein mitgeschicktes `model_id` nur, wenn `darf_im_assistenten_waehlen`
   gilt (`"teacher" in roles` — Admins eingeschlossen, die Vorschau nicht, ihr Token trägt
   `["student"]`). Sonst wird es **still verworfen** und ins Log geschrieben, nicht ins Audit.
   Ohne Assistenten gilt `model_id` für alle Rollen wie bisher.
2. **Vorliebe bei neuen Chats.** `vorliebe_anwenden` läuft nur bei einer neuen Konversation
   **ohne** `model_id`. Freier Chat → `modell_frei`; Assistent, der plant (`plant()` in
   `app/assistants/sichtbarkeit.py`) → `modell_planung`, auch gegen ein fest gesetztes Modell
   des Assistenten; andere Assistenten → keine Vorliebe. Ist die Vorliebe nicht mehr
   freigeschaltet oder kann sie keine Funktionen aufrufen, bleibt es bei der Vorgabe, und das Backend sendet `event: modell_hinweis`.
   Eine bestehende Konversation behält ihr Modell — auch wenn derselbe Assistent erneut
   mitgeschickt wird.
3. **⚙-Pflicht.** `fehlen_funktionen`: Ein **gewähltes** Modell ohne
   `supports_function_calling` bei einem Assistenten mit `tool_groups` → 403 mit
   `braucht_funktionen_text`. Das eigene Modell des Assistenten wird nie abgewiesen; `None`
   (Angabe fehlt in der LiteLLM-Config) gilt als unbekannt und sperrt nicht.

Danach greift wie immer die Freischaltungsmatrix (`/settings/models`).

**Vorlieben speichern.** `PATCH /preferences` prüft `modell_frei` und `modell_planung` mit
`pruefe_bevorzugtes_modell`: nur Lehrkräfte, kein ausgeblendetes Präfix
(`MODEL_PICKER_HIDDEN_PREFIXES`), freigeschaltet, für `modell_planung` mit Funktionen. Ein
leerer Wert entfernt den Schlüssel (`patch_preferences(..., entfernen=...)`); gelesen wird über
`bevorzugte_modelle()` in `app/preferences/service.py`.

**Frontend.** `src/lib/modellwahl_chat.js` spiegelt die Regeln für den Wähler:
`startModellFrei` (Vorliebe → zuletzt gewählt → Vorgabe), `startModellAssistent`,
`modelleFuerAssistent` (bei Fähigkeiten nur ⚙), `zuSendendesModell` (der Eintrag „wie der
Assistent“ schickt kein `model_id`) und die Kostenschätzung `kostenMitAssistent` aus
`token_zusatz`/`token_dokumente` der Assistentenliste und `usd_je_eingabetoken` der
Modellliste. Die Liste der Planungs-Fähigkeiten (`PLANUNGS_FAEHIGKEITEN`) prüft ein
Wächtertest gegen das Backend.

Tests: `tests/integration/test_chat_modellwahl.py`, `tests/unit/test_modellwahl.py`,
`frontend/src/lib/modellwahl_chat.test.js`.

## Aufgaben-Weiterleitung (`app/chat/aufgabe.py`)

Im freien Schüler-Chat entscheidet je Zug ein Klassifikator, ob an einer Aufgabe gearbeitet wird;
dann antwortet `AUFGABE_ZIEL_MODEL` statt `CHAT_DEFAULT_MODEL` (Plan „Freier Schüler-Chat
Lösungsvorgriff“, 7a; Begründung und Messungen dort).

- **Bedingung** (`_weiterleitung_moeglich`): `aufgabe.eingeschaltet()`, Rolle Schüler:in ohne
  Lehrkraft (die Vorschau zählt mit), kein Testchat, kein Assistent, und das bis dahin bestimmte
  Modell ist `CHAT_DEFAULT_MODEL`. Eine Freigabe des Zielmodells wird nicht geprüft.
- **Zeitlicher Ablauf:** Der Task startet nach der Modellfreigabe-Prüfung, vor der
  Krisen-Erkennung, und läuft neben Vorab-Suche und Systemtext. Gewartet wird erst unmittelbar
  vor `litellm_payload["model"]`. Die Zeitgrenze steckt im Task (`asyncio.wait_for` in
  `urteilen`); `urteilen` wirft nie.
- **Eingabe:** neue Nachricht, erste Nutzernachricht (ab dem zweiten Zug), letzte Antwort gekürzt
  auf 600 Zeichen — aus `request.messages`. Dazu die Zeile „Die vorige Nachricht war eine
  Aufgabe.“, wenn eine der letzten **zwei** sichtbaren Antworten weitergeleitet war
  (`_vorige_weitergeleitet` mit `aufgabe.VORIGE_FENSTER`, eine Abfrage auf
  `messages.weitergeleitet_von`; eine gerade ersetzte Antwort zählt nicht). Der Text verlangt
  dann für „keine Aufgabe“ einen klar anderen Gegenstand — sonst kippte eine Kette von Folgezügen
  nach einer begleitenden Antwort zu Small (Lauf 9b). Bis 0.76 zählte nur die letzte Antwort; ein
  einziger Folgezug bei Small riss die Kette dann (Lauf 11, N3 w3). Offline prüfen lässt sich das
  mit `aufgabe_klassifikator_messung.py --kette` (Zug für Zug mit den eigenen Urteilen,
  `simuliert: small` für einen Ausrutscher). Nachricht ohne Text (nur Bild): ohne Aufruf zum Ziel.
- **Strenge Regel bei laufender Aufgabe (seit 0.77):** Der Klassifikator antwortet zusätzlich mit
  `anderes_thema`. Ging die **direkt** vorige Antwort ans Ziel (`_vorige_weitergeleitet` →
  `"direkt"`), bleibt der Zug dort, außer `anderes_thema: true` (`aufgabe.entscheide`, Grund
  `kette`). Kommt der Hinweis nur aus der Antwort davor (`"davor"`), entscheidet `aufgabe` wie
  bisher — sonst hielte eine zweite Wissensfrage nach einem Themenwechsel die erste für die
  Aufgabe. Anlass: Bestätigungsfragen („25 % sind doch ein viertel oder?“) galten trotz Hinweis
  als Wissensfrage, Small rechnete vor (Lauf 13). Preis: Klassifikator im Median etwa 0,2 s
  länger.
- **Sichere Seite:** Zeitgrenze, Fehler und unlesbare Antwort gehen an das Zielmodell.
- **Gespeichert:** `Message.model` ist das antwortende Modell, `Message.weitergeleitet_von` das
  Ausgangsmodell (Migration 0113); `Conversation.model_used` bleibt unverändert — sonst stünde der
  Wähler nach dem Neuladen auf dem Zielmodell und hielte die Konversation dort.
- **Kopfzeilen:** `X-Model-Id` (antwortend) und `X-Model-Gewaehlt` (gewählt). Die Oberfläche
  vergleicht für den Trenner „Modell: …“ das gewählte Modell (`frontend/src/lib/chat_trenner.js`):
  Ein Wechsel durch die Weiterleitung zeigt keinen, ein selbst gewählter schon.
- **Beobachtung:** eine Log-Zeile je Zug mit `large`, `grund` und Dauer (nie die Nachricht);
  `vorab_debug.aufgabe` außerhalb der Produktion mit dem `bezug` des Klassifikators.
- **Messen:** `backend/scripts/aufgabe_klassifikator_messung.py` (offline, Prüfsatz
  `szenarien/aufgabe_klassifikator.yaml`) benutzt Systemtext und Lesefunktionen aus
  `app/chat/aufgabe.py` — eine Änderung am Text gehört vorher dort gemessen.

⚠️ In Unit-Tests ist die Weiterleitung über `tests/unit/conftest.py` ausgeschaltet. Die Bedingung
liest die Einstellungen in `app.chat.aufgabe`, nicht im Router: Viele Tests ersetzen
`app.chat.router.settings` durch ein `MagicMock`, dessen Attribute wahr sind.

Tests: `tests/unit/test_chat_aufgabe.py`, `tests/unit/test_chat_aufgabe_weiterleitung.py`,
`tests/integration/test_aufgabe_vorige.py`, `frontend/src/lib/chat_trenner.test.js`.

## SSE-Eventformat

Alle Events folgen dem Standard-SSE-Format (`event: <typ>\ndata: <json>\n\n`). Die
Ereignisgrenze ist die Leerzeile: Ein Block ohne `event:`-Zeile ist ein Token.

| Event | Daten | Wann |
|-------|-------|------|
| `crisis` | fertige Hilfe-Kontakte aus `help_resources.yaml` | als Erstes, wenn die Krisen-Erkennung ein Banner verlangt |
| *(kein Event-Typ)* | OpenAI-Delta-JSON | Token vom Modell (durchgeleitet) |
| `phase` | `{"phase": "denkt", "runde": 1, "text": "Denkt nach", "werkzeug": …}` | bis zum ersten Wort (seit 0.68, s. „Anzeige bis zum ersten Wort“) |
| `tool_status` | `{"tool": "finde_stunde", "round": 1}` | vor jedem Werkzeugaufruf; die Oberfläche wertet es nicht aus, Messskripte schon (`chat_probe.py`). Fällt weg, sobald sie `phase` lesen |
| `image` | `{"image_id", "size", "bildart", "provider_model", "prompt"}` | ein Werkzeug hat ein Bild erzeugt |
| `bezug` | `{"group_id", "subject_id", "stunde_node_id"}` | ein Werkzeug hat Stunde oder Gruppe gesetzt (`waehle_stunde`) |
| `modell_hinweis` | `{"detail": "Dein bevorzugtes Modell …", "modell": "chat-komplex"}` | neuer Chat: die Vorliebe ließ sich nicht anwenden (s. „Modellwahl“) |
| `title` | `{"title": "Fotosynthese erklärt"}` | neuer Titel, sofern er binnen 3 s kam |
| `kontext` | `{"bausteine": [...]}` | nach dem Speichern: die Bausteine, die beim Antworten vorlagen |
| `message` | `{"message_id": "uuid"}` | nach dem Speichern — belegt später die Herkunft gespeicherter Diagramme |
| `fehler` | `{"detail": "Der KI-Dienst hat zu lange …"}` | Strom abgerissen oder Folgeanfrage abgelehnt (s. u.) |
| *(kein Event-Typ)* | `[DONE]` | Stream beendet; alles ist gespeichert |
| *(Kommentar)* | `: lebenszeichen` | nach je 15 s Stille (seit 0.88.4, s. u.); jeder SSE-Leser übergeht es |

Ein Ereignis `cost` sendet das Backend nicht mehr (seit 09/2026, s. „Kosten").

Der Frontend-Client (`frontend/src/lib/api.js`) verarbeitet die Events als
async generator und liefert vereinheitlichte Objekte:

```js
// Yield-Typen von streamChat():
{ type: 'start',   conversationId: '...', model: '...', assistantId: 3 }  // aus Response-Headern
{ type: 'crisis',  crisis: {...} }
{ type: 'image',   image_id, size, bildart, provider_model, prompt }
{ type: 'bezug',   groupId, subjectId, stundeId }
{ type: 'modell_hinweis', detail: '...', modell: '...' }
{ type: 'phase',   phase: 'denkt', text: 'Denkt nach', runde: 1, werkzeug: null }
{ type: 'title',   title: '...' }
{ type: 'kontext', bausteine: [...] }
{ type: 'message', message_id: '...' }
// alle anderen Yields: direkt der Token-String
// `fehler` wirft ApiError(504, detail) — Text und Nachrichten-ID sind dann schon da
```

Das `start`-Event enthält neben `conversationId` auch `model` und `assistantId`.
`+page.svelte` nutzt diese Werte, um bei einem Modell- oder Assistent-Wechsel einen
`role: 'change'`-Trenner in das `messages`-Array einzufügen (gefiltert aus `apiMessages`,
sichtbar im UI als horizontale Linie mit Label).

## Anzeige bis zum ersten Wort (seit 0.68)

Plan `Plaene/Denk-Animation-BG-Plan.md`, Messung `Plaene/Messungen-Wartezeit/`.

**Ereignis `phase`** (`app/chat/phase.py`):
- `denkt`: beim ersten Denk-Chunk einer Runde (`delta.reasoning_content` oder `reasoning`), solange die Runde noch keinen Text hat. Ab Runde 2 schon vor der Folgeanfrage, sonst bliebe bei einem Modell ohne Denken „Werkzeug läuft“ stehen.
- `werkzeug_vorbereitet`: beim ersten Namen eines Funktionsaufrufs. Die Argumente können danach lange dauern (bis 42 s beim Curriculum-Assistenten).
- `werkzeug_laeuft`: vor der Ausführung.
- Dieselbe Phase zweimal hintereinander wird nicht gesendet. Der Inhalt des Denkens geht nie mit.
- `text` ist der Satz für die Anzeige, aus `WERKZEUG_TEXTE` (je Werkzeug), sonst `FAEHIGKEIT_TEXTE`, sonst „Arbeitet an der Antwort“. Ohne Subjekt, nie in der 1. Person, nie der Funktionsname. Wächter `tests/unit/test_chat_phase.py`: Ein neues Werkzeug ohne Text lässt ihn scheitern.
- `werkzeug` ist der Funktionsname. Er wird nicht angezeigt; die Oberfläche braucht ihn nur für die Schwelle bei Bildern.

**Vor dem Strom** kann das Backend nichts melden: Vorarbeit und die Kopfzeilen der ersten LiteLLM-Anfrage liegen vor `StreamingResponse`. Gemessen: Vorarbeit 0,2 s, LiteLLM rund 1 s, das erste Denken kommt mit dessen Kopfzeilen. Die Oberfläche zeigt bis dahin „Antwort wird vorbereitet“ (Entscheidung F1 a).

**Oberfläche:**
- `lib/chat_phase.js` (rein): `beginnen`, `weiter`, `anzeige`. Die Anzeige erscheint 0,5 s nach dem Absenden bzw. dem letzten Wort. Den Hinweis auf Stopp gibt es nach 25 s, bei `generate_image` nach 45 s.
- `AntwortPhase.svelte` zeigt Punkte und Text und führt die eigene Uhr; mit `prefers-reduced-motion` stehen die Punkte still. `role="status"`.
- Chatseite und Editor-Testchat führen den Zustand und reichen ihn als `phase` an `MessageBubble`.
- ⚠️ Die Chatseite hängt unbekannte Stücke aus `streamChat` als Text an. Ein neues Ereignis muss dort ausdrücklich übergangen werden (wie `phase`).

**Zeitmarken:** Je Zug schreibt `chat()` eine Logzeile `Chat-Zeiten` (`app/chat/zeiten.py`): `vorarbeit`, `litellm_kopf`, `strom`, `erstes_denken`, `erster_aufruf`, `erstes_wort`, `ende` (Sekunden ab Eingang), dazu `runden`, `modell`, `assistent`. Inhalte und Pseudonym stehen nicht darin. Außerhalb der Produktion gehen die Marken auch über `vorab_debug.zeiten`; `chat_probe.py` misst zusätzlich `t_kopf`.

## Werkzeugrunden, Rundenlimit, Abbruch

Ruft das Modell ein Werkzeug, führt der Router es aus und schickt das Ergebnis in einer neuen
Anfrage zurück — höchstens `_MAX_TOOL_ROUNDS` (6) Mal je Zug.

**Rundenlimit.** Die Anfrage nach dem letzten erlaubten Aufruf geht mit
`tool_choice: "none"` hinaus und endet mit einer eigenen `user`-Nachricht
(`_RUNDENLIMIT_HINWEIS`): antworten mit dem, was da ist, und sagen, was offen blieb.

- Der Hinweis ist nötig, weil gpt-oss-120b `tool_choice: "none"` übergeht — ebenso einen
  Hinweis im Werkzeugergebnis.
- `tools` bleibt in der Anfrage: Ohne sie lehnt LiteLLM für Anthropic jeden Verlauf mit
  Werkzeugaufrufen ab.
- Als `system`-Nachricht lehnt Qwen die Anfrage ab.
- Ruft das Modell trotzdem ein Werkzeug (gpt-oss: etwa einer von acht Fällen), wird nichts
  ausgeführt und dieselbe Anfrage **einmal** wiederholt.

Die Messwerte stehen im Kommentar am Hinweis.

**Text aus mehreren Runden.** Schreibt das Modell schon vor einem Werkzeugaufruf Text
(Anthropic tut das: „Ich suche deine Chemie-Stunde …"), beginnt der Text der nächsten Runde
als eigener Absatz (`_rundentrenner`). Der Trenner geht als gewöhnliches Token hinaus und
steht ebenso in der gespeicherten Nachricht.

**Erfundener Werkzeugname.** Nennt das Modell ein Werkzeug, das es nicht gibt (gemessen:
`find_stunde` statt `finde_stunde`), bekommt es als Ergebnis die verfügbaren Namen und kann
sich verbessern (`_unbekanntes_werkzeug`). Die Runde zählt gegen das Limit.

**Lese-Timeout.** `_LITELLM_TIMEOUT` begrenzt die Pause zwischen zwei Teilen des Stroms
(`read`, 180 s), nicht die Dauer der Antwort. Bei Text lag die längste Pause unter 1 s, auch
bei denkenden Modellen — das Denken kommt gestreamt. Die Argumente eines Funktionsaufrufs
dagegen kommen in einem Stück, und bis dahin steht der Strom: gemessen 42 s für rund
1 500 Tokens (`chat-komplex`, 16.11.2026). Bis 0.45 lag die Grenze bei 60 s; große Stapel des
Curriculum-Assistenten rissen sie.

**Lebenszeichen (seit 0.88.4).** Solange der Strom steht — Argumente eines Funktionsaufrufs,
ein laufendes Werkzeug, ein Bild —, kommt beim Browser nichts an. Jeder Proxy dazwischen
kann eine solche Verbindung schließen; ein nginx tut es nach 60 s (`proxy_read_timeout`).
Am 10.12.2026 brach ein äußerer nginx so zwei Antworten nach je 98 s ab, die Oberfläche
zeigte nur „network error“. Deshalb geht nach je 15 s Stille ein SSE-Kommentar
`: lebenszeichen` hinaus (`app/chat/lebenszeichen.py`). `generate()` läuft dafür in einer
eigenen Aufgabe und reicht seine Teile über eine Warteschlange an `mit_lebenszeichen`; schließt
der Browser, bricht der Leser die Aufgabe ab, und der Abbruch kommt dort wie bisher als
`CancelledError` an (s. u.). Wächter: `tests/unit/test_lebenszeichen.py`.

**Abbruch.** Reißt der Strom (Timeout, Verbindungsabbruch) oder lehnt LiteLLM eine
Folgeanfrage ab (etwa Budget mitten im Zug erschöpft), endet der Zug mit dem, was bis dahin
da ist: Text, Werkzeugergebnisse und Kosten werden wie sonst gespeichert, die ID einer
abgerissenen Runde geht mit in den Kostennachtrag. Danach folgt `event: fehler` mit einem
lesbaren Satz — bei erschöpftem Budget mit demselben wie vor dem Strom. Den Fehlerkörper des
Proxys gibt es nur im Log. Fällt der Timeout schon vor dem ersten Byte, antwortet
`POST /chat` mit 504 und demselben Satz.

## Kosten

**Ein Chat-Zug besteht aus mehreren LLM-Anfragen:** je Werkzeugrunde eine, dazu die
Titelgenerierung. Alle laufen über den Virtual Key der Nutzer:in und belasten deren
Budget, also werden alle abgerechnet — der Router sammelt eine Request-ID je Anfrage,
`_kosten_des_zuges` summiert ihre SpendLogs.

**Der Stream wartet darauf nicht.** Die Nachricht wird mit `cost_status = 'ausstehend'`
gespeichert; `kosten_nachtrag.nachtragen` holt die Beträge im Hintergrund und schreibt sie
nach. Die Oberfläche fragt nach 3 und 10 Sekunden `GET /conversations/{id}/costs` ab.
Bildkosten stehen im Antwortkopf und gehen sofort mit in die Nachricht.

LiteLLM schreibt die SpendLogs asynchron. Gemessen am 30.08.2026, wann eine Buchung
abrufbar ist:

| Anfrageart | verfügbar nach |
|---|---|
| ohne Streaming, kurz | 3,0 s |
| mit Streaming, kurz | 12,6 s |
| mit Streaming, lange Antwort | 6,1 s |

Deshalb fragt der Nachtrag **gestaffelt** nach — nach 1, 2, 4 und 8 Sekunden
(`_SPEND_LOG_WARTEZEITEN`) — und hört auf, sobald alle Anfragen des Zuges abgerechnet sind.

⚠️ Die **letzte** Runde ist systematisch am gefährdetsten: Sie endet zuletzt, hat also am
wenigsten Zeit — und trägt als Eingabe den gesammelten Kontext, ist also die teuerste.
Fehlt eine Buchung, fehlt meist die größte.

Was gefunden wurde, steht im Log:

```
INFO Kosten nachgetragen für Nachricht …: 4 von 4 Anfragen, Summe 0.000951 (vollstaendig)
```

Bleibt es bei einer Teilsumme, ist `3 von 4` der Hinweis darauf, und `cost_status` wird
`unvollstaendig` — eine Summe allein verrät nicht, ob sie vollständig ist.

## Konversationstitel

Bei einer **neuen** Konversation, deren erste Nachricht länger als 20 Zeichen ist, startet
parallel zum Stream eine Titelgenerierung (`_generate_title`) mit dem Modell aus
`TITLE_MODEL`. Sie schreibt den Titel selbst in die Datenbank. Das Backend wartet nach dem
Antworttext höchstens 3 Sekunden darauf; kommt er rechtzeitig, geht er als `event: title`
