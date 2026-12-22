# Einen neuen Knotentyp einführen

Ein `content_type` im Kontextspeicher berührt mehr Stellen, als es zunächst aussieht:
Taxonomie, Embedding, Sichtbarkeit, Lifecycle, Suche, Oberfläche, Werkzeuge, Doku. Diese
Seite ist die Checkliste dafür — damit nichts übersehen wird, und damit die
Entscheidungen begründet sind statt beiläufig getroffen.

Grundlage: `ADR-013` (Kontextspeicher-Graph), `ADR-017` (Neukonzeption der
Kontextsuche, samt Nachtrag zur Embedding-Frage) und `ADR-019` (Lebenszyklus-Klassen,
`ui_status`, Sammlungen). Die Suche selbst beschreibt
[kontextsuche.md](kontextsuche.md).

> **Vier Fallen vorweg**, weil sie alle **stumm** sind — sie führen nicht zu einem
> Fehler, sondern zu falschem Verhalten, das niemandem auffällt:
>
> 1. `VALID_UNTIL_DEFAULTS_DAYS` wird **von Hand** gepflegt. Ein fehlender Eintrag liefert
>    über `.get()` ein `None`, und `None` heißt „läuft nie ab". Ein Typ, der eigentlich
>    verfallen sollte, bliebe für immer stehen. (Ein Test hält die Vollständigkeit fest.)
> 2. Ein Typ mit `embedding: true`, dessen Embedding-Input am Ende **nur aus dem Titel**
>    besteht, ist keine thematische Suche, sondern eine unscharfe Titelsuche im
>    Vektorraum — mit Kosten und ohne Gewinn. Schritt 5 prüft genau das.
> 3. Ein Typ, dessen fachlicher Wert im **Metadata** steckt und der in `MODELL_METADATA`
>    fehlt, zeigt seine Felder überall — nur der Assistent sieht sie nie. Schritt 16.
> 4. `collection.schueler: true` sieht nach einer Anzeigeeinstellung aus, entscheidet
>    aber seit dem 26.09.2026 **auch**, ob Knoten dieses Typs ungefragt im Chat-Prompt
>    landen. Schritt 17.

## `taxonomy.yaml` ist eine Systemdatei

Sie liegt in `backend/app/context/`, neben ihrem Lader, und **nicht** in `config/`
(ADR-018 samt Nachtrag vom 02.09.2026). Der Ort ist die Aussage: `config/` wird im
Betrieb als ganzes Verzeichnis in den Container gemountet — eine Datei dort ist die
Datei auf dem Host und damit Sache der Schule. Diese ist es nicht; sie steckt im Abbild.
Geändert wird sie hier, im Entwicklungsprozess, und zwar so:

- **YAML-Änderung und Datenmigration gehören in denselben Merge.** Ein Typ, der aus der
  Taxonomie verschwindet, während seine Knoten noch in der Datenbank stehen, ist kein
  Übergangszustand, sondern ein Bestand ohne Zuständigkeit.
- **Jede Typ-Entscheidung bekommt eine Begründung als YAML-Kommentar** — ein Einzeiler
  genügt, aber er muss dastehen. Warum dieser Typ ein Embedding trägt (oder keins),
  warum diese Scopes, warum ruhend.
- **Das Backend prüft beim Start** (`app/context/taxonomy_check.py`) und **startet bei
  einer Abweichung nicht.** Geprüft wird gegen den Datenbestand (kommt jeder vorhandene
  `content_type` in der Taxonomie vor, und in der richtigen Kategorie?) und gegen die
  handgepflegten Tabellen in `app/context/taxonomy.py`. Der datenbankfreie Teil läuft
  zusätzlich in `scripts/check_production.py`; ein Test hält fest, dass das generierte
  `frontend/src/lib/taxonomy.js` zur YAML passt.

Der Abbruch ist Absicht und nicht bequem: Er nimmt die ganze Plattform mit, auch Chat und
Unterrichtsplanung. Die Alternative wäre ein stiller Betrieb mit Knoten, die kein Filter
mehr findet und keine Ansicht mehr einordnet — und das fällt erst Wochen später auf,
wenn niemand mehr weiß, welches Update es war.

---

## Vorab: Verdient der Typ seine Existenz?

Die erste Frage ist nicht *wie*, sondern *ob*. Jeder Typ kostet einen Durchlauf dieser
Checkliste, eine Zeile in der Rollen-Gewichtung, `ui_status`-Pflege, Label, Symbol,
Filter, Doku und einen Fall im Prüfsatz. Und Streichen ist nur billig, solange es keinen
Bestand gibt — mit Knoten wird daraus eine Datenmigration samt Referenzen.

> **Das Existenz-Kriterium** (Taxonomie-Bereinigung V1–V5, 02.09.2026): Ein Typ verdient
> seine Existenz, wenn er sich **(a)** in mindestens einer Mechanik von jedem anderen Typ
> unterscheidet — Kategorie-Verhalten, Scope-Defaults, `embedding`/`enrichment`,
> `scope_anchor`, Lebenszyklus-Klasse oder `valid_until`, Erzeugungsweg und Ort in der
> Oberfläche, Werkzeug-Preset — **oder (b)** als Filterbegriff oder eigenes Auswahlfeld
> fachlich gebraucht wird.

Wer beides nicht erfüllt, ist ein Etikett ohne Verhalten. Dann gibt es zwei bessere Wege:
ein **bestehender Typ mit einem Feld** (`felder:`, Schritt 9) oder **Daten statt Typ** —
ein `themengebiet` als Wurzel, Kanten, Aliase. Beispiel aus der Bereinigung:
`aufgabenblatt` ging in `arbeitsblatt` auf. Beide unterschieden sich nur in der Herkunft
(hochgeladen oder erzeugt), und die ist am Knoten ohnehin erfasst.

