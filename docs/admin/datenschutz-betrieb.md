# Datenschutz & Betrieb

## Pseudonymisierungskonzept

Der Schutz personenbezogener Daten ist in der Architektur der Plattform
verankert — nicht als nachträgliche Maßnahme.

**Ablauf:**

1. Der SSO-Provider übermittelt beim Login eine eindeutige Nutzer-ID (`external_id`).
2. Das Backend berechnet daraus mittels HMAC-SHA256 und `SCHOOL_SECRET` ein
   Pseudonym: `pseudonym = HMAC-SHA256(SCHOOL_SECRET, external_id)`.
3. Alle weiteren Vorgänge — Datenbankeinträge, LiteLLM-Anfragen, Kostenerfassung —
   verwenden ausschließlich das Pseudonym.
4. Externe KI-Anbieter erhalten nur den Gesprächsinhalt und das Pseudonym
   als technische Nutzer-ID. **Name, E-Mail-Adresse und Klasse verlassen den
   Schulserver nie.**

Die Zuordnung `Pseudonym ↔ externe Nutzer-ID` existiert nur auf dem Schulserver
und wird nirgendwo persistent gespeichert — sie lässt sich jederzeit neu berechnen,
solange `SCHOOL_SECRET` unverändert ist.

## SCHOOL_SECRET — kritischer Konfigurationswert

`SCHOOL_SECRET` ist der einzige Schlüssel, der zur De-Anonymisierung benötigt wird.

- **Niemals nach der Inbetriebnahme ändern.** Würde der Schlüssel geändert,
  wären alle bestehenden Pseudonyme ungültig: Nutzerkonten und Gesprächsverläufe
  könnten keiner Person mehr zugeordnet werden.
- Den Schlüssel sicher aufbewahren (z. B. im Passwortmanager der Schule).
- Bei einem Verlust des Schlüssels ist eine De-Anonymisierung nicht mehr möglich.

## Was externe Anbieter erhalten

| Übertragen | Nicht übertragen |
|------------|-----------------|
| Gesprächsinhalt (Prompts, Antworten) | Name |
| Pseudonym als technische Nutzer-ID | E-Mail-Adresse |
| Gewähltes Modell | Klasse / Jahrgang |
| | IP-Adresse der Nutzerin |

**Assistenten-Vorschlag (seit 0.24):** Für den Klassifikator (`VORSCHLAG_MODEL`) geht die
Schülernachricht ein zweites Mal an einen Anbieter — über den Proxy, mit dem **Systemschlüssel**
statt des persönlichen Virtual Keys, also ohne Pseudonym —, dazu Name, Vorschlagstext und drei
Auslöser-Beispiele je Kandidat. Gespeichert wird nur `conversations.vorgeschlagen` (IDs der schon
angebotenen Assistenten), gelöscht mit der Konversation. Für das Verarbeitungsverzeichnis: derselbe
Empfängerkreis wie beim Chat, zusätzlich der Anbieter des Klassifikator-Modells, falls er ein
anderer ist.

**Aufgaben-Weiterleitung:** Für den Klassifikator (`AUFGABE_MODEL`) gehen die neue
Schülernachricht, die erste Nachricht der Konversation und der Anfang der letzten Antwort an einen
Anbieter — wie beim Vorschlag über den Systemschlüssel, also ohne Pseudonym. Gespeichert wird nur
an der Antwort, welches Modell sonst geantwortet hätte (`messages.weitergeleitet_von`), gelöscht
mit der Konversation. Die Nachricht und das Urteil stehen in keinem Log.

## PII-Eingabewarnung (Datensparsamkeit)

Zusätzlich zur Pseudonymisierung warnt die Plattform Nutzer:innen, **bevor** sie
versehentlich personenbezogene Daten in den Gesprächsinhalt tippen. Die Prüfung läuft
**lokal auf dem Schulserver**, ruft **nichts extern** auf und **speichert nichts** —
sie ist ein freiwilliger Schutz-Hinweis, keine Sperre (fail-open: bei Fehler oder
Timeout wird die Eingabe nicht blockiert).

| Kategorie | Schicht | Verfahren |
|-----------|---------|-----------|
| Name, Wohnort / Adresse | Backend | lokale NER (spaCy `de_core_news_md`) + Cue-Muster + Adress-Regex |
| E-Mail, Telefon, IBAN | Frontend | Regex (latenzfrei, ohne Server-Anfrage) |

**Pflege der Muster:** Die Erkennungsmuster liegen **im Code**, nicht in einer
YAML-Konfiguration:

- Name/Wohnort (Cues, Adress-Regex, NER-Schwelle): `backend/app/pii/scanner.py`
- E-Mail/Telefon/IBAN (Regex): `frontend/src/lib/pii_client.js`

