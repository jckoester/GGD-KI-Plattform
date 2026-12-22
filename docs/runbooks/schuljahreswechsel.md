# Runbook: Schuljahreswechsel

**Wann:** in drei Abschnitten — vor dem Stichtag (Juni/Juli), zum ersten Schultag, in den ersten
Wochen danach.
**Dauer:** zusammen etwa eine Stunde, davon das meiste Prüfen.
**Risiko:** gering — aber ein Fehler hier trägt **das ganze Schuljahr** durch, weil die
Zahl der Unterrichtswochen die Jahreszusage bestimmt.

**Die Checkliste auf der Status-Seite.** Von Juni bis Ende Oktober steht auf
`/operations/status` der Abschnitt „Schuljahreswechsel“. Er prüft die Punkte dieses Runbooks für
das Schuljahr, das im laufenden Kalenderjahr beginnt, und nennt bei jeder Zeile den Schritt hier:

| Zeile | Schritt |
|---|---|
| Kalender | 1. Kommendes Schuljahr eintragen |
| Unterrichtswochen | 2. Die Zahl der Unterrichtswochen prüfen |
| Alte Jahresdateien | 6. Alte Jahresdateien entfernen |
| Wechsel im Montagslauf | 9. Ersten Zuteilungslauf prüfen |
| Gruppen mit Muster und Terminen | 10. Gruppen, Muster und Termine |

Die Zeilen selbst zählen nicht als Problem. Was zählen muss, steht das ganze Jahr als Befund
darüber: Das laufende Schuljahr fehlt; das kommende fehlt (ab 1. Juni); der Montagslauf hat den
Wechsel nicht vollzogen (ab der ersten Unterrichtswoche).

---

## Was von allein passiert

- **Am Stichtag** (Vorgabe 1. August, auf der Ferienseite einstellbar) wird das neue Schuljahr
  das laufende. Planer, Budget und Chat rechnen ab dann mit seinem Kalender.
- **Budget.** Bis zur ersten Unterrichtswoche teilt der Montagslauf nichts zu und setzt nichts
  zurück. Was vom alten Jahr übrig ist, bleibt in den Sommerferien nutzbar. Der erste Lauf in
  einer Unterrichtswoche setzt Obergrenze **und** Verbrauch neu (Schritt 9). Reste wandern
  **nicht** mit ins neue Jahr.
- **Planung des alten Jahres.** Unterrichtsstunden und -einheiten tragen als Ablaufdatum das Ende
  ihres Schuljahrs. In der Nacht nach dem letzten Schultag legt der nächtliche Lauf
  (`node_lifecycle.py`) sie ins Archiv. Dort bleiben sie lesbar, exportierbar und kopierbar, aber
  nicht änderbar. Die Lehrkräfte finden sie unter **Planung → Archiv**.
- **Gruppen.** Ob eine Unterrichtsgruppe noch zum laufenden Jahr gehört, ergibt sich aus ihrer
  Herkunft (Schritt 10). Frühere Gruppen wandern mit ihrer Planung ins Archiv der Planung.
- **Jahresverlaufspläne** der Fachschaften (seit 0.59) des alten Jahres sind nur noch lesbar. Die
  Fachschaften übernehmen sie bei Bedarf als Entwurf ins neue Jahr („Als Entwurf übernehmen“).
  Ihre Daten behalten sie, weil die vergangenen Schuljahre in der Datenbank bleiben.
- **Abgänger** werden nach 90 Tagen ohne Login gelöscht (spätestens in den Herbstferien).
- **Neue Schüler:innen** bekommen beim ersten Login ein Konto und den Wochenbetrag ihres
  Jahrgangs.
- **Jahrgangswechsel** greift beim nächsten Zuteilungslauf, sobald das SSO-System die
  Person in die neue Gruppe verschoben hat.

---

## Vor dem Stichtag

### 1. Kommendes Schuljahr eintragen