Die Antwort steht als Einzeiler im YAML-Kommentar des Typs, neben Klasse (Schritt 2) und
Embedding-Entscheidung (Schritt 4).

## Checkliste

### 1. Kategorie wählen

`backend/app/context/taxonomy.yaml`, unterhalb von `categories`. Vier Kategorien, und die
Wahl ist keine Geschmacksfrage — sie bestimmt Farbe, Vorgaben und die Erwartung an den
Inhalt:

| Kategorie | Was hineingehört |
|---|---|
| `document` | Ein Dokument, das jemand bereitstellt (Vorlage, Blatt, Quelltext) |
| `knowledge` | Curricular Gesetztes: Bildungsplan, Curriculum, Methode, Operator |
| `artifact` | Etwas Hergestelltes: Arbeitsblatt, Klausur, Stundenentwurf, Lernplan |
| `concept` | Ein Begriff oder Baustein einer Sache (Funktion, Bauteil, Fachbegriff) |

Die Kategorie ist das **einzige** Feld mit DB-Constraint
(`check_context_nodes_category`). Der `content_type` selbst ist in der Datenbank freier
Text — für ihn allein braucht es **keine Migration**.

### 2. Lebenszyklus-Klasse zuordnen

Jeder Typ gehört zu genau **einer von sechs Klassen** (ADR-019). Die Klasse beantwortet
vier Fragen — wer legt an, wer sieht und nutzt, wer pflegt, wer archiviert oder löscht —
und legt damit den **Ort in der Oberfläche** fest. Kein Typ ohne Klasse, keine Klasse
ohne Ort.

| Klasse | Typen (Beispiele) | Entsteht durch | Gepflegt von | Ort |
|---|---|---|---|---|
| **K1** Importiert-global | `fachplan`, `leitidee`, `operator` | Import-Skripte | niemand in der Oberfläche — eine neue Edition ersetzt | Bildungsplan-Ansichten, nur lesend |
| **K2** Fachschafts-Struktur | `curriculum`, `kapitel`, `lernsequenz` | Curriculum-Editor, Import | Fachschaft | Curriculum-Editor |
| **K3** Kuratierte Sammlungen | `methode`, `begriff`, `stoffsteckbrief`, `operatorenblatt` | Sammlung, Upload, Seed | wer den `write_scope` hat — meist die Fachschaft | Sammlung (Schritt 9) |
| **K4** Lehrkraft-Material | `arbeitsblatt`, `quelltext`, `klausur` | Upload, Übernahme aus der Bibliothek | Eigentümerin | „Meine Bausteine", „Alle Bausteine" |
| **K5** Lehrkraft-Planung | `jahresplan`, `unterrichtseinheit`, `unterrichtsstunde` | Unterrichtsplanung | Eigentümerin | Planner, dazu „Meine Bausteine" |
| **K6** Schüler-Artefakte | `schuelertext`, `lernplan`, `schuelerpraesentation` — **ruhend seit 0.41** (Schüler-Arbeit bleibt ein Produkt in der Werkstatt; Bestand: `scripts/schueler_bausteine_ueberfuehren.py`); `strukturierung` bleibt für Lehrkräfte | — | — | — |

**Was aus der Klasse folgt** — sie nimmt spätere Antworten vorweg:

- **K1/K2:** in `bp_curriculum_content_types`, sonst steht der Typ in der freien Liste
  (Schritt 14).
- **Planung** (Jahresplan, Einheit, Stunde): in `planung_content_types` — dann fehlt der Typ
  in „Alle Bausteine“, der Suche der Bibliothek, ihrer Facette, dem Graphen und „Neuer
  Baustein“; der Chat findet ihn weiter (seit 0.40).
- **K3:** der Kandidat für eine Sammlung (Schritt 9). Wer pflegt, entscheidet der
  `write_scope`, nicht die Klasse — nicht alles Kuratierte ist Sache der Fachschaft.
- **K4/K6:** Übernahme aus der Bibliothek regeln (Schritt 10); K6 ist immer
  `private`/`private` (Schritt 6), die Übernahme erzwingt das.
- **K5:** kein Material — `KEIN_MATERIAL` in `frontend/src/lib/material.js` (siehe Kopf der
  `taxonomy.yaml`).
- **Alle:** Löschen wird zu Archivieren, solange fremde Knoten auf den Knoten verweisen
  (ADR-019, F7).

**Findet sich keine Klasse** — weil es noch keinen Weg gibt, so einen Knoten anzulegen —,
ruht der Typ (Schritt 8), bis es ihn gibt.

Die Klasse steht als Einzeiler im YAML-Kommentar des Typs; die Zuordnung aller Typen
führt die Tabelle in ADR-019.

### 3. Symbol wählen

