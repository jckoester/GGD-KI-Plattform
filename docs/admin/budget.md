# Budget-System

## Konzept

Jede Nutzerin und jeder Nutzer hat ein Budget in Euro **je Unterrichtswoche**. Günstigere
Modelle verbrauchen es langsamer; leistungsstärkere schneller.

**Es wird nichts zurückgesetzt.** Die persönliche Obergrenze wächst jede Unterrichtswoche
um den eingetragenen Betrag, der Verbrauch läuft das Schuljahr durch. Was in ruhigen Wochen
übrig bleibt, steht in dichten Wochen zusätzlich zur Verfügung — Ferien und
Klassenarbeitsphasen gleichen sich dadurch von selbst aus.

Damit daraus kein Ansparkonto wird, eilt die Obergrenze dem Verbrauch höchstens
`vorsprung_wochen` Wochenbeträge voraus (Vorgabe: 5, bis 0.80: 3). Wer ein halbes Jahr nichts nutzt,
sammelt kein halbes Jahr an. Das ist die Tempobegrenzung, die früher die monatliche
Rücksetzung übernommen hat.

Welche Wochen Unterrichtswochen sind, steht im laufenden Schuljahr auf der Ferienseite; Ferienwochen bekommen
keine Zuteilung. Die **Jahressumme** ist `Wochenbetrag × Unterrichtswochen` — der Betrag,
auf den sich die Schule festlegt. Die Admin-Oberfläche zeigt ihn beim Eintragen an.

Überschreitungen lehnt der Proxy ab; die Plattform zeigt Nutzer:innen dann eine
verständliche Meldung.

### Währung — die Stelle, an der ein Budget still danebenliegt

Budgets sind in Euro gedacht. Durchgesetzt werden sie gegen die Preise in der
LiteLLM-Config, und **beide müssen dieselbe Einheit haben.** Welche das ist, sagt
`LITELLM_PRICE_CURRENCY`:

- **`EUR`** — die Preise sind bereits Euro, es wird **nicht umgerechnet** (Faktor 1,0).
  Der Regelfall bei Anbietern, die in Euro abrechnen; IONOS listet ausschließlich
  Euro-Preise.
- **`USD`** *(Vorgabe)* — die Preise sind Dollar, EUR-Budgets werden mit dem monatlich
  abgerufenen EZB-Kurs umgerechnet.

> ⚠️ **Warum Euro-Preise nicht „mal eben" umgerechnet werden sollten.** Wer sie zum
> Tageskurs in Dollar einträgt, friert diesen Kurs in der Config ein — das Budget rechnet
> aber mit dem *aktuellen*. Beide kürzen sich nur, solange die Kurse gleich sind:
>
> ```
> Anbieter berechnet:  N × P_eur
> LiteLLM zählt:       N × P_eur × K_config     ← eingefroren
> Budget erlaubt:      B_eur × K_jetzt          ← aktuell
> ⇒ erlaubter Verbrauch = B_eur × (K_jetzt / K_config)
> ```
>
> Wertet der Euro auf, überschreitet die Schule ihr Budget genau um diesen Faktor — Monat
> für Monat. Nichts schlägt fehl, Statistiken sehen plausibel aus, die Rechnung ist
> trotzdem zu hoch. Mit `EUR` entfällt die Umrechnung und damit das Risiko vollständig.

**Kein pauschaler Sicherheitsabschlag.** Naheliegend wäre, die Budgets um einige Prozent zu
kürzen. Das ist aber das falsche Werkzeug: Der Abschlag wirkt auf die *Zuteilung*, das
Kursrisiko auf den *tatsächlichen Verbrauch* — er kostet also ein Vielfaches dessen, was er
absichert, wirkt nur in eine Richtung, und macht jede angezeigte Zahl (auch die
Jahressumme) falsch. Wer Sicherheit will, verteilt weniger als den vollen Jahrestopf; das
ist transparent und tut dasselbe.

**Im Mischbetrieb** bleibt für den umgerechneten Anteil ein Restrisiko. Es wird sichtbar
statt überdeckt: `python scripts/check_litellm_config.py` meldet Modelle, deren Preise
nicht zur eingestellten Währung passen können — erkennbar daran, dass sie **keine eigene
`api_base`** haben und ihre Preise deshalb aus LiteLLMs eingebauter Tabelle beziehen, die
durchgängig in **USD** geführt wird (bei Mistral nachgeprüft).

> **Einen Rückfall auf ein anderes Modell gibt es nicht.** Budget aufgebraucht heißt:
> keine Nutzung bis zum nächsten Zeitraum (siehe [Modell-Szenarien](modell-szenarien.md)).
>
> **Hinweis für die Fehlersuche:** Der HTTP-Status dieser Ablehnung ist **nicht**
> festgelegt — LiteLLM 1.83.7 antwortet mit `400`, ältere Fassungen mit `429`. Maßgeblich
> ist `type: budget_exceeded` im Antwortkörper; danach sucht auch das Backend. Wer im
> Proxy-Log nach `429` filtert, findet die Fälle nicht.

## Budget-Tiers konfigurieren