Beginn, Ende, Halbjahreswechsel, Ferien, Feiertage, bewegliche Ferientage — auf
`/settings/holidays` im Abschnitt „Schuljahre“, am einfachsten über „Kommendes Schuljahr anlegen“.
Das laufende und das kommende Schuljahr sind Pflicht. Fehlt eines, zeigt die Status-Seite den
Befund „fehlt“; für das kommende Jahr zählt er ab 1. Juni als Problem.

Ohne das kommende Jahr fehlt den Fachschaften der Kalender, wenn sie das nächste Jahr planen, und
die Vernetzung der Fächer (seit 0.66) zeigt den Weg einer Klasse ohne Kalenderwochen. Die
Lehrkräfte sehen ab Juni über dem Planer den Hinweis, dass der Kalender noch fehlt.

> **Vergangene Schuljahre bleiben erhalten.** Die Schuljahre liegen in der Datenbank; ein neues
> Schuljahr ändert keines der alten. Die Jahresverlaufspläne vergangener Schuljahre lesen ihren
> Kalender von dort.

Der Ferienimport nimmt Arbeit ab (`/settings` → Ferien übernehmen). Er **ergänzt und
ersetzt nicht**: Von der Schule selbst gelegte Tage (Reisewoche, letzter Schultag) stehen
in keinem Ferienkalender und würden sonst verschwinden.