Anpassungen sind also Code-Änderungen — mit den zugehörigen Tests in
`backend/tests/unit/test_pii_scanner.py` bzw. `frontend/src/lib/pii_*.test.js`. Das
NER-Modell wird wie unter
[PII-NER-Modell aktualisieren](updates-und-wartung.md#pii-ner-modell-aktualisieren)
beschrieben aktualisiert.

> **Grenzen:** Gute deutsche NER erkennt vieles, aber nicht jeden kleingeschriebenen
> oder seltenen Namen — die Warnung ist ein Nudge, kein vollständiger Filter.

## Stundenplan-Integration (WebUntis)

Nur relevant, wenn `WEBUNTIS_SERVER` gesetzt ist. Einrichtung und Betrieb:
[Stundenplan-Integration](stundenplan-integration.md).

**Die Verarbeitung erweitert den Empfängerkreis nicht.** Lehrerpläne sind
kollegiumsöffentlich, Ausfälle und Vertretungen schulintern bekannt. Die Plattform liest
sie maschinell aus einer Quelle, die die Schule ohnehin betreibt, und zeigt sie denselben
Personen. Neu ist die Automatisierung, nicht der Zugang.

### Eintrag für das Verarbeitungsverzeichnis

| Feld | Angabe |
|---|---|
| **Zweck** | Automatische Übernahme von Wochenstunden, Ferien, Entfall, Vertretung und Verlegung in die Unterrichtsplanung der Lehrkräfte |
| **Betroffene** | Lehrkräfte der Schule. **Keine Schüler:innen** — das Servicekonto kann sie nicht aufzählen (vor Freischaltung mit `scripts/webuntis_probe.py` prüfen) |
| **Datenkategorien** | Lehrkraft-Kürzel; Unterrichtsstunden mit Datum, Stunde, Fach, Klasse, Raum; Status (regulär, entfallen, Vertretung, verlegt, Klausur) |
| **Rechtsgrundlage** | Art. 6 Abs. 1 lit. e DSGVO i. V. m. dem Schulgesetz — Organisation des Unterrichts |
| **Empfänger** | Keine. Die Daten verlassen den Schulserver nicht; insbesondere gehen sie **nicht** an KI-Anbieter |
| **Herkunft** | WebUntis-Instanz der Schule, gelesen über ein technisches Servicekonto |
| **Löschfrist** | Kürzel und Abrufstatus: mit dem Konto nach 90 Tagen ohne Login. Übernommene Stundeneinträge: mit der Unterrichtsplanung der Gruppe |
| **TOM** | Zugangsdaten nur in der `.env` (ein schulweites Dienstkonto, keine persönlichen Zugänge); Fehlermeldungen der Quelle werden nie durchgereicht, da sie Zugangsdaten enthalten können |

### Was je Lehrkraft gespeichert wird

Nur zweierlei — beides pseudonym, beides mit dem Konto gelöscht:

| Ort | Inhalt |
|---|---|
| `user_preferences` | das Kürzel (z. B. `AK`), von der Lehrkraft selbst gesetzt und jederzeit entfernbar |
| `calendar_sync_status` | Zeitpunkt und Ergebnis des letzten Abgleichs |

**Das Kürzel wird nie an ein Sprachmodell übergeben.** Das ist nicht nur eine Zusage,
sondern durch einen Test abgesichert, der prüft, dass der Schlüsselname in den Chat-,
Kontext- und Pädagogik-Modulen nicht vorkommt.

Die Übernahme ist **freiwillig**: Ohne eingetragenes Kürzel ruft die Plattform für diese
Person nichts ab.

**Zweiter Zweck seit 0.27: Urheber in der Assistenten-Freigabe.** In der Warteschlange
„Offene Freigaben“ (`/settings/assistants`) sehen Admins bei einem eingereichten Assistenten das
Kürzel der Lehrkraft, falls sie eins hinterlegt hat — sonst „ohne Stundenplan-Kürzel“. Die
Plattform speichert keine Namen; ohne diese Angabe wäre jede Rückfrage nur über eine Ablehnung
möglich. Die Lehrkraft wird beim Kürzel auf der Seite „Unterricht“ darauf hingewiesen. Für das
Verarbeitungsverzeichnis: Zweck „Rückfrage zu eingereichten Assistenten“, Empfänger Admins
der Plattform, keine Übermittlung nach außen.

## Automatische Läufe (Cron-Jobs)

**Alle** nächtlichen Läufe, nicht nur die löschenden — wer wissen will, was der Server
nachts tut, findet es hier vollständig. Die Spalte **Löscht** sagt, welche davon Daten
entfernen.

⚠️ **Bis zum 25.09.2026 standen hier fünf von vierzehn.** Die Liste war nicht falsch,
nur unvollständig — und nichts erinnerte daran, sie mitzuziehen, wenn ein Lauf
dazukommt. Jetzt prüft ein Test sie gegen die `docker-compose.yml`
(`tests/unit/test_doku_deckt_wirklichkeit.py`).

| Job | Zeitplan | Löscht | Was wird ausgeführt |
|-----|---------|:--:|-----------------|
| `cleanup_inactive_accounts` | täglich 02:00 Uhr | ✅ | Nutzerkonten ohne Login seit 90 Tagen löschen (inkl. aller Konversationen) |
| `cleanup_stale_conversations` | täglich 02:30 Uhr | ✅ | Konversationen ohne neue Nachrichten seit 93 Tagen löschen, Chats aus dem Vorschaumodus nach 30 Tagen (seit 0.29) |
| `cleanup_feedback` | täglich 02:50 Uhr | ✅ | Abgeschlossene Rückmeldungen 180 Tage nach dem Statuswechsel löschen |
| `cleanup_audit_log` | täglich 02:55 Uhr | ✅ | Audit-Log nach Frist je Klasse löschen: Anmeldung 180 Tage, Verwaltung 2 Jahre, Moderation 1 Jahr, System 90 Tage, Geheimnisse nie (seit 0.28); Tagesdateien des Löschprotokolls nach `BACKUP_KEEP_DAYS` + 1 Tag (seit 0.73) |
| `embedding_backfill` | täglich 03:15 Uhr | — | Embeddings für Knoten ohne Embedding nachgenerieren |
| `auto_confirm_reviews` | täglich 03:45 Uhr | — | Nachbereitungen, die niemand bestätigt hat, automatisch abschließen |
| `cleanup_rendered_svg` | täglich 04:00 Uhr | ✅ | Zwischengespeicherte Server-Renderings räumen |
| `cleanup_oauth` | täglich 04:20 Uhr | ✅ | Schnittstelle für KI-Abos (seit 0.55): nie benutzte Registrierungen nach 30 Tagen, abgelaufene Codes und Token, eingelöste Refresh-Token nach 7 Tagen löschen |
| `cleanup_generated_images` | täglich 04:30 Uhr | ✅ | Erzeugte Bilder nach Ablauf der Frist löschen |
| `cleanup_artifacts` | täglich 04:45 Uhr | ✅ | Abgelaufene Produkte der Werkstatt löschen |
| `node_lifecycle` | täglich 05:00 Uhr | ✅ | Abgelaufene Bausteine archivieren, lange archivierte löschen |
| `weekly_budget_accrual` | montags 05:00 Uhr | — | Wochenguthaben zuteilen (idempotent; ein ausgefallener Lauf holt nach); seit 0.86 danach der Budget-Wächter |
| `sync_timetable` | Mo–Fr 05:30 Uhr | — | Stundenplan abgleichen: Entfall, Vertretung, Verlegung |
| `crisis_reminders` | täglich 06:00 Uhr | — | An unerledigte Krisenfälle erinnern, vor der Löschgrenze warnen |
| `betrieb_pruefen` | täglich 06:30 Uhr | — | Überfällige Läufe und knappen Speicherplatz per Mail an `OPS_NOTIFY_TO` melden (seit 0.76) |
| `refresh_ecb_rate` | monatlich, 1. um 06:00 Uhr | — | EZB-Wechselkurs EUR→USD holen |
| `monthly_team_reconcile` | monatlich, 1. um 07:00 Uhr | — | LiteLLM-Teams und Budgets abgleichen |

Ob die Läufe tatsächlich gelaufen sind, zeigt seit 0.76 **Betrieb → System-Status**; scheitert
ein Lauf, geht eine Mail an `OPS_NOTIFY_TO` (siehe
[Betrieb überwachen](updates-und-wartung.md#betrieb-überwachen-seit-076)).

Die Löschung ist unwiederbringlich. Es gibt keine Wiederherstellungsfunktion — nur die
[Datensicherung](#datensicherung-seit-073), in der Gelöschtes noch eine begrenzte Zeit liegt.

### Was `node_lifecycle` tut — und was nicht

Zwei Schritte in einem Lauf (ADR-013), seit 0.8 überhaupt vorhanden: Bis dahin wurde ein
Ablaufdatum zwar erfasst und gespeichert, aber **nie ausgewertet**.

1. **Archivieren.** Bausteine mit überschrittenem Ablaufdatum wechseln auf „archiviert":
   raus aus Suche und Assistenten, für die Eigentümerin über das Archiv weiter
   erreichbar, Verknüpfungen bleiben. Kein Datenverlust — das ist eine Sichtbarkeits-,
   keine Löschentscheidung.
2. **Löschen.** Archivierte Bausteine verschwinden **nach drei Schuljahren** (1095 Tagen)
   endgültig. Drei Ausnahmen schützen davor:
   - **Importiertes bleibt.** Bildungsplan und Leitperspektiven (`write_scope = global`)
     werden nie automatisch gelöscht — sie werden beim Editionswechsel jahrgangsweise
     archiviert, und Curricula verweisen weiter darauf.
   - **Einzelne Bausteine lassen sich ausnehmen** (`metadata.loeschung_ausgesetzt: true`).
   - **Ohne Archivdatum keine Frist.** Was vor 0.8 archiviert wurde, trägt kein
     Archivierungsdatum und wird nicht angefasst.

Was der Lauf ausgerichtet hat, steht im Protokoll — mit Zahlen, auch für das
Übersprungene:

```bash
docker compose logs cron | grep node_lifecycle
# node_lifecycle archivieren: faellig=3 archiviert=3 dry_run=False
# node_lifecycle loeschen: faellig=4770 geloescht=0 geschuetzt_global=4770 …
```

Vorher ansehen, was er tun würde:

```bash
docker compose exec backend python scripts/node_lifecycle.py --dry-run
```

### Was die Kontolöschung abräumt

`cleanup_inactive_accounts` löscht, was nur der Person gehört, und macht anderes
personenbezugsfrei; im Audit-Log fällt das Pseudonym in einem Teil der Einträge. Die Tabelle
unten nennt jede Kategorie (die Zahl stand bis 0.70 als Wort im Text und veraltete). Die Unterscheidung ist Absicht: Was nur der Person gehört,
fällt; was mit anderen geteilt wurde oder als Beleg gebraucht wird, verliert den
Personenbezug und bleibt.

| Tabelle | Was geschieht |
|---|---|
| `conversations` | gelöscht — samt Nachrichten, erzeugten Bildern, Krisen-Flags und Antwortbewertungen (`message_ratings`) |
| `pseudonym_audit` | gelöscht — die Kontozeile selbst (Rolle, Jahrgangsstufe, letzter Login); damit endet das Konto |
| `user_preferences` | gelöscht; darin auch das Stundenplan-Kürzel |
| `calendar_sync_status` | gelöscht — der Abrufstatus des Stundenplans |
| `calendar_group_mapping` | gelöscht — die bestätigten Zuordnungen von Stundenplan-Lerngruppen zu den eigenen Unterrichtsgruppen |
| `personal_access_tokens` | gelöscht — seit 0.55 auch die Verbindungen zu KI-Programmen per OAuth, ihre Token (`oauth_tokens`) mit |
| `oauth_codes` | gelöscht — noch nicht eingelöste Autorisierungscodes (gelten ohnehin nur Minuten) |
| `jwt_revocations` | gelöscht |
| `budget_accruals` | gelöscht — die Zuteilungshistorie des Wochenmodells |
| `budget_grants` | gelöscht — von Hand aufgebuchte Zuschläge und geholte Nachschläge (seit 0.81, `art = 'nachschlag'`) samt ihrem Protokoll (wer, wann, warum); hat die Person Zuschläge **vergeben**, bleiben diese für die Empfänger:in stehen, `erstellt_von` wird `NULL` (seit 0.70) |
| `budget_topf`, `budget_wochen` | **bleiben** — Schultopf und Wochenstatistik (seit 0.81) tragen kein Pseudonym: Topfbuchungen nennen nur Topf, Art und Betrag, die Statistik nur Woche und Stufe |
| `budget_ansatz` | **bleibt** — der Haushaltsansatz (seit 0.86) nennt nur Haushaltsjahr und drei Beträge |
| `artifacts` | gelöscht, Datenbankzeilen **und** Dateien — die Werkstatt ist strikt privat |
| `node_engagement` | gelöscht — persönlicher Lernzustand; der Zustand je Gruppe bleibt |
| `group_memberships` | gelöscht, alle Herkünfte |
| `teacher_group_exclusions` | gelöscht — die persönlichen Fach-Ausblendungen |
| `sso_group_offers` | gelöscht — offene Angebote betreffen nur diese Lehrkraft |
| `context_nodes` (privat) | gelöscht — `read_scope = private`, siehe unten |
| `context_nodes` (geteilt) | **bleibt**, `owner_pseudonym` wird `NULL` — sonst verschwänden Bausteine, mit denen eine Fachschaft arbeitet |
| `feedback` | **bleibt**, Pseudonym und Kontaktangabe fallen (siehe unten) |
| `assistants` (privat) | gelöscht — nur für die Lehrkraft selbst freigegeben (`scope = private`); aus den Rückfall-Listen anderer Assistenten genommen (seit 0.70) |
| `assistants` (geteilt) | **bleibt** und läuft weiter, `created_by` und `updated_by_pseudonym` werden `NULL`; die Verwaltung zeigt ihn als „ohne Eigentümer:in“, bearbeiten können ihn nur Admins (seit 0.70) |
| `slot_plan_snapshots`, `curriculum_snapshots` | **bleiben** — Stände für „Rückgängig“ gehören zur Gruppe bzw. zum Curriculum; `created_by` wird `NULL` (seit 0.70) |
| `site_config` | **bleibt** — Site-Texte und Guardrail-Prompt; `updated_by` wird `NULL`, wer geändert hat, steht im Audit-Log (seit 0.70) |
| `betreiber_konfiguration` | **bleibt** — Schulentscheidungen (Budget-Stufen, Ferienkalender); `updated_by` wird `NULL`, wer geändert hat, steht im Audit-Log |
| `conversation_access_requests`, `conversation_access_audit` | **bleiben** mit Pseudonym — Einsicht des Krisenteams, Auftrag zur Identifizierung (wer ihn erteilt und erledigt hat) und Protokoll. Wer in den Chat eines Kindes gesehen hat, bleibt nachvollziehbar, auch wenn diese Person die Schule verlässt; die Zeilen gehen mit dem Chat der Schüler:in nach den Fristen der Krisen-Einsicht |
| `group_join_codes.erstellt_von` | auf `NULL` — der Code gehört der Gruppe, nicht der Person |
| `audit_log` | **bleibt** bis zum Ende der Frist; bei Anmelde- und Moderationsereignissen wird das Pseudonym `NULL`, die Rolle bleibt. Verwaltungsereignisse behalten es (siehe [Audit-Log](#audit-log-seit-028)) |

⚠️ **Diese Tabelle wird geprüft, nicht gepflegt.** `test_pseudonym_deletion_coverage.py`
erzwingt seit 0.70 für jede **Spalte** mit Pseudonym eine Entscheidung im **Code**
(seit 0.72 in `backend/app/datenschutz/pseudonymspalten.py`, zugleich Grundlage der
Auskunft „Meine Daten“), und
`test_doku_deckt_wirklichkeit.py` hält diese **Beschreibung** dagegen. Bis zum 25.09.2026
nannte sie fünf von dreizehn Kategorien — die Löschung geschah trotzdem vollständig, aber
eine Auskunft, die eine Kategorie verschweigt, ist falsch. Dieselbe Tabelle steht in
ADR-003 Teil 6; sie ist beim Ändern mitzuziehen.

#### Beim Proxy (LiteLLM) *(seit 0.70)*

Der Proxy führt eine eigene Datenbank. Die Kontolöschung löscht dort den Nutzer samt Schlüsseln
und Mitgliedschaften (`/user/delete`) und die Endnutzer:in, unter der der Proxy die Ausgaben je
Pseudonym zählt (`/customer/delete`). Darüber hinaus gilt:

| Bestand beim Proxy | Was geschieht |
|---|---|
| Ausgabenprotokolle (`LiteLLM_SpendLogs`): je Anfrage Pseudonym, Modell, Tokens, Kosten, IP-Adresse | nach **93 Tagen** gelöscht, unabhängig vom Konto — sofern in der Konfiguration des Proxys `maximum_spend_logs_retention_period: "93d"` steht (so in den Vorlagen unter `infra/`; bestehende Installationen tragen die Zeile von Hand nach) |
| Tagessummen je Pseudonym (`LiteLLM_DailyUserSpend`, `LiteLLM_DailyEndUserSpend`): Datum, Modell, Beträge | **bleiben** — LiteLLM bietet dafür keine Löschung; sie enthalten keine Inhalte |
| Protokoll gelöschter Schlüssel (`LiteLLM_DeletedVerificationToken`) | **bleibt**, mit Pseudonym — Revisionsspur des Proxys |
| Inhalte von Chats | liegen beim Proxy **nicht**: `store_prompts_in_spend_logs` ist ab Werk aus und bleibt es |

Das Pseudonym ist ohne `pseudonym_audit` und ohne das Schulgeheimnis nicht auf eine Person
zurückzuführen; wer das Schulgeheimnis hat, kann es aus der Kennung des Schulkontos aber neu
berechnen. Die verbleibenden Tagessummen sind deshalb pseudonyme, keine anonymen Daten.

Eine Tabelle behält ihre Zeilen: **Rückmeldungen** (`feedback`). Eine Fehlermeldung ist ein Befund über die Software, kein Kontodatum — sie zu löschen, weil die meldende Person die Schule verlassen hat, nähme der Sichtung die Vorgeschichte einer Regression. Der Personenbezug geht trotzdem: Pseudonym **und** die freiwillige Kontaktangabe werden geleert. Der Eintrag verschwindet damit auch aus „Meine Meldungen“.

> **Ausnahme Krisen-Aufbewahrung:** Hat das Konto eine geflaggte Konversation, die noch
> aufzubewahren ist (offen, in Prüfung, oder abgeschlossen vor weniger als 180 Tagen),
> wird das **gesamte** Konto übersprungen, bis die Frist endet.

### Krisenfälle: Erinnerung und Obergrenze

Ein **offener** Fall schützte die Konversation früher unbefristet. Seit 09/2026 gilt
eine Obergrenze — mit Vorwarnung:

| Frist | Vorgabe | Einstellung |
|---|---|---|
| Erinnerung an unerledigte Fälle | nach 7 Tagen, danach wöchentlich | `CRISIS_REMINDER_DAYS` |
| Letzte Warnung vor der Löschung | 14 Tage vorher | `CRISIS_FINAL_WARNING_DAYS` |
| Obergrenze für offene Fälle | 365 Tage ab Eingang | `CRISIS_MAX_OPEN_DAYS` |

Den Ablauf steuert `scripts/crisis_reminders.py` (täglich, in der Compose bereits
eingetragen). Ein Probelauf zeigt, was verschickt würde, ohne etwas zu ändern:

```bash
docker compose exec backend python scripts/crisis_reminders.py --dry-run
```

> ⚠️ **Läuft dieser Cron nicht, wird nichts gelöscht.** Der Schutz eines offenen
> Flags endet nur, wenn mindestens einmal erinnert wurde — sonst würde ohne jede
> Vorwarnung gelöscht. Die sichere Richtung, aber sie heißt auch: Ein vergessener
> Cron-Eintrag führt still zu wachsendem Bestand. Der Probelauf oben zeigt, ob der
> Lauf greift.

### Benachrichtigung per E-Mail

Ohne Konfiguration wird **nichts versendet**; der Inhalt landet im Log. Für den
Produktivbetrieb ist das zu wenig — `scripts/check_production.py` meldet es deshalb
als Fehler.

```
SMTP_HOST=mail.schule.de
SMTP_PORT=587
SMTP_USER=…
SMTP_PASSWORD=…
SMTP_FROM=ki@schule.de
SMTP_STARTTLS=true
CRISIS_REVIEW_NOTIFY_TO=["schulsozialarbeit@schule.de","beratung@schule.de"]
CRISIS_NOTIFY_TO=["ki-admin@schule.de"]
FEEDBACK_NOTIFY_TO=["ki-admin@schule.de"]
OPS_NOTIFY_TO=["it@schule.de"]
```

> `OPS_NOTIFY_TO` (seit 0.76) bekommt Meldungen über gescheiterte oder überfällige
> automatische Läufe und knappen Speicherplatz — Lauf, Zeitpunkt, Exit-Code, die letzten
> Zeilen der Ausgabe. Getrennt von den übrigen Listen, ohne Rückfall darauf; leer heißt keine
> Mail. Siehe [Betrieb überwachen](updates-und-wartung.md#betrieb-überwachen-seit-076).

> `FEEDBACK_NOTIFY_TO` gehört **nicht** zu den Krisenadressen (ADR-020): Eine
> Rückmeldung ist eine Fehlermeldung, kein Hinweis auf eine Notlage. Leer ist hier —
> anders als oben — ein zulässiger Betriebszustand. Was in dieser Mail steht:
> Kategorie, Rolle, Version und die ersten 200 Zeichen; **nicht** Pseudonym,
> Kontaktangabe oder ein angehängter Chat. Siehe [Rückmeldungen sichten](feedback.md).

**Warum die Empfänger in der Konfiguration stehen und nicht in der Datenbank:** Die
Plattform kennt keine E-Mail-Adressen. Nur Pseudonyme verlassen die Anmeldung — es
gibt niemanden nachzuschlagen. Adressiert wird ein gemeinsames Postfach der
Zuständigen; mehrere Adressen, weil ein einzelnes Postfach in den Ferien oder bei
Krankheit niemanden erreicht.

**Was in der Mail steht:** die Zahl der unerledigten Fälle, das Alter des ältesten und
ein Link auf `/review` (Aufträge: die Zahl und ein Link auf `/flags`). **Nicht** Person,
Kategorie, Fall-Nummer oder Inhalt — ein Postfach kennt weder erneute Anmeldung noch
Protokoll, und eine weitergeleitete Mail liefe am Verfahren vorbei. Die Adressen stehen in `Bcc`, damit eine Weiterleitung nicht verrät, wer
sonst noch zuständig ist.

Bei vielen Treffern in kurzer Zeit verschickt nur der **erste** eine Nachricht
(Fenster: eine Stunde). Zwanzig Mails an dasselbe Postfach sind keine zwanzigfache
Aufmerksamkeit.

#### Zwei Listen, und warum sie verschieden sein sollten

`CRISIS_REVIEW_NOTIFY_TO` erreicht das **Krisenteam** (Rolle `review`), das die Fälle
öffnet und bearbeitet. `CRISIS_NOTIFY_TO` erreicht die **Admins**, die nur Aufträge zur
Identifizierung bekommen (seit 0.85; bis 0.84 war es umgekehrt — siehe CHANGELOG).

| Anlass | Geht an | Rhythmus |
|---|---|---|
| neuer Krisenhinweis | `CRISIS_REVIEW_NOTIFY_TO` | höchstens eine je Stunde |
| unerledigte Fälle | `CRISIS_REVIEW_NOTIFY_TO` | ab 7 Tagen, danach wöchentlich |
| Fälle vor der Löschgrenze | `CRISIS_REVIEW_NOTIFY_TO` | 14 Tage vorher |
| neuer Auftrag zur Identifizierung | `CRISIS_NOTIFY_TO` | jeder Auftrag |
| offene Aufträge | `CRISIS_NOTIFY_TO` | ab 7 Tagen, danach wöchentlich |

Die Admins sehen keine Meldungen (Inhaltsmoderation, Abschnitt E). Landen beide Mails im
selben Postfach, ist das technisch erlaubt — die Startprüfung **warnt** dann, lehnt es
aber nicht ab, weil es an einer kleinen Schule die einzige Möglichkeit sein kann. Bleibt
eine der Listen leer, gibt es **keinen** stillen Rückfall auf die andere; stattdessen
meldet `check_production.py` einen Fehler. Ein offener Auftrag blockiert den Abschluss
des Falls, und die Admins sähen ihn sonst nur, wenn sie sich anmelden (Zähler am
Avatar).

Der Antrag löst die Mail **ohne** Dämpfung aus: Je Flag lässt die Plattform nur einen
aktiven Antrag zu, und beantragen darf allein die Admin-Rolle — eine Flut kann hier
nicht entstehen, eine Dämpfung verschlucke also echte Fälle.

#### Bausteine: gelöscht oder anonymisiert

Bei den eigenen Wissensbausteinen entscheidet die **Sichtbarkeit**, nicht das Eigentum:

| `read_scope` | Was geschieht |
|---|---|
| `private` | wird mit dem Konto **gelöscht** |
| alles andere (`group`, `subject`, `school`, `global`) | bleibt bestehen, `owner_pseudonym` wird auf `NULL` gesetzt |

Was nie jemand anders sehen konnte, verschwindet: Löschen zerstört dort nichts
Gemeinsames. Ein Arbeitsblatt dagegen, das eine Klasse liest, oder ein Methodenblatt der
Fachschaft verschwinden zu lassen, risse in fremde Planungen Löcher, die niemand mehr
erklären kann. Diese Bausteine bleiben und verlieren nur den Namen — das Arbeitsergebnis
gehört der Schule, der Personenbezug nicht.

> **Folge für die Pflege:** Ein anonymisierter Baustein mit `write_scope = private` hat
> keine Eigentümerin mehr — nur noch Admins können ihn ändern. Der `write_scope` wird
> bewusst **nicht** angehoben, weil das eine stille Rechteausweitung wäre.

#### Die Werkstatt geht mit dem Konto

Artefakte haben eine **eigene** Frist (`expires_at`, bei Lehrkräften bis zu zwei Jahre ab dem
letzten Benutzen — seit 0.41 erneuert sie sich beim Bearbeiten, Ordnen, Exportieren und Übernehmen).
Trotzdem gewinnt die Kontolöschung: Die Werkstatt ist strikt privat — die Liste filtert
auf die Eigentümerin, der Abruf einer fremden Datei wird abgewiesen. Damit gilt dieselbe
Regel wie für einen privaten Baustein. Bis 09/2026 überlebten Artefakte das Konto samt
Pseudonym bis zum Fristende.

Gelöscht werden Zeile **und Datei**. Die Dateien fallen erst nach einem erfolgreichen
Commit; bricht die Löschung ab, bleiben sie liegen und der nächste Lauf nimmt sie mit.

> **Folge für übernommene Bausteine:** Ein Baustein, der aus einem Artefakt entstanden
> ist, trägt dessen ID als Herkunftsnotiz. Ist der Baustein geteilt, bleibt er (ohne
> Namen) bestehen und verweist dann auf ein Artefakt, das es nicht mehr gibt. Das ist
> beabsichtigt — die Herkunft ist eine Notiz, kein Fremdschlüssel.

**Seit 09/2026 gibt es keine ungeklärten Fälle mehr.** Jede Tabelle mit Pseudonym-Spalte
hat eine getroffene Entscheidung; ein Test
(`backend/tests/unit/test_pseudonym_deletion_coverage.py`) hält den Stand fest, verlangt
für jede **neue** Tabelle eine ausdrückliche Entscheidung und schlägt an, sobald wieder
ein Fall als „offen" markiert wird.

Manuell ausführen (z. B. zur Überprüfung mit `--dry-run`):

```bash
docker compose exec backend python scripts/cleanup_stale_conversations.py --dry-run
docker compose exec backend python scripts/cleanup_inactive_accounts.py --dry-run
```

## Vorschaumodus (seit 0.29)

Lehrkräfte können die Plattform als Schüler:in einer Klasse und einer ihrer
Unterrichtsgruppen ansehen. Es entsteht dabei **kein zweites Konto** und es werden **keine
Daten echter Schüler:innen** gezeigt: Die Lehrkraft bleibt unter ihrem Pseudonym angemeldet,
nur ihre Rechte sind für die Dauer der Vorschau die einer Schüler:in.

| Bestand | Inhalt | Frist | Zugriff |
|---|---|---|---|
| `conversations` mit `preview_context` | Chats aus der Vorschau, mit simulierter Klasse und Gruppe | 30 Tage nach der letzten Nachricht (`cleanup_stale_conversations`) | nur die Lehrkraft selbst |
| `feedback.preview` | Markierung „aus der Vorschau“ an einer Rückmeldung | wie die Rückmeldung | Admins |
| `audit_log` (`preview_entered`, `preview_exited`) | Beginn und Ende, Klasse, Gruppe, Dauer | 180 Tage | Admins |

Aus Vorschau-Chats entstehen **keine Krisen-Flags** — der Hinweis mit den Hilfsangeboten
erscheint trotzdem — und keine Einträge in der Vorab-Statistik. Die Kosten gehen auf das
Budget der Lehrkraft. Eine Vorschau dauert höchstens eine Stunde und verlängert die Sitzung
nicht. Bei der Kontolöschung gehen Vorschau-Chats mit den übrigen Chats.

## Vorab-Statistik (seit 0.16)

Die Tabelle `vorab_statistik` zählt, wie oft die Vorab-Suche Einträge des Wissensspeichers
vorgelegt oder angeboten hat und ob das Modell angebotene nachgeschlagen hat — je
Kalenderwoche, Eintrag, Stufe, Fach des Chats und Modell. **Kein Pseudonym, kein Bezug zu
Konversation oder Nachricht**, Vorschau-Chats zählen nicht. Damit entstehen keine
personenbezogenen Daten; ein Zusatz in den Datenschutzhinweisen (Art. 13) ist nicht nötig. In
der Liste der Verarbeitungen für die DSFA steht sie der Vollständigkeit halber:

| Bestand | Inhalt | Frist | Zugriff |
|---|---|---|---|
| `vorab_statistik` | Zählerstände ohne Personenbezug | keine automatische Löschung; Zeilen gelöschter Einträge oder Fächer verschwinden mit ihnen | Rollen `admin`, `statistics` (`/statistics/vorab`) |

Bedeutung der Zahlen: [Vorab-Suche beobachten](vorab-statistik.md).

## Antwortbewertung (seit 0.31)

Nutzer:innen können jede Antwort im Chat mit Daumen hoch oder runter bewerten (ADR-020). Es
entstehen zwei Bestände:

| Bestand | Inhalt | Frist | Zugriff |
|---|---|---|---|
| `message_ratings` | die Bewertung an der Antwort (±1) und die Rolle beim Bewerten — **ohne Pseudonym**; wem sie gehört, folgt aus dem Chat | mit der Nachricht, also mit dem Chat (93 Tage, Löschwunsch, Kontolöschung) | nur die Person selbst (ihr Daumen im Chat) |
| `rating_counts` | Wochensummen je Assistent, Modell und Rolle (Schüler:in/Lehrkraft) — **kein Pseudonym, kein Bezug zu Chat oder Nachricht** | keine automatische Löschung; Zeilen gelöschter Assistenten verschwinden mit ihnen | Rollen `admin`, `statistics` (`/statistics/ratings`); seit 0.33 die **Erstellerin** eines Assistenten für ihn — nur die Gesamtsumme je Rolle, erst ab 10 Bewertungen |

Die Wochensummen sind keine personenbezogenen Daten: Die feinste Einheit ist eine Woche, und
die Seite zeigt einen Anteil erst ab zehn Bewertungen. Die Lehrkraft, die einen Assistenten
angelegt hat, sieht noch weniger: keine Wochen, nur die Gesamtsumme je Rolle, und unter zehn
Bewertungen gar keine Zahl — die Schwelle setzt der Server durch (`MINDEST_EIGENE`). Sie
verhindert den Rückschluss in kleinen Gruppen („eine Klasse, eine Stunde, ein Daumen runter"). Für die Daumen selbst steht ein Absatz
in den Datenschutzhinweisen der Hilfe (`/help/datenschutz`, Abschnitt „Daumen an Antworten").
In Test- und Vorschau-Chats gibt es keine Bewertung.

## Audit-Log (seit 0.28)

Die Tabelle `audit_log` hält sicherheitsrelevante Ereignisse fest, damit sich später
nachvollziehen lässt, wer wann was geändert oder versucht hat. Admins lesen sie unter
**Betrieb → Audit-Log** (`/operations/audit`, bis 0.75 unter Einstellungen), filterbar nach Kategorie, Ereignis,
Akteur und Zeitraum. Die Ansicht ist nur lesend; Einträge lassen sich weder in der
Oberfläche noch von der Anwendung ändern oder löschen (ein Datenbank-Trigger weist das ab,
ausgenommen der Aufräum-Lauf und die Kontolöschung).

**Was protokolliert wird:**

| Kategorie | Ereignisse | Frist |
|---|---|---|
| Anmeldung (`auth`) | gescheiterte Anmeldungen (mit Grund, **ohne** Benutzernamen), abgelehnte Bestätigungen der Anmeldung (Step-up), Sperren der Drossel (höchstens ein Eintrag je Person, Bereich und Viertelstunde), abgewiesene Rückmeldungen gesperrter Personen, Beginn und Ende des Vorschaumodus (Klasse, Gruppe) | 180 Tage |
| Verwaltung (`admin`) | Assistenten freigegeben, abgelehnt, aktiviert, deaktiviert, gelöscht; Modell-Freischaltung; Wochenbeträge und Zuschläge; Guardrail-Prompt; Site-Texte; Ferienkalender; beendete Sitzungen; Statuswechsel von Rückmeldungen | 2 Jahre |
| Moderation (`moderation`) | Krisenmeldung angelegt (Kategorie und Schwere), Krisenmeldung erledigt | 1 Jahr |
| System (`system`) | Ergebnisse der Löschläufe für Konten, Chats und Audit-Log sowie des Lebenszyklus der Bibliothek (Anzahlen) | 90 Tage |

Den Aufräum-Lauf `cleanup_audit_log` zeigt die Tabelle der [automatischen Läufe](#automatische-läufe-cron-jobs).

**Was nie hineinkommt:** Chat- und Meldungstexte, Prompts, der Inhalt von Site-Texten oder
Guardrail-Prompt, der Text einer Krisennachricht, Kontaktangaben, Passwörter, Tokens,
Cookies, IP-Adressen, Benutzernamen gescheiterter Anmeldungen. Gelungene Anmeldungen stehen
nicht im Audit-Log; den letzten Login hält `pseudonym_audit`. Das Lesen des Audit-Logs wird
nicht protokolliert.

**Wer liest:** nur die Rolle `admin`. Akteure erscheinen als Pseudonym; die Ansicht ordnet
es keiner Person zu.

### Für den Datenschutzbeauftragten: Audit-Log und Kontolöschung

> Die Plattform führt seit Version 0.28 ein Audit-Log sicherheitsrelevanter Ereignisse. Es
> enthält keine Inhalte, nur Art des Ereignisses, Zeitpunkt, das Pseudonym und die Rolle der
> handelnden Person, das betroffene Objekt (etwa die Kennung eines Assistenten) und wenige
> Angaben ohne Inhalt (etwa „mit Begründung: ja"). Die Einträge werden nach festen Fristen
> automatisch gelöscht: Anmeldeereignisse nach 180 Tagen, Verwaltungsereignisse nach zwei
> Jahren, Moderationsereignisse nach einem Jahr, Systemereignisse nach 90 Tagen. Lesen
> können nur Admins.
>
> Wird ein Konto nach 90 Tagen ohne Anmeldung gelöscht, bleiben seine Einträge im Audit-Log
> bis zum Ende ihrer Frist bestehen. Dabei gilt:
>
> - **Anmelde- und Moderationsereignisse** verlieren das Pseudonym; es wird geleert, nur die
>   Rolle („Schüler:in", „Lehrkraft") bleibt. Hier ist die handelnde Person meist eine
>   Schüler:in, und die Frist dient der Mustererkennung (etwa gehäufte Fehlanmeldungen), nicht
>   der Zuordnung zu einer Person.
> - **Verwaltungsereignisse** behalten das Pseudonym bis zum Ende ihrer Frist von zwei
>   Jahren. Sie werden nur von Admins ausgelöst. Ihr Zweck ist die Revisionsspur: Wer hat
>   einen Assistenten für Schüler:innen freigegeben, wer ein Budget geändert? Diese Frage
>   bliebe ohne Pseudonym unbeantwortbar.
>
> Das Pseudonym enthält keinen Namen, und die Datenbank führt keine Zuordnung zu Personen,
> weder vor noch nach der Kontolöschung. Möglich ist nur die Gegenrichtung: Wer den Schlüssel
> `SCHOOL_SECRET` kennt, kann für ein bekanntes Schulkonto das Pseudonym berechnen und im
> Audit-Log suchen. Bei Anmelde- und Moderationsereignissen gelöschter Konten führt das ins
> Leere, bei Verwaltungsereignissen nicht.
>
> Wir bitten um Prüfung, ob diese Regelung und die Fristen so tragen.

### Ein Pseudonym einer Person zuordnen

In der Oberfläche gibt es dafür keine Funktion, auch nicht für Admins. Das Pseudonym ist
eine Einwegfunktion der Nutzer-ID aus dem Schulkonto (siehe
[Pseudonymisierungskonzept](#pseudonymisierungskonzept)). Möglich ist nur die Gegenprobe:
Wer `SCHOOL_SECRET` und die Nutzer-ID eines Schulkontos kennt, berechnet dessen Pseudonym
und sucht es. Außerhalb des Weges unten wird das nicht protokolliert. Wann das zulässig ist
und wer es tun darf, gehört in das Datenschutzkonzept der Schule.

Für einen Krisenfall gibt es seit 0.85 einen geregelten Weg: Das Krisenteam erteilt einen
Auftrag, und das Skript `krisenfall_zuordnen.py` ordnet nur mit diesem Auftrag zu, nennt nur
den Treffer und schreibt ins Audit-Log — siehe [Runbook
Identifizierung](content-moderation.md#runbook-identifizierung). Einblicke in geflaggte Chats
hat nur das Krisenteam, mit eigener Spur (`conversation_access_audit`).

## Widerspruch und Auskunft (seit 0.72)

### Widerspruch nach Art. 21 DSGVO

Den Widerspruch nimmt die **Schule** entgegen, nicht die Plattform. Bei Minderjährigen sind meist
die Erziehungsberechtigten entscheidungsberechtigt. Umgesetzt wird er über eine Gruppe im
Schulkonto:

1. Eine Gruppe im Schulkonto anlegen, etwa `keine_ki`, und in `config/auth.yaml` unter
   `sso.objection_groups` eintragen ([Konfiguration](konfiguration.md)). Backend neu starten.
2. Die Person in diese Gruppe aufnehmen.
3. Bei ihrer **nächsten Anmeldung** erkennt die Plattform die Gruppe, bevor sie ein Konto anlegt
   oder aktualisiert. Sie
   - löscht den Bestand beim Proxy und auf der Plattform, wie die Kontolöschung nach 90 Tagen;
   - lässt nur Konversationen mit einem Krisen-Flag stehen, das noch schützt. Sie gehen nach
     dem Ende ihrer Frist mit dem normalen Lauf;
   - weist die Anmeldung ab und zeigt die Seite `/access-disabled`.

   Andere Sitzungen der Person enden mit: Ohne Kontozeile gilt keine Sitzung mehr.
4. Den Text „Wieder Zugang bekommen“ auf dieser Seite pflegen Sie unter **Einstellungen → Seitentexte →
   Hinweise**, Reiter „Zugang nach Widerspruch“. Leer steht dort „Wende dich an deine Schule.“

**Grenze:** Die Plattform erfährt die Gruppe nur bei einer Anmeldung. Meldet sich die Person nie
wieder an, läuft eine bestehende Sitzung bis zu ihrem Ablauf (höchstens 30 Tage) weiter, und der
Bestand geht erst nach 90 Tagen mit dem Konto. Wer die sofortige Löschung braucht, bittet die
Person, sich einmal anzumelden.

Eine Zuordnung des Pseudonyms durch Admins ist dafür **nicht** nötig. Das Audit-Log hält den
Vorgang als `auth.account_objection` fest, **ohne** Pseudonym, nur mit der Angabe, ob ein Konto
vorhanden war. `check_production.py` meldet eine leere Liste als Hinweis.

Wird die Person wieder aus der Gruppe genommen, meldet sie sich wie neu an, mit leerem Konto. Nur
Konversationen, die wegen eines Krisen-Flags noch aufbewahrt werden, stehen dann wieder in ihrem
Verlauf, denn sie tragen dasselbe Pseudonym.

### Auskunft nach Art. 15 DSGVO: „Meine Daten“

Unter **Profil → Meine Daten** (`/profile/data`) sieht jede Person, was die Plattform zu ihrem
Pseudonym speichert: je Art Anzahl, Zeitraum und Frist, getrennt nach eigenen Daten und
Vermerken in Daten anderer. Dazu kommen die Daten außerhalb der Plattform: Abrechnung beim
Proxy, KI-Anbieter, Sicherungen.

- **Vollständig** ist die Übersicht, weil sie aus derselben Tabelle entsteht wie die
  Kontolöschung (`backend/app/datenschutz/pseudonymspalten.py`). Ein Test verlangt für jede
  Pseudonym-Spalte einen Eintrag.
- **Kopie** (Art. 15 Abs. 3): „Kopie herunterladen“ liefert eine JSON-Datei mit allen eigenen
  Daten samt Chats und Nachrichten. Dateien aus Werkstatt und Bilderzeugung stehen nur mit
  ihren Angaben darin, ohne Inhalt.
  - **Nicht enthalten** sind Krisen-Flags und das Einsichtsverfahren. Diese Ausnahme ist mit
    dem Datenschutzbeauftragten abzustimmen.
  - Ebenfalls nicht enthalten sind Geheimnisse und technische Felder: der Key beim Proxy,
    Hashes von Zugangstoken, Vektoren.
- **Gesperrt** in der Vorschau und für Zugangstoken.

Die Person holt sich die Auskunft selbst; die Schule muss dafür kein Pseudonym zuordnen. Für
Auskunftsersuchen ohne Anmeldung, etwa von Erziehungsberechtigten, legt die Schule ein Verfahren
fest.

### Alle eigenen Inhalte löschen

Auf derselben Seite löscht die Person ihre Inhalte selbst, bestätigt mit dem Wort „löschen“.

- **Es gehen:** Chats, Werkstatt, Einstellungen, Stundenplan-Kürzel, persönlicher Lernzustand,
  private Bausteine und Assistenten sowie Zugänge für KI-Programme. Die Einrichtung beginnt
  danach von vorn.
- **Es bleiben:**
  - Konto und Budget. Sonst entstünde beim nächsten Login ein neues Konto mit frischem Budget.
  - Gruppenmitgliedschaften, Rückmeldungen und das Audit-Log.
  - Alles Geteilte, mit der Person als Eigentümerin.
  - Chats mit schützendem Krisen-Flag.
- **Audit-Log:** `auth.own_content_deleted` mit Akteur und Zahlen je Art, ohne Inhalte.

## Datensicherung *(seit 0.73)*

Bedienung und Zurückspielen: [Updates & Wartung](updates-und-wartung.md#datensicherung-seit-073).
Hier steht, was davon für DSFA und Verarbeitungsverzeichnis zählt.

**Was gesichert wird.** Der Dienst `backup` legt jede Nacht (01:30) je Datenbank einen Auszug in
`./backups` an: die Anwendungsdatenbank mit allen Konten, Chats, Planungen und dem Audit-Log, und
die des Proxys mit Schlüsseln, Budgets und Ausgabenprotokollen. Die Auszüge liegen unverschlüsselt
auf der Platte des Servers (Rechte nur für den Betriebsnutzer) — wie die laufende Datenbank auch.
Ihr Schutz ist der Schutz des Servers und seiner Sicherung.

**Fristen.** Gelöschte Daten bleiben in Sicherungen erhalten:

| Wo | Wie lange | Wer bestimmt |
|---|---|---|
| Auszüge in `./backups` | `BACKUP_KEEP_DAYS` Tage, Vorgabe 7 | Schule (`.env`) |
| Sicherung des Servers (enthält `./backups`, `./data`) | nach Vereinbarung mit dem Betreiber | Betreiber, z. B. Schulträger |

Die Frist in Sicherungen ist die **Summe** beider Zeilen. Danach laufen die Daten dort ab; einzeln
aus Sicherungen gelöscht wird nicht.

**Löschungen gehen beim Zurückspielen nicht verloren.** Ein zurückgespielter Auszug brächte
zurück, was Personen seit dem Auszug selbst gelöscht haben. Deshalb hält ein Löschprotokoll
außerhalb der Datenbank (`data/loeschprotokoll`) jede solche Löschung fest; nach dem Zurückspielen
werden sie erneut vollzogen (`scripts/loeschungen_nachholen.py`).

- **Erfasst:** einzeln gelöschte Chats (auch nur ausgeblendete), Produkte der Werkstatt,
  zurückgezogene Rückmeldungen, widerrufene Zugänge für KI-Programme, „Alle meine Inhalte
  löschen“, Widerspruch, beendete Sitzungen.
- **Nicht erfasst:** Löschungen nach Frist — die holen die nächtlichen Läufe von selbst nach.
  Ebenso einzelne Bausteine, Planungen und Assistenten (Arbeitsmaterial der Lehrkräfte).
- **Inhalt:** Zeitpunkt, Art und Pseudonym oder Kennung des Eintrags. **Kein Inhalt, kein Titel.**
- **Frist:** `BACKUP_KEEP_DAYS` + 1 Tag, also 8 Tage. Danach gibt es keinen Auszug mehr, aus dem
  die Löschung zurückkehren könnte.

**Restrisiko.** Das Protokoll liegt auf demselben Server. Wird der ganze Server aus seiner
Sicherung zurückgespielt, ist es so alt wie diese; Löschungen zwischen der letzten Sicherung des
Servers und dem Ausfall kehren dann zurück — höchstens ein Sicherungsrhythmus des Betreibers.
Widerspricht eine solche Person, wird ihr Bestand bei ihrem nächsten Anmeldeversuch erneut
gelöscht; meldet sie sich nicht an, läuft das Konto nach 90 Tagen ab.

## Hinweise für den Datenschutzbeauftragten

Die folgenden Aspekte sind für einen Auftragsverarbeitungsvertrag (AVV) mit
KI-Anbietern relevant:

- Verarbeitete Daten: ausschließlich Gesprächsinhalte (keine Personendaten)
- Pseudonym als technische Kennung ohne Personenbezug auf Anbieterseite
- Automatische Löschung spätestens nach 93 Tagen
- Kein Training auf Basis der Anfragen (von Anbietern vertraglich sicherstellen)
- Zusätzliche Datensparsamkeit: lokale PII-Eingabewarnung vor dem Senden
  (siehe oben) — kein externer Aufruf, keine Speicherung der geprüften Eingaben

> **Hinweis:** Diese Seite ist eine technische Orientierungshilfe und kein
> Ersatz für rechtliche Beratung.