Die Budget-Stufen (`/budget`) legen fest, wie viel Budget welcher Gruppe **je
Unterrichtswoche** zusteht. Bearbeitet wird sie meist über `/budget`; die Oberfläche schreibt
die Datei neu (Kommentare gehen dabei verloren).

```yaml
einheiten_je_euro: 10000
vorsprung_wochen: 5

nachschlag:                    # seit 0.81, optional
  kontingent_je_halbjahr: 5
  schwelle_anteil: 0.15

grades:
  5:
    wochenbudget_eur: 0.04
  12:
    wochenbudget_eur: 0.14
roles:
  teacher:
    wochenbudget_eur: 0.31
```

- `grades` gilt für Schüler:innen und wird über den Jahrgang zugeordnet.
- `roles` gilt für alle anderen Rollen (z. B. `teacher`, `admin`).
- Hat eine Schülerin sowohl einen Jahrgangs- als auch einen Rollen-Eintrag,
  hat der Jahrgangs-Eintrag Vorrang.
- `vorsprung_wochen`: wie viele Wochenbeträge sich höchstens ansammeln.
- `nachschlag`: siehe [Schultopf und Nachschlag](#schultopf-und-nachschlag-seit-081).

Eine Änderung der Wochenbeträge greift mit dem nächsten Zuteilungslauf (montags).

## Bildgenerierung

Bildgenerierung hat **kein separates Kontingent** — der Bild-Aufruf läuft über den
Virtual Key der Nutzer:in und zählt gegen **dasselbe** Budget wie
Chat-Nachrichten. Ein Bild ist dabei in der Regel **teurer** als eine Textnachricht,
verbraucht das Budget also schneller (bewusst so). Ist das Budget erschöpft, lehnt
LiteLLM auch den Bild-Aufruf ab, und der Assistent formuliert eine Absage — mit dem
Hinweis auf die nächste Unterrichtswoche und den Nachschlag, nicht als technischer Fehler.

Die Bild-Kosten werden mitgebucht: Das Backend liest den `x-litellm-response-cost`-Header
des Bild-Aufrufs und addiert ihn zu `messages.cost_usd` / `total_cost_usd`. Für bekannte
Modelle (z. B. `gpt-image-*`) liefert LiteLLM diesen Header automatisch. Für Custom-/lokale
Bild-Modelle ohne hinterlegtes Pricing in der LiteLLM-Config `input_cost_per_image` setzen —
sonst zählt der Bild-Spend 0.

## Cron-Jobs

Zwei automatische Jobs sorgen dafür, dass Budgets korrekt verwaltet werden:

| Job | Zeitplan | Beschreibung |
|-----|---------|-------------|
| ECB-Wechselkurs abrufen | 1. des Monats, 06:00 Uhr | Holt den aktuellen EUR→USD-Kurs |
| Team-Abgleich | 1. des Monats, 07:00 Uhr | Gleicht die LiteLLM-Team-Zugehörigkeit an (Jahrgang/Rolle) |
| **Budget-Zuteilung** | **montags, 05:00 Uhr** | Hebt die Obergrenzen um einen Wochenbetrag an |

Bei Bedarf manuell ausführen:

```bash
docker compose exec backend python scripts/refresh_ecb_rate.py
docker compose exec backend python scripts/monthly_team_reconcile.py
docker compose exec backend python scripts/weekly_budget_accrual.py --dry-run
```

> Der Zuteilungslauf ist **idempotent**: Zweimal in derselben Unterrichtswoche ausgeführt
> bucht er einmal. Fällt er aus, holt der nächste die fehlenden Wochen nach — begrenzt
> durch denselben Vorsprung, ein ausgefallener Cron ist also kein Freibrief. In
> Ferienwochen tut er nichts.

## Schuljahreswechsel

**Der einzige Reset im ganzen Modell — und er braucht keinen eigenen Lauf.**

Sobald auf der Ferienseite (`/settings/holidays`) ein neues Schuljahr laufend ist, erkennt der Zuteilungslauf
das am Merkposten (`budget_accrual.schuljahr`) und setzt beim ersten Lauf des neuen Jahres
**Obergrenze und Verbrauch** neu. Kommt dieser Lauf in der ersten Unterrichtswoche, startet die
Nutzerin mit genau einem Wochenbetrag.

**Ein später erster Lauf zählt wie ein pünktlicher.** Kommt er erst Wochen nach Schulbeginn,

- **Verbrauch:** steht danach auf dem Verbrauch seit Schulbeginn, nicht auf 0. Der Lauf liest ihn
  einmal für alle Konten aus den Ausgabe-Protokollen von LiteLLM (SpendLogs), mindestens aber die
  Kosten der Chat-Nachrichten. Sind die SpendLogs nicht erreichbar, gelten die Nachrichten. Denen
  fehlen gelöschte Chats sowie Titel und Begriffe.
- **Wochen:** Gebucht werden alle Unterrichtswochen bis zum Lauf, gedeckelt wie jede Woche. Was der
  Deckel abschneidet, geht in den Schultopf.
- **Zuschläge des neuen Jahres:** zählen mit, auch wenn sie schon verbraucht sind.

Der Trockenlauf (`--dry-run`) zeigt je Konto Grenze und Verbrauch vorher und nachher.

**Reste wandern nicht ins nächste Schuljahr.** Das ist die Zusage, die auch in der
Admin-Oberfläche steht: Was im Juli übrig ist, ist im September nicht mehr da. In den
Sommerferien teilt der Lauf nichts zu und setzt nichts zurück; bis zur ersten Unterrichtswoche
bleibt der Rest des alten Jahres also nutzbar. Wer es
verwenden will, hebt die Wochenbeträge rechtzeitig an — dafür ist die Hochrechnung da.

Checkliste zum Wechsel (ausführlich im [Runbook](../runbooks/schuljahreswechsel.md)):

1. Das neue Schuljahr auf der Ferienseite (`/settings/holidays`) eintragen (Beginn, Ende, Ferien,
   Feiertage). Der Ferienimport hilft: `/settings` → Ferien übernehmen.
2. **Die Zahl der Unterrichtswochen prüfen** — sie steht auf `/budget` und ist der Faktor
   der Jahreszusage. Ein vergessener Ferienzeitraum erzeugt zusätzliche Wochen und damit
   eine höhere Jahressumme, als beim Eintragen angezeigt wurde.
3. Wochenbeträge je Stufe prüfen und ggf. anpassen.
4. Den ersten Zuteilungslauf abwarten (montags) oder von Hand anstoßen:
   `docker compose exec backend python scripts/weekly_budget_accrual.py --dry-run`

> Der Lauf stellt Grenze und Verbrauch **nur** beim erkannten Jahreswechsel neu. Eine Nutzerin ohne
> Merkposten — etwa direkt nach der Umstellung vom Monatsmodell — behält ihren Verbrauch;
> ihn stillschweigend zu löschen wäre Datenverlust.

## Umstellung vom Monatsmodell (einmalig)

Bis 08/2026 war das Budget monatlich und wurde von LiteLLM zurückgesetzt. Bestandsnutzer
tragen dafür ein `budget_duration: 1mo`. **Solange das steht, setzt LiteLLM ihren Verbrauch
weiterhin monatlich zurück** — der Wochenlauf liefe daneben her, ohne dass etwas
fehlschlägt.

```bash
# 1. Budget-Stufen auf /budget prüfen und neu eintragen (die alte Monatsdatei wird nicht übernommen)
# 2. Zeitraum entfernen (--verbrauch-zuruecksetzen zum Schuljahresbeginn)
docker compose exec backend python scripts/migrate_budget_duration.py --dry-run
docker compose exec backend python scripts/migrate_budget_duration.py --verbrauch-zuruecksetzen
# 3. Obergrenzen aus den Wochenbeträgen neu aufbauen
docker compose exec backend python scripts/weekly_budget_accrual.py --neuaufbau
```

> **Diese Reihenfolge einhalten.** Bei LiteLLM bedeutet `max_budget = NULL` *und*
> `max_budget = 0` gleichermaßen **kein Limit** (gemessen). Die Migration lässt die
> Obergrenzen deshalb bewusst stehen; erst der Neuaufbau ersetzt sie. So gibt es zu keinem
> Zeitpunkt ein Konto ohne Limit.
>
> `--neuaufbau` ist der **einzige** Modus, der eine Obergrenze senkt. Er setzt sie auf
> „bisheriger Verbrauch + ein Wochenbetrag", sperrt also niemanden aus. Im Regellauf wird
> nie gekürzt.

> ⚠️ **Schritt 3 schreibt nur innerhalb einer Unterrichtswoche.** Fällt der Stichtag in
> die Ferien oder außerhalb des Schuljahres, das die Ferienseite als laufend führt, gibt es
> nichts zuzuteilen — der Lauf endet mit `gebucht=0` und `keine Unterrichtswoche=<n>` und
> **lässt die alten Monatsgrenzen stehen**. Das gilt auch für den wöchentlichen Cron.
>
> Das ist richtig so (in den Ferien wächst kein Budget), aber leicht zu übersehen: Der
> Lauf meldet keinen Fehler, und die Konten sehen weiter versorgt aus — mit einem
> Monatsbetrag, also je nach Stufe einem Vielfachen des vorgesehenen Wochenbetrags.
>
> Deshalb: Nach Schritt 3 den Kopf des Logs lesen. Dort steht das Schuljahr, das die
> Konfiguration führt, und der Stichtag:
>
> ```
> Schuljahr 2026/27 · Stichtag 2026-09-14 · Kurs 1.0000 · Vorsprung 3 Wochen · 7 Nutzer
> ```
>
> Passen die beiden nicht zusammen, ist zuerst das Schuljahr auf der Ferienseite an der Reihe
> ([Schuljahreswechsel](../runbooks/schuljahreswechsel.md)) — sonst findet **nie** eine
> Zuteilung statt, und der Jahreswechsel-Reset löst ebenfalls nicht aus: Er hängt daran,
> dass die Konfiguration ein neues Schuljahr führt.
>
> Die Umstellung lässt sich in den Ferien vorbereiten; die Grenzen setzt dann der erste
> Montagslauf der ersten Unterrichtswoche. `--neuaufbau` ist dafür nicht nötig — und im
> Zweifel besser nicht zu wiederholen, weil er sich am jeweils aktuellen Verbrauch neu
> verankert.

## Hochrechnung aufs Schuljahr

Über der Stufentabelle steht, wohin das Schuljahr läuft:

> Bisher verbraucht: **143,20 €** in 12 von 40 Unterrichtswochen. Bei diesem Tempo endet
> das Schuljahr bei **477,33 €** von 2.053,00 € zugeteilt (23 %).

**Der Sinn ist der Zeitpunkt.** Im Juli weiß jeder, ob die Schule unter ihrer Zusage
geblieben ist — dann ist der Rest nur noch zu verwalten. Im März lassen sich die
Wochenbeträge fürs zweite Halbjahr noch anheben, und *das* ist die sinnvolle Verwendung
nicht abgeflossener Mittel. Bei einer erwarteten Auslastung unter 60 % weist die Seite
ausdrücklich darauf hin; bei über 100 % ebenso, dann in die andere Richtung.

Der Verbrauch stammt aus der **eigenen** Datenbank (`messages.cost_usd`, Bildkosten
eingeschlossen), nicht aus dem Proxy — dort wäre er nur je Nutzer abrufbar, und
achthundert Einzelabfragen für eine Übersichtsseite verbieten sich.

> **Was die Zahl nicht kann.** Sie schreibt den bisherigen Verbrauch **linear** fort und
> kennt keine Saison: Klassenarbeitsphasen und Projekttage schlagen erst durch, wenn sie
> stattgefunden haben. In den ersten Wochen ist sie deshalb Rauschen — eine einzelne
> Projektwoche verdoppelt sie. Bis vier vergangene Wochen erreicht sind, kennzeichnet die
> Seite sie als unsicher, zeigt sie aber trotzdem: Sie zu verschweigen hieße, die
> Administration bis Weihnachten im Dunkeln zu lassen.
>
> Etwas Klügeres als eine lineare Fortschreibung wäre Scheingenauigkeit — es gibt keine
> Vorjahresdaten, an denen sich ein Saisonmuster ablesen ließe.

### Verbrauch gegen Zusage — der Verlauf *(seit 0.12)*

Unter der Hochrechnung zeigt `/budget` beide Größen Woche für Woche, aufsummiert seit
Schuljahresbeginn: **Ist** (blau, durchgezogen) ist der tatsächliche Verbrauch, **Soll**
(orange, gestrichelt) die Zusage der Schule. Eine Tabelle darunter führt dieselben Werte.

**Die Soll-Linie ist eine Treppe.** Sie wächst nur in Unterrichtswochen; in den Ferien
bleibt sie flach, so wie die Zuteilung selbst. Eine Gerade über das ganze Jahr läge in den
Ferien über der Wirklichkeit und ließe den Abstand zum Verbrauch größer erscheinen, als er
ist. ⚠️ Die Stufen erscheinen nur, wenn das Schuljahr auf der Ferienseite Ferien enthält — mit
`ferien: []` (wie in einer frischen Installation) ist die Linie gerade.

**Ist läuft auch in den Ferien.** Wer Guthaben angesammelt hat, darf es nutzen.

**Der letzte Ist-Punkt ist die Zahl „bisher verbraucht" darüber.** Beide entstehen aus
derselben Abfrage. Weichen sie je voneinander ab, ist das ein Fehler, keine Rundung.

Liegt der Verbrauch weit unter der Zusage, liegt die blaue Linie nah an der Nulllinie. Das
ist die Aussage, um die es der Hochrechnung geht: Es fließt nur ein Bruchteil ab, und die
Wochenbeträge fürs zweite Halbjahr lassen sich anheben.

### Was die Plattform selbst verbraucht — die Zeile „System" *(seit 0.12)*

Was die Plattform für sich selbst aufruft, gehört keiner Person und steht deshalb in keiner
Nachricht: die Aufgabenerkennung und der Assistenten-Vorschlag im Schüler-Chat (seit 0.57 bzw. 0.24)
und die Einbettungen für Suche, Import und Backfill. Der Betrag erscheint als eigene Zeile
**System**:

- unter dem Verlauf in `/budget`, seit Schuljahresbeginn;
- unter dem Diagramm in `/statistics/costs`, für den gewählten Zeitraum — nur **ohne**
  Team- und Modellfilter, denn diese Kosten gehören keinem Team.

Sie sind **keinem Nutzerbudget angerechnet** und stecken weder in der Hochrechnung aufs
Schuljahr noch in den Balken. Im Haushaltsjahr sind sie ein eigener Posten (seit 0.86, siehe
[Haushaltsansatz](#haushaltsansatz-seit-086)). Die beiden Klassifikatoren sind der größte Teil;
eine Suche kostet je nach Modell rund 0,0000001 bis 0,0000005 USD; was
unter der vierten Nachkommastelle liegt, steht als „< 0,0001 €" da, nie als „0,00 €".

Gezählt wird aus dem Kostenkopf jeder Proxy-Antwort, also auch, solange der eigene
Schlüssel noch fehlt ([Installation, Systemschlüssel](installation.md#systemschlüssel)).

## Haushaltsansatz *(seit 0.86)*

Was die Schule je **Haushaltsjahr** für die Plattform einplant, tragen Sie ganz oben auf
`/budget` im Block **„Haushaltsansatz"** ein. Der Block ist eingeklappt und zeigt dann nur den
Ansatz des laufenden Jahres in einer Zeile; offen steht er, solange dafür nichts eingetragen ist.
Ausgangspunkt ist ein **fester Gesamtbetrag**, verteilt auf drei Posten:

| Posten | Wofür |
|---|---|
| Schüler:innen | Wochenbeträge der Jahrgänge 5–12 |
| Lehrkräfte | Wochenbeträge der Lehrkräfte |
| System | Was die Plattform selbst verbraucht (Aufgabenerkennung und Assistenten-Vorschlag im Schüler-Chat, Einbettungen; siehe oben, Zeile „System") |

**Haushaltsjahr.** Das im Dezember zugewiesene Budget gilt für das folgende Kalenderjahr. Der
Verbrauch von Dezember bis November zählt deshalb gegen den Ansatz des *folgenden* Jahres:
Haushaltsjahr 2027 = 01.12.2026 bis 30.11.2027. Im Dezember wird das neue Jahr geplant und
das alte noch abgerechnet.

**Eintragen.** Sie geben den Gesamtbetrag, den Posten der Lehrkräfte und den Systemanteil in
Prozent des Schülerpostens ein (vorbelegt mit `system_anteil` aus den Budget-Stufen, Vorgabe
15 %). Die Schüler:innen bekommen den Rest: *Schüler:innen = (Gesamt − Lehrkräfte) ÷ (1 +
Anteil)*, der Systemposten ist die Differenz — die drei Posten gehen centgenau im Gesamtbetrag
auf. Die Wochenbeträge folgen daraus (siehe unten).

Bearbeitbar sind das laufende und das nächste Haushaltsjahr. Ältere Einträge
bleiben als Archiv stehen und lassen sich nicht mehr ändern. Jede Änderung steht im Audit-Log
(„Haushaltsansatz geändert", mit den Werten vorher und nachher).

Ist für das laufende Haushaltsjahr nichts eingetragen, zeigt `/budget` einen Hinweis.

### Wochenbeträge gegen den Ansatz

Unter dem Ansatz stehen die Wochenbeträge in zwei Blöcken, Schüler:innen und Lehrkräfte. Unter
jedem Block zeigt die Zeile **„Verfügbar laut Ansatz"**, was der Posten je Unterrichtswoche und im
Jahr hergibt, und daneben den **Rest** (grün) oder die **Überschreitung** (rot) gegenüber dem, was
die eingetragenen Beträge mit der geschätzten Nutzerzahl im Haushaltsjahr höchstens kosten.
Vorsprung und Schultopf-Reserve gehen hier nicht ab; den Höchstfall zeigt die Haushaltsjahr-Sicht.

Zwei Reiter:

- **läuft** — das laufende Haushaltsjahr. Hier ändern und speichern Sie die Wochenbeträge; sie
  gelten **sofort** (nicht erst zum Schul- oder Haushaltsjahr).
- **Planung** — das nächste Haushaltsjahr, gegen dessen Ansatz. Beträge und Nutzerzahlen lassen
  sich ausprobieren und mit **„Planung speichern"** beim Ansatz ablegen (dafür muss der Ansatz des
  nächsten Jahres eingetragen sein). Die geltenden Wochenbeträge ändert das nicht.

Wird das geplante Jahr zum laufenden (am 1. Dezember), bietet der Reiter „läuft" die geplanten
Beträge mit **„Geplante Beträge übernehmen"** an, solange sie von den geltenden abweichen. Der Knopf
füllt nur die Tabelle; wirksam werden die Beträge erst mit „Speichern" und der Bestätigung —
**automatisch angewendet wird nie etwas.**

### Haushaltsjahr-Sicht

Im Block „Haushaltsansatz" zeigt `/budget` den Verbrauch im laufenden Haushaltsjahr, je Posten und als Summe:

| Spalte | Bedeutung |
|---|---|
| Ansatz | der eingetragene Betrag |
| Verbraucht | Verbrauch seit dem 1. Dezember — der Personen aus Wochenstatistik und Nachrichten (je Woche der größere Wert), das System aus `system_spend` |
| Hochrechnung | linear auf alle Unterrichtswochen des Haushaltsjahres fortgeschrieben, rot über dem Ansatz |
| Zusage | Wochenbeträge × angemeldete Konten × Unterrichtswochen; System als `system_anteil` davon |
| Höchstfall | die Zusage plus der volle Vorsprung von `vorsprung_wochen` Wochen |

**Annahmen.** Gerechnet wird in ganzen Wochen; eine Woche zählt zu dem Haushaltsjahr, in dem ihr
Montag liegt. Die Unterrichtswochen von September bis November kennt der Kalender des laufenden
Schuljahres noch nicht; sie werden nach denselben Monaten dieses Schuljahres geschätzt. Die Zusage
rechnet mit den angemeldeten Konten, die sich im Jahr ändern. Beides nennt die Seite unter der
Tabelle. Euro-Beträge rechnet sie wie die übrige Seite mit dem aktuellen Kurs um; schwankt er,
ist das eine Näherung.

**Hinweise.** Übersteigt die Hochrechnung einen Posten, erscheint eine Warnung. Beim Systemposten
gibt es bewusst **kein Limit** — griffe eines, fielen Suche und Aufgabenerkennung aus, und die
Aufgabenerkennung schickte jeden Zug an das teurere Zielmodell. Übersteigt nur der **Höchstfall**
den Ansatz, ist das ein Hinweis: Er tritt ein, wenn viele den Vorsprung stehen lassen und am Ende
des Haushaltsjahres verbrauchen. Ob die Schule das einplant, entscheidet sie beim Eintragen.

**Systemkosten nach Zweck.** Unter der Tabelle stehen die Systemkosten des Haushaltsjahres je
Zweck (Aufgabenerkennung, Assistenten-Vorschlag, Einbettungen …). Daraus ergibt sich nach einem
Jahr der gemessene Anteil, der die Vorgabe von 15 % ersetzen kann.

### Haushaltsbremse

Die Bremse pausiert **Nachschläge** aus dem Schultopf, wenn der Ansatz nur noch für die
zugesagten Wochenbeträge reicht. Die Wochenbeträge selbst laufen immer weiter — gebremst wird nur
die nicht garantierte Schicht. Sie gilt **je Topf**:

| Topf | Posten | gegen |
|---|---|---|
| Schüler:innen | Schülerposten **plus** Systemposten | Verbrauch der Schüler:innen + Systemverbrauch + ausstehende Wochenbeträge × (1 + `system_anteil`) |
| Lehrkräfte | Lehrkräfteposten | Verbrauch der Lehrkräfte + ausstehende Wochenbeträge |

*Ausstehend* sind die Wochenbeträge der angemeldeten Konten für die restlichen Unterrichtswochen
bis Ende November. Ein Nachschlag ist pausiert, sobald der Spielraum (Posten − Verbrauch −
ausstehend) kleiner ist als der Nachschlag selbst. Wer dann den Knopf erwartet, liest im Profil:
„Nachschläge sind pausiert". Ist kein Ansatz eingetragen, bremst nichts.

`/budget` zeigt im Block „Haushaltsansatz" je Topf den Spielraum oder, rot, den Fehlbetrag. Die
Lage wird für Nachschläge zehn Minuten zwischengespeichert; `/budget` rechnet immer frisch.

**Nicht eingerechnet** ist Guthaben, das schon zugeteilt, aber noch nicht verbraucht ist
(Vorsprung, offene Nachschläge) — dafür müsste die Plattform jedes Konto am Proxy abfragen. Diese
Lücke zeigt der Höchstfall der Haushaltsjahr-Sicht; genau rechnet sie der Wächter (unten).

### Wächter

Der Montagslauf (`weekly_budget_accrual`) liest ohnehin für jede Person Grenze und Verbrauch am
Proxy. Daraus prüft er zum Schluss je Topf:

    Verbrauch + offene Guthaben + künftige Wochenbeträge + Schultopf  ≤  Posten

- *Verbrauch* im Haushaltsjahr, bei den Schüler:innen mit Systemverbrauch;
- *offene Guthaben*: Grenze − Verbrauch aller Konten — zugeteilt, noch nicht verbraucht;
- *künftige Wochenbeträge*: wie bei der Bremse, Schüler:innen mit Systemzuschlag;
- *Schultopf*: was für Nachschläge bereitliegt;
- *Posten*: Schüler:innen = Schülerposten + Systemposten, Lehrkräfte = Lehrkräfteposten.

Ist die Ungleichung verletzt (mehr als einen Cent), hat die Schule mehr zugesagt, als der Ansatz
hergibt — etwa durch Zuschläge von Hand, eine zu große Reserve, höhere Wochenbeträge oder mehr
Konten. Der Wächter **ändert nichts**, er meldet:

- im Block „Haushaltsansatz" auf `/budget` (Abschnitt „Wächter", je Topf mit allen Summanden);
- als Problem unter **Betrieb → System-Status**;
- per Mail an `OPS_NOTIFY_TO`, sofort aus dem Montagslauf und danach täglich, je höchstens
  einmal in 24 Stunden.

Abhilfe: Ansatz anheben, Wochenbeträge oder Reserve senken (Korrektur im Schultopf) — oder
bewusst hinnehmen; die Meldung kommt dann jeden Tag, bis der nächste Montagslauf eingehalten
meldet. Ohne Ansatz prüft der Wächter nicht. Der Stand liegt in
`data/cron_status/_budget_invariante.json`; ein Probelauf (`--dry-run`) schreibt ihn nicht, ein
Lauf für eine einzelne Person (`--pseudonym`) prüft nicht.

## Schultopf und Nachschlag *(seit 0.81)*

**Wozu.** Wer mehr als `vorsprung_wochen` Wochenbeträge im Voraus hätte, bekommt den Rest
nicht — er **verfällt**. Bis 0.80 war er einfach weg. Jetzt fließt er in einen **Schultopf**,
und wer in einer dichten Woche fast leer ist, holt sich daraus einen **Nachschlag**.

**Zwei Töpfe**, `schueler` und `lehrkraefte` (Admins zählen zu den Lehrkräften). Ein Topf hilft
nur der eigenen Gruppe; Lehrkräfte können Schüler:innen nichts wegnehmen und umgekehrt.

**Was hineinfließt:**

| Art | Woher |
|---|---|
| `verfall` | der Montagslauf, je Topf und Woche summiert |
| `reserve` | von der Verwaltung gebucht, auf `/budget` (seit 0.86) oder mit `scripts/budget_topf.py reserve` |
| `korrektur` | von der Verwaltung, ebenso (auch negativ) |
| `nachschlag` | **heraus** — je geholtem Nachschlag ein Wochenbetrag |

Der Stand ist die Summe aller Buchungen des Schuljahres (Tabelle `budget_topf`, ohne
Pseudonym). ⚠️ **Mit dem neuen Schuljahr beginnt jeder Topf bei 0** — die Reserve ist
jedes Schuljahr neu zu buchen.

**Reserve buchen.** Auf `/budget` im Abschnitt **„Schultopf"** (seit 0.86): Die Tabelle zeigt
je Topf den Stand und die Summen je Art im Schuljahr. Darunter wählen Sie Reserve oder Korrektur,
den Topf, den Betrag in Euro und einen Grund; nach einer Rückfrage wird gebucht. Für die Reserve
schlägt die Seite *`reserve_wochen` × mittlerer Wochenbetrag des Topfs × Personen* vor (Vorgabe
3 Wochenbeträge aus den Budget-Stufen); die Personenzahl ist mit den angemeldeten Konten vorbelegt
und lässt sich überschreiben. Jede Buchung steht im Audit-Log („Schultopf gebucht", ohne den
Grund — der steht bei der Buchung selbst). Eine Buchung lässt sich nicht löschen, nur mit einer
Korrektur ausgleichen.

Ohne Oberfläche geht es weiter über die Kommandozeile, Beträge in Euro — dann **ohne** Eintrag
im Audit-Log:

```bash
docker compose exec backend python scripts/budget_topf.py stand
docker compose exec backend python scripts/budget_topf.py reserve --topf schueler --betrag-eur 120 --grund "Haushalt 2027"
docker compose exec backend python scripts/budget_topf.py korrektur --topf lehrkraefte --betrag-eur -5 --grund "Fehlbuchung"
```

**Regeln für den Nachschlag:**

- Betrag: ein Wochenbetrag der eigenen Stufe.
- Erst, wenn das Guthaben unter `schwelle_anteil` (Vorgabe 15 %) des eigenen Wochenbetrags liegt.
- Höchstens einer je Kalenderwoche, höchstens `kontingent_je_halbjahr` (Vorgabe 5) je Halbjahr;
  das Halbjahr beginnt am `halbjahreswechsel` aus dem Schuljahr auf der Ferienseite.
- Nur, solange der eigene Topf ihn deckt. Konten ohne Budgetgrenze bekommen keinen.
- Ein Nachschlag hebt wie ein Zuschlag die Grenze an, bis zu der sich Guthaben ansammelt —
  sonst hielte er die nächsten Aufstockungen an.

Nutzer:innen sehen den Topf nur als **gut gefüllt**, **knapp** (weniger als zehn Nachschläge
der durchschnittlichen Stufe des Topfs) oder **leer** (deckt den eigenen Nachschlag nicht
mehr), nie einen Betrag.

**Nachvollziehen.** Jeder Nachschlag ist eine Zeile in `budget_grants` mit `art =
'nachschlag'` und eine negative Buchung im Topf. Die Wochenstatistik zählt ihn je Stufe mit.

**Gleichzeitigkeit.** Montagslauf, Zuschlag und Nachschlag sperren je Person (PostgreSQL
Advisory Lock), der Nachschlag zusätzlich den Topf. Ein Doppelklick bucht nicht zweimal,
und ein Nachschlag während des Montagslaufs überschreibt keine Aufstockung.

## Wochenstatistik *(seit 0.81)*

Chats verschwinden 93 Tage nach der letzten Nachricht, Konten 90 Tage nach dem letzten Login.
Hochrechnung und Verlauf auf `/budget` lasen bis 0.80 nur die Nachrichten — die ersten
Schulwochen wären so nach und nach aus der Rechnung gefallen.

Der Montagslauf schreibt deshalb je Woche und Stufe den Verbrauch, die Zahl der Nachrichten,
den Verfall und die Nachschläge in die Tabelle `budget_wochen` — ohne Pseudonym. Er schließt
jedes Mal die letzten vier Wochen (erneut) ab, damit nachgetragene Kosten hineinkommen; ein
Wert wird dabei nie kleiner. `/budget` nimmt je Woche den größeren Wert aus Nachrichten und
Statistik.

**Einmalig nach dem Update auf 0.81** die Wochen seit Schuljahresbeginn festschreiben,
**bevor** die ersten Chats des Schuljahres gelöscht werden (Mitte Dezember):

```bash
docker compose exec backend python scripts/budget_wochenstatistik.py --dry-run
docker compose exec backend python scripts/budget_wochenstatistik.py
```

Die Systemkosten (Zeile „System“) werden seit 0.81 zusätzlich je **Zweck** gezählt
(`einbettung`, `vorschlag`, `aufgabe`, `messung`; seit 0.82 auch `hilfesuche` — die Suche nach Sinn in
der Hilfe, eine Einbettung je Suche, Bruchteile eines Cents am Tag).

## Persönliche Statistik im Profil *(seit 0.81)*

Jede Person sieht im Profil unter „Mein Verbrauch“ ihren eigenen Verbrauch je Woche (bis
13 Wochen) und je Modell und Assistent im Schuljahr. Grundlage sind nur ihre eigenen Chats;
die Summe des Schuljahres kommt vom Proxy, die Differenz erscheint als „in Chats, die nicht
mehr da sind“. Es gibt keine Vergleiche mit anderen und keine neue Zählung je Person.

## Admin-Übersicht (`/budget`)

Im Admin-Bereich zeigt `/budget` eine aggregierte Übersicht der Ausgaben —
aufgeschlüsselt nach Nutzergruppen und Jahrgängen. Die Anzeige ist
pseudonymisiert: es sind keine Klarnamen sichtbar.

Eine Funktion, ein Pseudonym einer Person zuzuordnen, hat die Plattform nicht. Was in
begründeten Einzelfällen möglich ist, steht in
[Datenschutz & Betrieb](datenschutz-betrieb.md#ein-pseudonym-einer-person-zuordnen).

## Zuschläge von Hand

Seit 0.12 lässt sich auf `/budget` unter **„Zuschlag aufbuchen"** zusätzliches Budget
vergeben — für eine Projektwoche, eine Facharbeit, eine Fortbildung. Das dürfen alle mit
der Rolle `budget` oder `admin`.

**Wem.** Einer **Gruppe** (Klasse, Unterrichtsgruppe, AG, Fachschaft) oder einer
**einzelnen Lehrkraft**. Schüler:innen bekommen Zuschläge über ihre Gruppe; einzeln
aufbuchen lässt sich nur, wer eine Kennung nennen kann, und die zeigt das Profil vorerst
nur Lehrkräften.

**Der Betrag gilt je Person.** „Die 7b bekommt 0,50 €" heißt: jedes Mitglied bekommt
0,50 €. Budgets hängen an der einzelnen Person; ein Zuschlag kommt nicht aus dem Schultopf.

**Erst prüfen, dann buchen.** „Prüfen" nennt Anzahl und Summe, getrennt nach Schüler:innen
und Lehrkräften, bevor irgendetwas gebucht ist — etwa „28 Schüler:innen, 1 Lehrkraft:
29 × 0,50 € = 14,50 €". „Jetzt aufbuchen" ist erst danach frei, und nur, solange die
Eingaben noch genau die geprüften sind. Eine feste Obergrenze gibt es bewusst nicht; die
Vorschau ist der Schutz gegen einen Tippfehler.

⚠️ **Eine Unterrichtsgruppe enthält auch ihre Lehrkraft.** Deshalb gibt es die Wahl „nur
Schüler:innen / nur Lehrkräfte / alle". Bei Klassen und Unterrichtsgruppen steht sie auf
Schüler:innen, bei Fachschaften auf Lehrkräften.

**Einzelne Lehrkraft — über die Kennung.** Die Plattform kennt keine Namen. Die Lehrkraft
liest ihre Kennung im Profil ab (zwölf Zeichen, etwa `a3f9 c2b8 1e04`) und nennt sie; Sie
geben sie ein. Leerzeichen und Großschreibung spielen keine Rolle.

**Was ein Zuschlag bewirkt.** Er wird sofort gutgeschrieben und läuft bis zum Ende des
Schuljahres. Die wöchentliche Aufstockung läuft danach **normal weiter** — das ist der
Unterschied zu einem bloß am Proxy erhöhten Limit: Ein solches läge über der Grenze, bis zu
der sich Guthaben ansammeln darf, und hielte die Aufstockung an, bis der Verbrauch
aufgeholt hat. Gemessen waren das sieben Wochen ohne Zuwachs.

**Das Protokoll.** Jeder Zuschlag ist eine Zeile in `budget_grants`, mit Grund, Datum
und dem Pseudonym der vergebenden Person. Geändert oder gelöscht wird nichts, außer mit
dem Konto der begünstigten Person (siehe [Datenschutz & Betrieb](datenschutz-betrieb.md)).

**Wenn etwas nicht klappt.** Ist der LiteLLM-Proxy für einzelne Konten nicht erreichbar,
wird dort **nichts** gebucht, und die Meldung nennt die Zahl. Ein zweiter Versuch ist
gefahrlos, es wird nicht doppelt gebucht. Konten ohne Budgetgrenze werden nicht
angefasst, ihnen einen Betrag zu setzen hieße, sie zu begrenzen.