> ⚠️ **Der Ferienimport funktioniert erst, wenn das neue Schuljahr in der
> Stundenplanquelle steht — und zwar veröffentlicht.** Solange dort nur der alte Plan
> liegt, hat der Import nichts zu holen. Das ist der häufigste Grund, warum er im Juli
> „nicht geht": Nicht die Plattform ist das Problem, sondern der Zeitpunkt.
>
> Zwei Stufen, an der Meldung unterscheidbar:
>
> | Was die Seite sagt | Bedeutung |
> |---|---|
> | `Die Quelle kennt kein Schuljahr '2027/28'. Bekannt: 2026/27, …` | Das neue Jahr ist dort noch **nicht angelegt**. Warten, bis die Stundenplanung es veröffentlicht. |
> | Das Jahr erscheint, aber es kommen **keine oder zu wenige** Ferienabschnitte | Das Jahr ist angelegt, die Ferien sind dort noch **nicht gepflegt**. Später erneut abrufen. |
>
> **Warten ist nicht nötig, um weiterzukommen:** Beginn, Ende und Halbjahreswechsel lassen
> sich auf der Ferienseite von Hand eintragen, die Ferien später ergänzen — der Import ergänzt
> ja, statt zu ersetzen. **Wichtig ist nur, dass die Ferien stehen, bevor der erste
> Zuteilungslauf greift**: Ein fehlender Ferienzeitraum erzeugt zusätzliche Unterrichtswochen
> und damit ein zu großes Jahresbudget (Schritt 2).
>
> Ferienimport und Speichern auf der Ferienseite wirken sofort; ein Neustart ist nicht nötig
> ([Wann Änderungen wirken](../admin/konfiguration.md#wann-änderungen-wirken)).

### 2. ⚠️ Die Zahl der Unterrichtswochen prüfen

**Der wichtigste Schritt.** Die Checkliste nennt die Zahl für das neue Jahr; auf `/budget` steht
sie für das laufende unter der Stufentabelle:

> Dieses Schuljahr hat **40 Unterrichtswochen** (aus den Schuljahren auf der Ferienseite).

Plausibilität: Ein volles Schuljahr hat grob 37–41 Unterrichtswochen. Kommt eine deutlich
größere Zahl heraus, fehlt ein Ferienzeitraum — und dann liegt die Jahressumme über dem,
was die Schule zugesagt hat.

Warum gerade hier: Die Zuteilung ist `Wochenbetrag × Unterrichtswochen`. Ein vergessener
Ferienzeitraum erzeugt zusätzliche Wochen; jede davon kostet einen vollen Wochenbetrag für
**alle** Nutzer:innen. Ein vergessener einzelner Feiertag ist dagegen folgenlos, solange
die Woche noch Unterricht hat.

### 3. Wochenbeträge prüfen

Auf `/budget`. Die Spalte **„Max-Kosten je Schuljahr"** ist die Zusage — sie muss zu dem
passen, was der Haushalt hergibt.

Grundlage für die Entscheidung ist die **Hochrechnung des laufenden Jahres**: Läuft die
Auslastung auf 30 % zu, waren die Beträge zu niedrig angesetzt oder der Nutzerkreis zu klein.
Beides lässt sich jetzt korrigieren, im laufenden Jahr nur mühsam.

### 4. Ablaufdaten der Planung nachziehen (einmalig)

Unterrichtsstunden und -einheiten bekommen ihr Ablaufdatum beim Anlegen erst seit 04.09.2026.
Ältere haben keines, werden nie archiviert und blieben nach dem Wechsel in Planung, Chat und
Suche aktiv. Das Skript setzt ihnen das Ende ihres Schuljahrs:

```bash
docker compose exec backend python scripts/ablauf_nachziehen.py --dry-run
docker compose exec backend python scripts/ablauf_nachziehen.py
```

Der Bericht zählt je Art und Schuljahr. Gesondert stehen Bausteine, deren Ende schon vorbei
ist — die archiviert der nächste nächtliche Lauf —, und Bausteine, deren Schuljahr keinen
Kalender hat; die bleiben ohne Datum. Ein zweiter Lauf findet nichts mehr. Das Audit-Log
verzeichnet den Lauf als `ablauf_nachgezogen`.

Einmal vor dem ersten Wechsel genügt; danach setzt das Anlegen das Datum selbst.

### 5. Neue Fächer

Kommt zum neuen Jahr ein Fach dazu, muss es vor dem ersten Schultag stehen. **2027/28:** NiT ab
Klasse 8.

1. In `config/subjects.yaml` den vorbereiteten Eintrag `nit` einkommentieren, dann
   `docker compose exec backend python scripts/seed_subjects.py`
   ([Fächer ändern](../admin/updates-und-wartung.md#fächer-ändern-subjectsyaml)).
2. Den Bildungsplan des Fachs scrapen und importieren
   ([Bildungsplan-Import](../admin/bildungsplan-import.md)).
3. Im Assistenten-Editor bei **Versuchsplanung und -auswertung** unter „Operatoren aus diesen
   Fächern“ NiT ergänzen. Der Seed hat das Fach dort übergangen, solange es fehlte, und trägt es
   bei einem bestehenden Assistenten nicht nach.

### 6. Alte Jahresdateien entfernen

Jahresdateien in `config/` (`school_year.yaml`, `school_year_JJJJ-JJ.yaml`), deren Schuljahr schon
in der Datenbank steht, liest die Plattform nicht mehr. Die Checkliste zählt sie; sie lassen sich
löschen. Geändert wird ein Schuljahr nur noch auf der Ferienseite.

---

## Zum ersten Schultag

Diese Schritte liegen zwischen Stichtag und erstem Montag mit Unterricht.

### 7. Nutzerkreis und Jahrgänge

- Im SSO-System: Sind alle in ihre neuen Jahrgangsgruppen verschoben? Abgänger entfernt?
- `PUBLIC_STUDENT_GRADES` in der `.env`: noch vollständig? (Relevant, wenn ein neuer
  Jahrgang 5 dazukommt oder die 12 ausläuft.)
- Ist der Zugang zur Plattform noch für den richtigen Personenkreis freigegeben? Das
  entscheidet der Auth-Provider, nicht die Plattform.

### 8. Bildungsplan-Fassungen umstellen

Wechselt ein Fach mit dem neuen Jahr für weitere Klassenstufen auf eine neue Fassung, liegt diese
bis dahin als „künftig“ bereit. Aktiv wird sie erst mit dem nächsten Import nach dem Stichtag,
gleich welches Fachs. Einen Probelauf und dann den Import ausführen
([Bildungsplan-Import, Schritt 2–3](../admin/bildungsplan-import.md#schritt-2-dry-run-import-gegen-die-produktions-db));
die Zeilen `archive_superseded: …` zeigen, welche Fassungen aktiv werden und welche keine
Klassenstufe mehr braucht ([Mehrere Fassungen gleichzeitig](../admin/bildungsplan-import.md#mehrere-fassungen-gleichzeitig--der-normalfall)).

### 9. Ersten Zuteilungslauf prüfen

Nicht auf den Montag warten, sondern trocken vorab:

```bash
docker compose exec backend python scripts/weekly_budget_accrual.py --dry-run
```

In den Sommerferien steht dort „Sommerferien (Schuljahr …)“, im Log ein Hinweis: Vor dem ersten
Schultag wird nichts zugeteilt, und das ist richtig so. Nach dem Stichtag muss dort das neue
Schuljahr stehen. Den ersten Montag mit Unterricht spielt `--stichtag 2027-09-13` (zusammen mit
`--dry-run`) schon in den Ferien durch; der Lauf rechnet dann mit dem Schuljahr dieses Tages. Ab
der ersten Unterrichtswoche erwartet: für jedes Konto eine Zeile mit
`⟲ Schuljahreswechsel, Verbrauch alt → neu` und der neuen Grenze.

**Ein später erster Lauf zählt wie ein pünktlicher.** Fällt der Montagslauf aus oder kommt er
erst Wochen nach Schulbeginn, steht der Verbrauch danach auf dem Verbrauch seit Schulbeginn, und
die versäumten Unterrichtswochen sind nachgebucht, gedeckelt wie jede Woche
([Budget → Schuljahreswechsel](../admin/budget.md#schuljahreswechsel)).

Ob der Wechsel vollzogen ist, zeigt die Checkliste („Wechsel im Montagslauf“ mit der Zahl der
Konten). Stehen nach dem ersten Montag mit Unterricht noch Konten auf dem alten Jahr, meldet die
Status-Seite den Befund „Wechsel ausstehend“.

---

## In den ersten Wochen

### 10. Gruppen, Muster und Termine

Unterrichtsgruppen entstehen aus dem Schulkonto, aus dem Stundenplan oder von Hand. Ob eine
Gruppe zum neuen Jahr gehört, entscheidet dreierlei:

| Gruppe | Gehört zum neuen Jahr, solange … |
|---|---|
| **aus dem Schulkonto** (SSO-Gruppe) | sie im Schulkonto noch besteht; die Anmeldung gleicht ab |
| **ohne Klasse** — meist ein Kursstufenkurs aus dem Stundenplan | immer, bis die Lehrkraft sie beendet |
| **mit Klasse**, aus dem Stundenplan, von Hand angelegt oder übernommen | sie im neuen Jahr Stunden oder Planung hat oder in ihm angelegt wurde |

Eine Gruppe, die die Lehrkraft beendet hat, ist ab dem Tag danach früher. Frühere Gruppen
erscheinen unter **Planung → Archiv**.

Wochenmuster und Termine richten die **Lehrkräfte** selbst ein, im Planer der Gruppe (aus dem
eigenen Stundenplan oder von Hand). Einen Sammelweg für den Admin gibt es nicht. Die Checkliste
zählt die aktuellen Unterrichtsgruppen mit Lehrkraft, die noch kein Wochenmuster oder keine
Termine im neuen Jahr haben — nur Zahlen, ohne Namen. Steigen die Zahlen nach den ersten Wochen
nicht, lohnt ein Hinweis an das Kollegium.

Muster gelten als Vorlage für das laufende Jahr: Wer sie im zweiten Jahr einer Gruppe neu setzt,
überschreibt die des ersten. Die Termine des ersten Jahres bleiben.

### 11. Kursstufe

Kursstufenkurse laufen über zwei Schuljahre und bleiben im zweiten Jahr aktuell (Schritt 10).

- Der Planer zeigt immer das laufende Jahr. Hat die Gruppe Termine aus einem früheren Jahr, führt
  ein Link **Schuljahr … ansehen** zu dessen Planung: lesend, mit Kopieren.
- „Neu aufbauen“ im zweiten Jahr lässt die Termine des ersten Jahres unberührt.
- Den Jahrgang leitet die Plattform aus einem Abiturjahrgang im Gruppennamen ab. So zieht ein Kurs
  im zweiten Jahr nicht den Verlaufsplan der Klasse 11.

Die Stunden und Einheiten des ersten Jahres laufen mit dessen Ende ab und liegen danach im Archiv.

---

## Prüfen, dass es gewirkt hat

Nach dem ersten Lauf im neuen Schuljahr:

```bash
docker compose exec backend python scripts/weekly_budget_accrual.py --dry-run
```

Erwartet: `diese Woche bereits gebucht` für alle. Ein zweiter Lauf darf nichts tun — das
ist die Idempotenz, auf der der ganze wöchentliche Betrieb beruht.

Auf `/budget` sollte die Hochrechnung neu beginnen und als **unsicher** gekennzeichnet sein
(unter vier vergangenen Wochen). Die Checkliste zeigt bei „Wechsel im Montagslauf“ *erledigt*.

## Wenn etwas schiefging

| Beobachtung | Ursache | Abhilfe |
|---|---|---|
| Zu viele Unterrichtswochen | Ferienzeitraum fehlt im Schuljahr auf der Ferienseite | Ergänzen; die Zahl auf `/budget` prüfen. Bereits gebuchte Wochen bleiben — die Grenze wird nie gekürzt |
| Nutzer:innen ohne Budget | Die alte Monatsdatei `budget_tiers.yaml` wurde nicht übernommen (`max_budget_eur`) | Stufen auf `/budget` neu eintragen; der Befund steht auf der Status-Seite |
| Befund „Wechsel ausstehend“ | Der Montagslauf lief nicht oder scheiterte | Unter „Automatische Läufe“ nachsehen und den Lauf von Hand starten; er holt Verbrauch und versäumte Wochen nach (Schritt 9) |
| Verbrauch nicht zurückgesetzt | Erster Lauf lief noch mit dem alten Schuljahr | Schuljahr auf der Ferienseite korrigieren; der nächste Lauf erkennt den Wechsel dann |
| „Sommerferien" oder „keine Unterrichtswoche" bei allen | Sommer zwischen zwei Schuljahren oder Ferien im Schuljahr | Kein Fehler. Nach dem Stichtag muss die Meldung das neue Schuljahr nennen |
| „Stichtag außerhalb des Schuljahres" mit Warnung im Log, `check_production.py` meldet einen Fehler | Der Stichtag ist vorbei, das neue Schuljahr fehlt auf der Ferienseite; der Lauf findet *nie* eine Unterrichtswoche | Schuljahr eintragen (Schritt 1); die Status-Seite zeigt den Befund „fehlt“ |
| Ferienimport: „Die Quelle kennt kein Schuljahr …" | Das neue Jahr ist in der Stundenplanquelle noch nicht veröffentlicht | Warten oder Grenzen von Hand eintragen, Ferien später ergänzen (Schritt 1) |
| Stunden des alten Jahres noch in Planung und Chat | Bausteine ohne Ablaufdatum aus der Zeit vor 04.09.2026 | `ablauf_nachziehen.py` (Schritt 4); der nächste nächtliche Lauf archiviert sie |
| Neue Fassung eines Fachs fehlt in Suche und Chat | Seit dem Stichtag lief kein Bildungsplan-Import | Import ausführen (Schritt 8) |
| Von Hand geänderte Datei in `config/` wirkt nicht | Budget und Schuljahr liegen in der Datenbank; die Datei wird nur einmal übernommen | Auf der Oberfläche ändern (`/budget`, `/settings/holidays`) |

## Weiter

- [Budget-System](../admin/budget.md) — Modell, Hochrechnung, Wechsel
- [Updates & Wartung](../admin/updates-und-wartung.md) — Abgänger, SSO-Gruppen, Status-Seite
- [Stundenplan-Integration](../admin/stundenplan-integration.md) — Ferienimport
- [Bildungsplan-Import](../admin/bildungsplan-import.md) — Fassungen und Editionswechsel