`icon:` am Typ, der Name einer [lucide](https://lucide.dev)-Komponente in
PascalCase (`icon: PencilRuler`). **Pflichtangabe** — die Startprüfung lehnt einen Typ
ohne Symbol ab.

Der Grund für die Strenge: Fehlt das Symbol, fällt der Typ auf das der Kategorie
zurück. Das sieht nicht kaputt aus, macht die Listen aber nutzlos — bis 09/2026 hatten
30 der 41 Typen kein eigenes Symbol, und in „Meine Bausteine" (fast nur `artifact`) trug
dadurch **jede** Zeile dasselbe Paket.

Wähle so, dass die *Sorte* unterscheidbar wird, nicht so, dass der Inhalt illustriert
wird. Verwandtes darf sich ähneln: Die drei Kompetenzebenen teilen `Target`, weil sie
Stufen desselben Gegenstands sind und in ihren Ansichten ohnehin eingerückt stehen.
Innerhalb von `artifact` prüft ein Test dagegen auf **durchweg** eigene Symbole.

`frontend/src/lib/node_icons.js` wird daraus **erzeugt** — nie von Hand ändern. Der
Generator schreibt daraus statische Importe; ein Name, den lucide nicht kennt, bricht
den Build, statt still auf ein Ersatzsymbol zu fallen.

### 4. Embedding: ja oder nein?

Das Kriterium aus dem ADR-017-Nachtrag lautet: **Soll dieser Baustein auffindbar sein,
ohne dass man weiß, dass es ihn gibt?** Nur dann `embedding: true`.

Drei Gründe sprechen dagegen:

- **Strukturknoten** — er trägt keinen eigenen Inhalt, sondern hält andere zusammen
  (`fachplan`, `curriculum`, `jahresplan`). Man sucht das Kapitel, nicht den Ordner.
- **Nur über den Namen gesucht** — man kennt ihn und schlägt ihn nach
  (`formatierungsvorlage`, `vokabelliste`). Dafür gibt es die Identifikation.
- **Fremdes Eigentum ohne Suchnutzen** — Schülertexte, Feedback, Lernpläne. Sie gehören
  einer Person, nicht dem Suchraum.

Die Entscheidung kommt als **Einzeiler-Begründung** als Kommentar neben den Eintrag in
`taxonomy.yaml`. Stand 11/2026: 30 von 46 Typen mit Embedding.

### 5. Bei „ja": den Embedding-Input gegenprüfen

⚠️ **Der Schritt, der am ehesten übersprungen wird.** Woraus besteht der Vektor
tatsächlich?

- `embedding_input` in `taxonomy.yaml` — die **einzige** Stelle, an der sich etwas gezielt
  weglassen lässt (Beispiel `unterrichtsstunde`: Titel und Thema, ausdrücklich **ohne**
  Verlaufsplan).
- `embedding_enrichment` — Felder, die zusätzlich hineinwandern.
- sonst der Vorgabeaufbau in `backend/app/context/embedding.py`.

**Ausweichquellen:** `"metadata.ablauf|content"` heißt *ablauf, sonst content* — der erste
nicht leere Teil gewinnt. Dafür gibt es einen Grund: Rüstet man einem bestehenden Typ ein
eigenes Suchfeld nach, verlören alle Bestandsknoten sonst still ihren Inhalt aus dem
Vektor. Mit der Ausweichquelle wird kein Knoten durch ein neues Feld schlechter
auffindbar; er wird nur besser, sobald es gefüllt ist.

**Ein eigenes Suchfeld statt des ganzen Textes** ist die Antwort auf einen Zielkonflikt,
der bei `methode` gemessen wurde (04.09.2026): Was einen Eintrag für Lesende reicher
macht, macht seinen Vektor unschärfer — ein ergänzter Variantensatz warf den Galeriegang
von Rang 1 auf 7. Wo ein Typ sowohl gelesen als auch gefunden werden soll, trennt man
beides: ein Feld für Menschen, ein Satz für die Suche.

Bleibt am Ende **nur der Titel** übrig, lautet die Entscheidung aus Schritt 4 „nein". Das
ist Identifikationsstoff, keine thematische Auffindbarkeit — `traegt_substanz()` in
`embedding.py` weist solche Knoten ab.

Ein bestehender Typ, dessen `embedding_input` sich ändert, braucht einen **Re-Embed**:
Die alten Vektoren sind dann aus etwas anderem gebildet und nicht mehr vergleichbar.

### 6. Sichtbarkeit: `scope_defaults`

`read_scope`/`write_scope` je Typ in `taxonomy.yaml`. Sie sind **Vorgaben für neue
Knoten**, keine Rechteprüfung — die liegt in `app/context/visibility.py` und gilt
einheitlich für alle Abfragewege.

Faustregel: Bildungsplan `global/global`, Fachschaftsmaterial `school/subject`,
Unterrichtsmaterial `group/private`, Schülerartefakte `private/private`,
**Planung der Lehrkraft** `group_teachers/group_teachers`.

⚠️ **`group` heißt alle Mitglieder — auch Schüler:innen.** Wer einen Typ anlegt, der
Vorbereitung enthält (Verlaufspläne, Reflexionen, Bilanzen), nimmt `group_teachers`:
Der Wert verlangt zusätzlich die Lehrkraft-Rolle. Der Unterschied fiel am 24.09.2026
auf, weil `unterrichtsstunde`, `unterrichtseinheit` und `jahresplan` auf `group` standen
und Schüler:innen derselben Gruppe sie über `GET /context/nodes` lesen konnten —
`metadata.reflexion` eingeschlossen (Alembic 0074).

⚠️ **Die Rangfolge steht an drei Stellen** (Datenbank-Bedingung
`check_context_nodes_scope_restrictivity`, `app/db/models.py`,
`taxonomy_check._SCOPE_RANG`). Ein neuer Scope-Wert muss in alle drei — und
`write_scope` darf nie weiter reichen als `read_scope`.

### 7. Lifecycle

`VALID_UNTIL_DEFAULTS_DAYS` in `backend/app/context/taxonomy.py` — **auch dann eintragen,
wenn der Wert `None` lautet** (siehe Falle 1 oben). Läuft der Typ zum Schuljahresende ab,
gehört er zusätzlich in `valid_until_default: schuljahresende` in der `taxonomy.yaml`. Das
tragen seit 22.12.2026 nur Unterrichtsstunde und -einheit: Sie hängen am Schuljahr einer
Gruppe. Schüler-Artefakte und Gliederung haben die Vorgabe verloren (Q, F11). Das
Schuljahresende ist kein allgemeines Verfallsdatum.

**Beides zugleich geht nicht.** Ein Tages-Offset *und* Schuljahresende an demselben Typ
wäre eine Frage der Aufrufreihenfolge, und die steht nirgends geschrieben — die
Startprüfung weist es ab. Stand 09/2026 trägt **kein** Typ einen Tages-Offset; wer den
ersten einführt, begründet ihn (die früheren 42 Tage waren ein verallgemeinertes Beispiel
aus ADR-013 und nie abgestimmt).

**Wo die Vorgabe wirkt:** als `before_insert`-Regel am Modell
(`_ablaufdatum_vorbelegen` in `app/db/models.py`, Ableitung in `app/context/ablauf.py`) —
nicht an den Aufrufern. Knoten entstehen an fünf Stellen, und keine geht durch die
andere; bis 04.09.2026 wandte **keine** davon die Vorgabe an, weshalb null von 19 134
Knoten ein Ablaufdatum trugen und der nächtliche Lauf nie etwas archivierte. Ein
ausdrücklich gesetztes Datum bleibt unangetastet, und beim **Ändern** gilt der übergebene
Wert unverändert — auch `null`. Wer einen ablaufenden Typ neu einführt, ergänzt ihn im
Formular-Hinweis (`SCHULJAHRESENDE_CONTENT_TYPES` in der erzeugten `taxonomy.js`); sonst
bekäme man beim Anlegen stillschweigend ein Datum, das man nicht gewählt hat.

### 8. `ui_status`: erscheint der Typ in Auswahlflächen?

`ui_status: aktiv | ruhend` in der `taxonomy.yaml` (fehlt das Feld, gilt `aktiv`).

**`ruhend` heißt: kein Formular, kein Filter, keine Such-Facette, keine Material-Liste.**
Vorhandene Knoten bleiben les-, such- und traversierbar, und die Schnittstelle nimmt sie
weiterhin an — es ist eine Aussage über die Oberfläche, keine Rechteprüfung (die steht in
`visibility.py`).

Die Frage dahinter ist einfach: **Gibt es einen Weg, so einen Knoten anzulegen?** Wenn
nein, gehört der Typ nicht in eine Auswahlliste — dort wäre er ein Versprechen, das die
Anwendung nicht einlöst. Der Wechsel `ruhend → aktiv` gehört in dasselbe Arbeitspaket wie
der Erzeugungsweg und bekommt eine Einzeiler-Begründung in der YAML.

Für die meisten Artefakt-Typen ist dieser Weg die **Übernahme aus der Bibliothek**
(Schritt 10) — sie bietet ruhende Arten selbst nicht an, sonst unterliefe sie den
`ui_status`, statt ihn einzulösen.

Im Frontend filtern die Helfer in `frontend/src/lib/knotentypen.js` — **nicht**
`RUHENDE_CONTENT_TYPES` direkt verwenden. Sie kennen die Ausnahme, die man sonst
übersieht: Im Editor eines bestehenden Knotens bleibt **sein eigener Typ wählbar**, auch
wenn er ruht. Sonst stünde dort ein leeres Auswahlfeld, und das Speichern schriebe
stillschweigend etwas anderes.

### 9. Sammlung: bekommt der Typ eine eigene Ansicht?

Ein `collection:`-Block in der `taxonomy.yaml` erzeugt `/knowledge/collections/<typ>`:
Liste, Filter, Formular-Editor, Detailansicht. Ohne ihn gibt es keine — der Typ bleibt
über Suche, „Alle Bausteine" und Auswahlfelder erreichbar. Was die einzelnen Schlüssel
bedeuten, steht im Kopf der `taxonomy.yaml`; hier die Entscheidungen.

- **Ob überhaupt.** Gebaut ist der Mechanismus für K3 (Schritt 2), aber nicht jeder
  K3-Typ hat schon eine Sammlung: `konvention`, `funktion`, `bauteil` und `themengebiet`
  nicht. K4–K6 nie — ihr Ort ist „Meine Bausteine". K1 und K2 haben eigene Ansichten.
- **`felder:` steht neben `collection:`, nicht darin.** Das Metadaten-Schema gilt auch
  ohne Sammlung; Editor, Backend-Prüfung (`app/context/metadata.py`) und Spalten lesen
  dieselbe Stelle. Darin eingehängt, verlöre ein ruhender Typ seine Feldprüfung, ohne dass
  es auffiele.
- **`spalten` und `filter`** nennen feste Spalten (`titel`, `fach`, `status`,
  `geaendert`) oder Feldnamen. **`fach` im Filter macht die Sammlung fachgebunden** — sie
  erscheint dann im Fachschafts-Abschnitt der Fachseite.
- **`relationen`** ist eine kuratierte Auswahl, keine Liste aller möglichen Kanten:
  Angeboten wird nur die Richtung, die an diesem Typ entsteht. Ohne Eintrag kein
  Verknüpfen-Dialog.
- **`content`** — Pflicht, wenn ein Knoten ohne Text nur über seinen Namen auffindbar
  wäre. Bei `embedding: true` ohnehin: sonst bleibt ein Titel-Vektor (Schritt 5).
- **`sidebar`**: Vorgabe nein. Wer einen Eintrag in der Navigation will, begründet ihn.
- **`schueler`** wirkt doppelt — auf die Gruppenansicht **und** auf den Chat-Prompt
  (Schritt 17).

**Die Startprüfung lehnt ab** (`pruefe_schema_konsistenz` in `app/context/metadata.py`,
aufgerufen aus `taxonomy_check.py`): Spalten oder Filter, die weder feste Spalte noch Feld
sind; Relationen, die kein erlaubter Kantentyp sind oder kein `label` tragen; ein
`sidebar`, das kein Wahrheitswert ist; eine Sammlung ohne `beschreibung`; Felder mit
unbekanntem Typ, ohne `label` oder — bei `auswahl` — ohne `werte`. Und **eine Sammlung an
einem ruhenden Typ**: eine Ansicht, in der sich nichts anlegen lässt.

### 10. Übernahme aus der Bibliothek: erlaubt oder nicht?

`backend/app/artifacts/uebernahme.py`. „Als Baustein speichern" macht aus einem
Bibliotheks-Artefakt einen Knoten (AP8) — für viele Typen **der** Erzeugungsweg und damit
die Voraussetzung dafür, dass Schritt 8 `aktiv` sagen darf.

Jeder Typ der Kategorien `document` und `artifact` gehört in genau eine von drei Listen:

| Liste | Bedeutung |
|---|---|
| `LEHRKRAFT_TYPEN` | Lehrkräfte und Admins dürfen ihn aus einem Artefakt anlegen |
| `SCHUELER_TYPEN` | Schüler:innen ebenfalls — dann **erzwungen** `private`/`private` |
| `NICHT_UEBERNEHMBAR` | nicht übernehmbar, mit Begründung als Wert |

Ein Typ darf in beiden Rollenlisten stehen (`strukturierung` ist rollenoffen), aber nie
gleichzeitig in einer Rollenliste und in `NICHT_UEBERNEHMBAR`.

**Der Wächtertest zwingt zur Entscheidung.** `test_uebernahme_typen_vollstaendig` in
`tests/unit/test_uebernahme.py` fällt um, sobald ein Typ in keiner Liste steht. Das ist
Absicht: Ohne ihn fiele ein neuer Typ stillschweigend aus der Übernahme heraus — nicht
als Ablehnung, sondern als Lücke, die niemandem auffiele.

Zu klären ist außerdem, aus welcher **Artefaktart** er entstehen kann
(`UEBERNEHMBARE_KINDS`, heute `document` und `mermaid`) und ob der Knotentext daraus
etwas Lesbares wird — ein Knoten, der außer dem Titel nichts trägt, ist derselbe Fehler
wie in Schritt 5.

### 11. Rollen-Gewichtung

`_SCHUELER_BONUS` / `_LEHRKRAFT_BONUS` in `backend/app/context/taxonomy.py`. Ein
**Vorzug, kein Filter**, und klein (≤ 0,05). Bildungsplan-Typen bleiben neutral (0), damit
der Prüfsatz auf reinem BP-Bestand vergleichbar bleibt. Kein Eintrag heißt neutral — das
ist ein zulässiges Ergebnis, aber eine bewusste Entscheidung.

### 12. Kanten festlegen

Mit welchen Typen steht der neue in Beziehung, über welche Relation? Der
[Netzwerkgraph](#netzwerkgraph-der-kontexttypen) unten zeigt den Bestand — **er ist
mitzupflegen**, sonst veraltet er mit dem ersten neuen Typ.

Eine **neue Relation** (nicht bloß eine neue Kante zwischen bestehenden Typen) braucht
sehr wohl eine Migration: Sie ist per CHECK gebunden
(`check_context_edges_relation`, `app/db/models.py`).

### 13. Migration — was wirklich nötig ist

| Änderung | Migration? |
|---|---|
| neuer `content_type` | **nein** (freier Text in der DB) |
| `content_type` entfernt oder umbenannt | **ja** — Daten-Update, im selben Merge wie die YAML. Sonst verweigert die Startprüfung den Start (und das zu Recht) |
| neue Relation | **ja** (CHECK-Constraint erweitern) |
| neuer Index | ja, wenn eine Abfrage ihn braucht |
| Backfill der Embeddings | kein Schema, aber ein Lauf (`scripts/`) |

### 14. Oberfläche

- `frontend/src/lib/taxonomy.js` — `CONTENT_TYPE_LABELS` (deutsches Label; der Spiegel
  deckt heute alle 44 Typen ab, das soll so bleiben). Bei importierten
  Bildungsplan-/Curriculum-Typen zusätzlich `BP_CURRICULUM_CONTENT_TYPES`, sonst taucht
  der Typ in der freien Liste `/knowledge/all` auf.
- Das Symbol ist **kein** Punkt mehr für diese Liste: Es steht seit 09/2026 als `icon:`
  in der Taxonomie (Schritt 3), und `NodeTypeIcon.svelte` liest nur noch die daraus
  erzeugte `node_icons.js`.
- **Aliase sind ebenfalls kein Punkt:** Weitere Namen hat seit Migration 0057 *jeder*
  Knoten (Tabelle `node_aliases`, Pflege über `AliasFeld.svelte` in beiden Editoren).
  Ein neuer Typ bekommt sie geschenkt. Nur wenn sie in seinen **Embedding-Input** sollen,
  gehört `aliases` in sein `embedding_input` — dann lädt `braucht_aliase()` sie
  automatisch nach.

### 15. Werkzeuge

Erscheint der Typ in einer Werkzeugbeschreibung des Chats (`backend/app/chat/router.py`,
z. B. die Aufzählung „`leitidee`, `methode`, `themengebiet`")? Werkzeugbeschreibungen
sind Prompt-Text: Was dort nicht steht, wählt das Modell seltener.

### 16. Was das Modell sieht

`MODELL_METADATA` in `backend/app/context/taxonomy.py`. Welche **Metadatenfelder** des
Typs gehen in den Kontext des Assistenten? Kein Eintrag heißt: keine — und das ist für
die meisten Typen richtig, weil die Spalte vor allem Import-Interna trägt (`bp_id`,
`breadcrumb`, `reihenfolge`).

⚠️ **Eine dritte stumme Falle.** Ein Typ, dessen Wert im Metadata steckt und der hier
fehlt, verliert ihn **lautlos**: Die Felder stehen in der Oberfläche, der Editor pflegt
sie, die Sammlung zeigt sie — nur der Assistent hat sie nie gesehen. Nachweisbar ist das
erst an einer Antwort, die es nicht gibt. Die Frage lautet deshalb nicht „brauchen wir
das?", sondern: *Welche dieser Felder würde eine Lehrkraft im Gespräch nennen?* Bei
`stoffsteckbrief` ist es die Eigenschaftstabelle, bei `begriff` sind es die
Fehlvorstellungen und die bevorzugte Bezeichnung.

Drei Regeln dazu:

- **Whitelist, nicht „alles Metadata".** Ein SVG im Metadata (`illustrationen[].svg`,
  `schaltzeichen.svg`) ist im Pilot bis 47 kB groß — pauschal mitgegeben stünde mehr
  Grafikmarkup im Prompt als Unterrichtsinhalt. `ohne_svg` in `app/context/modellsicht.py`
  entfernt den Schlüssel in jeder Tiefe; was das Bild zeigt, steht in `beschreibung`.
- **Nicht dieselbe Liste wie der Embedding-Input** (Schritt 5). Die Eigenschaftstabelle
  gehört ins Gespräch, aber nicht in den Vektor: Dort machte sie alle Stoffe einander
  ähnlich. Umgekehrt gehören Fehlvorstellungen ins Gespräch, aber nicht in den Vektor —
  sie zögen die Fragen an, die sie widerlegen sollen.
- **Gliedert der Typ seinen Text in Abschnitte, gehört er in `ABSCHNITTS_TYPEN`.**
  Sonst schneidet die Kürzung bei 800 Zeichen mitten hinein. `begriff` und
  `stoffsteckbrief` folgen `_Format.md` (Definition, „### Erklärung", „### Beispiele")
  und werden deshalb abschnittsweise gekürzt: Kern vollständig (bis 2 500 Zeichen),
  Beispiele nach Budget (1 500 insgesamt). Für Typen ohne solche Gliederung ist der harte
  Schnitt richtig.
- **Ein Unterfeld statt des ganzen Objekts: Punktpfad.** `"schaltzeichen.kennung"` in der
  Whitelist holt nur dieses Unterfeld und legt es unter demselben Pfad ab — so kommt
  `schaltzeichen.norm` nicht mit, nur weil die Kennung gebraucht wird (`bauteil`, 0.14).
- **Ein Feld, das nicht im Feldschema steht, ist begründungspflichtig.** Ein Test
  (`test_context_taxonomy.py::TestModellMetadata`) prüft die Whitelist gegen `felder:`
  und lässt Ausnahmen nur dort zu, wo sie namentlich eingetragen sind — heute
  `stoffsteckbrief.eigenschaften`, das als verschachteltes Objekt kein Feldtyp sein kann,
  und die beiden Unterfelder des Schaltzeichens bei `bauteil` (der Typ hat kein
  Feldschema).

### 17. Darf der Typ ungefragt in einen Chat?

Das Flag `collection.schueler` in `taxonomy.yaml`. Es beantwortete ursprünglich nur eine
Anzeigefrage („erscheint die Sammlung im Abschnitt *Nachschlagen* der
Unterrichtsgruppen-Seite auch für Schüler:innen?"). Seit der Vorab-Suche (ADR-017,
Nachtrag vom 26.09.2026) hat es eine zweite Wirkung: `VORAB_TYPEN` leitet sich daraus
ab, und Knoten dieser Arten landen **ohne Nachfrage** im System-Prompt jeder passenden
Chat-Nachricht.

⚠️ **Die vierte stumme Falle**, und sie geht in beide Richtungen. Wer das Flag setzt,
weil die Sammlung in der Gruppenansicht auftauchen soll, öffnet zugleich den Weg in den
Prompt. Wer es weglässt, weil die Sammlungsansicht nicht gebraucht wird, sperrt den Typ
lautlos aus dem Chat aus — der Assistent findet ihn dann nur noch, wenn er von sich aus
sucht, und das tut er gemessen nicht zuverlässig.

Die Frage dahinter ist in beiden Fällen dieselbe und eine gute: *Ist das etwas, das
Schüler:innen im Unterricht in die Hand bekommen?* Ja bei Fachbegriffen, Stoffsteckbriefen,
Methoden- und Operatorenblättern. Nein bei Planungsvokabular der Lehrkraft und bei
Bildungsplan-Kompetenzen — letztere sind zahlreich genug, jeden Prompt zu füllen, und
beantworten die Frage einer Lehrkraft, nicht die einer Schülerin.

Fällt die Antwort auseinander (Sammlung ja, Prompt nein — oder umgekehrt), ist das Flag
zu teilen. Heute deckt eine Frage beide Fälle; das ist keine Zusage für immer.

**Beispiel für einen eigenen Weg: `hilfe_abschnitt` (0.69).** Die Hilfe soll ungefragt in den
Prompt, aber nicht nach der Regel der Fachbausteine: Mit `VORAB_SCHWELLE` 0,45 bekämen rund 170
Nachrichten aus den gemessenen Szenarien einen Hilfe-Abschnitt. Der Typ setzt deshalb kein
`collection.schueler` und hat einen eigenen Zweig in `search.vorab` mit eigener, gemessener
Regel. Wer einen Typ hat, der ungefragt in den Prompt soll, aber anders als die Fachbausteine,
nimmt diesen Weg: [Hilfe als Kontext für den Chat](hilfe-im-chat.md).

### 18. Prüfsatz

Mindestens **ein Fall** in `config/search_eval.yaml`. Ohne ihn ist nicht messbar, ob der
neue Typ die Suche verbessert oder bestehende Treffer verdrängt. Vorgehen:
[kontextsuche.md](kontextsuche.md#ändern-und-messen).

### 19. Dokumentation

Nutzer-Doku (`docs/user/bibliothek.md`) und, wenn der Typ verwaltet wird, Admin-Doku.
Und diese Seite: Graph ergänzen. Außerhalb des Repositorys: die Zuordnungstabelle in
ADR-019 um eine Zeile (Klasse, Entstehung, Pflege, Ort, `ui_status`).

---

## Netzwerkgraph der Kontexttypen

Welcher Typ steht üblicherweise mit welchem in Beziehung. Nützlich für zwei Fragen: Welche
Kanten braucht ein neuer Typ? Und welche Wege nimmt eine Traversierung?

**Lesehilfe**

- Pfeilrichtung wie in ADR-013: A `part_of` B heißt „A ist Teil von B".
- **Durchgezogen** = es gibt einen Erzeuger im Code. **Gestrichelt** = Konvention aus
  ADR-013, für die (noch) kein automatischer Erzeuger existiert; solche Kanten entstehen
  heute nur von Hand über `POST /context/edges`.
- ◆ = `embedding: true` (thematisch auffindbar). Alle übrigen sind über Name, Aufzählung
  und Traversierung erreichbar — nicht über Ähnlichkeit.
- `node_engagement` (Lernstand: Mensch/Gruppe ↔ Wissen) ist **kein** Teil dieses Graphen:
  eigene Tabelle, eigene Semantik.

```mermaid
flowchart LR
  classDef emb fill:#dbeafe,stroke:#3b82f6,color:#1e3a5f
  classDef plain fill:#f1f5f9,stroke:#94a3b8,color:#334155

  subgraph BP["Bildungsplan (global)"]
    fachplan[fachplan]:::plain
    leitidee["leitidee ◆"]:::emb
    ik["ik_kompetenz ◆"]:::emb
    pkg["pk_gruppe ◆"]:::emb
    pk["pk_kompetenz ◆"]:::emb
    lp[leitperspektive]:::plain
    lpa["leitperspektive_aspekt ◆"]:::emb
    op["operator ◆"]:::emb
  end

  subgraph LFDB["LFDB (global)"]
    lfdbb[lfdb_baustein]:::plain
    lfdbt["lfdb_themenblock ◆"]:::emb
    lfdbk["lfdb_kompetenz ◆"]:::emb
  end

  subgraph LL["Leitlinien der Schule (school, 0.50)"]
    lb[leitbild]:::plain
    lba["leitbild_aspekt ◆"]:::emb
  end

  subgraph CURR["Schulcurriculum (subject/school)"]
    curriculum[curriculum]:::plain
    kapitel["kapitel ◆"]:::emb
    lernsequenz[lernsequenz]:::plain
    verlaufsplan[verlaufsplan]:::plain
  end

  subgraph UP["Unterrichtsplanung (private/group)"]
    jahresplan[jahresplan]:::plain
    ue["unterrichtseinheit ◆"]:::emb
    stunde["unterrichtsstunde ◆"]:::emb
  end

  subgraph MAT["Material (document/artifact)"]
    quelltext["quelltext ◆"]:::emb
    lerntext["lerntext ◆"]:::emb
    arbeitsblatt["arbeitsblatt ◆"]:::emb
    aufgabe["aufgabe ◆"]:::emb
    klausur["klausur ◆"]:::emb
    methode["methode ◆"]:::emb
    methodenblatt["methodenblatt ◆"]:::emb
    operatorenblatt["operatorenblatt ◆"]:::emb
  end

  subgraph WERK["Werkstatt-Wissensgraph (themengebiet-verankert)"]
    themengebiet["themengebiet ◆"]:::emb
    funktion["funktion ◆"]:::emb
    bauteil["bauteil ◆"]:::emb
    begriff["begriff ◆"]:::emb
    stoff["stoffsteckbrief ◆"]:::emb
    code["code_beispiel ◆"]:::emb
  end

  subgraph HILFE["Hilfe der Plattform (global, Abgleich beim Start, 0.69)"]
    hilfe["hilfe_abschnitt ◆"]:::emb
  end

  subgraph SUS["Schüler-Artefakte (private, alle ruhend bis 0.9)"]
    schuelertext[schuelertext]:::plain
    feedback[feedback_text]:::plain
    lernplan[lernplan]:::plain
    strukturierung[strukturierung]:::plain
    schuelerpraesentation[schuelerpraesentation]:::plain
  end

  %% Bildungsplan-Hierarchie (scripts/import_bildungsplan.py)
  ik -->|part_of| leitidee -->|part_of| fachplan
  pk -->|part_of| pkg -->|part_of| fachplan
  ik -->|develops| pk
  ik -->|related_to| ik
  ik -->|references| lpa -->|part_of| lp
  lfdbk -->|part_of| lfdbt -->|part_of| lfdbb

  %% Curriculum (Import, Relink, Neuanlage-Route)
  curriculum -->|part_of| fachplan
  kapitel -->|part_of| curriculum
  lernsequenz -->|part_of| kapitel
  lernsequenz -->|references| ik
  lernsequenz -->|develops| pk
  %% Verweise in den Hinweisen (Editor, Assistent, Import): Leitperspektiven und Leitlinien
  lernsequenz -->|references| lp
  lernsequenz -->|references| lpa
  lernsequenz -->|references| lb
  lernsequenz -->|references| lba
  %% Jahresverlaufsplan (BD, 0.59): je nach Planungsart auf Lernsequenzen oder Kapitel
  %% (verlaufsplan.bezugskanten_abgleichen, docs/dev/jahresverlaufsplan.md)
  verlaufsplan -->|references| lernsequenz
  verlaufsplan -->|references| kapitel

  %% Unterrichtsplanung (planning/service.py, router.py, assistant_tools.py)
  ue -->|part_of| jahresplan
  ue -->|references| kapitel
  stunde -->|part_of| ue
  stunde -->|follows| stunde

  %% Material (Konvention; Erzeuger folgen mit Material-Werkstatt/manuellem Verknüpfen)
  lerntext -.->|derived_from| quelltext
  arbeitsblatt -.->|references| ik
  aufgabe -.->|references| ik
  aufgabe -.->|references| methode
  aufgabe -.->|references| op
  klausur -.->|references| ik
  methodenblatt -.->|references| methode
  operatorenblatt -.->|references| op
  stunde -.->|references| arbeitsblatt
  stunde -.->|references| methode

  %% Werkstatt (Konvention aus ADR-013, Arduino-Beispiel)
  funktion -.->|part_of| themengebiet
  bauteil -.->|part_of| themengebiet
  begriff -.->|part_of| themengebiet
  begriff -.->|related_to| begriff
  begriff -.->|requires| begriff
  begriff -.->|is_a| begriff
  begriff -.->|references| ik
  stoff -.->|is_a| begriff
  stoff -.->|related_to| begriff
  stoff -.->|references| ik
  bauteil -.->|used_with| funktion
  code -.->|references| funktion

  %% Schüler-Artefakte (Konvention)
  feedback -.->|references| schuelertext
  lernplan -.->|derived_from| aufgabe
  strukturierung -.->|references| ik
```

### Nicht im Graphen

- **Typen ohne typische Kanten** — sie werden angeheftet oder gefunden, aber (noch) nicht
  verknüpft: `formatierungsvorlage`, `vokabelliste`, `praesentation` ◆, `konvention` ◆,
  `sozialform`, `pruefungsanforderung` ◆. Wer einem von ihnen Kanten gibt, trägt ihn in
  den Graphen ein. (Drei davon tragen ein Embedding — auffindbar sind sie also, nur nicht
  verknüpft.)
- **Aspekt ↔ Leitlinie** (`leitbild_aspekt` → `leitbild`) ist **keine Kante**, sondern das
  Kürzel in `metadata.leitlinie` (0.50). Begründung in `app/context/leitlinien.py`.
- **`supersedes`** verbindet Fassungen **desselben** Typs (Bildungsplan-Editionen) und ist
  deshalb keine Typ-zu-Typ-Kante.
- **`requires`** (kuratierte didaktische Voraussetzung, Kompetenz → Kompetenz) hat laut
  ADR-013 bewusst keinen automatischen Erzeuger — aufnehmen, sobald die
  Fachschafts-Kuratierung existiert.
- **`node_engagement`** (`introduced`/`knows`/`mastered`/`struggles_with`) ist die
  Beziehung Mensch/Gruppe ↔ Wissen und lebt außerhalb des Kantenmodells.

### Stand der Prüfung

Gegen den Code geprüft am 01.09.2026 (Vorlage: Entwurf vom 31.08.2026), nachgezogen am
02.09.2026 auf die Bereinigung V1–V5 (41 Typen). Drei Korrekturen gegenüber dem Entwurf,
alle in dieselbe Richtung — im Zweifel war eine Kante als „im Code erzeugt" gezeichnet,
obwohl sie Konvention ist:

- `reflexion --reflects_on--> stunde` war **gestrichelt**: Es gab keinen Erzeuger und
  keine `reflexion`-Knoten — die Nachbereitung liegt als Metadatum an der Stunde
  (`planning/review_service.py`). **Der Typ ist mit AP3 entfallen** (V3), die Kante mit
  ihm; `metadata.reflexion` steht seither im `embedding_input` der Stunde, damit „Was
  habe ich mir zu X notiert?" beantwortbar bleibt.
- `ik --related_to--> ik` ist **durchgezogen**: Der Bildungsplan-Import legt die Kante an
  (`scripts/import_bildungsplan.py`, Vorgabe-Relation für Querverweise).
- Die `part_of`-Kanten des Werkstatt-Teilgraphen sind **gestrichelt**: `themengebiet`
  kommt im Code nur in der Taxonomie, einer Ankertyp-Liste und einem Prompt-Hinweis vor —
  einen Erzeuger für diese Kanten gibt es nicht.
