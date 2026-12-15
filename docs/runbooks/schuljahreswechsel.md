# Runbook: Schuljahreswechsel

**Wann:** in den Sommerferien, vor dem ersten Unterrichtstag.
**Dauer:** etwa 30 Minuten, davon das meiste Prüfen.
**Risiko:** gering — aber ein Fehler hier trägt **das ganze Schuljahr** durch, weil die
Zahl der Unterrichtswochen die Jahreszusage bestimmt.

---

## Was von allein passiert

- **Budget-Rücksetzung.** Sobald das neue Schuljahr laufend ist (Stichtag auf der Ferienseite), setzt der erste
  Zuteilungslauf Obergrenze **und** Verbrauch zurück. Kein eigener Lauf nötig, kein
  Datenbankeingriff. Reste des Vorjahres wandern **nicht** mit.
- **Abgänger** werden nach 90 Tagen ohne Login gelöscht (spätestens in den Herbstferien).
- **Neue Schüler:innen** bekommen beim ersten Login ein Konto und den Wochenbetrag ihres
  Jahrgangs.
- **Jahrgangswechsel** greift beim nächsten Zuteilungslauf, sobald das SSO-System die
  Person in die neue Gruppe verschoben hat.
- **Jahresverlaufspläne** (seit 0.59) des alten Schuljahrs wandern ins Archiv und sind nur noch
  lesbar. Die Fachschaften übernehmen sie bei Bedarf als Entwurf ins neue Jahr („Als Entwurf
  übernehmen“). Ihre Daten behalten sie nur, wenn der alte Kalender als Jahresdatei liegen
  bleibt (Schritt 1).

## Was zu tun ist

### 1. Schuljahr auf der Ferienseite eintragen

Beginn, Ende, Halbjahreswechsel, Ferien, Feiertage, bewegliche Ferientage — auf
`/settings/holidays` im Abschnitt „Schuljahre“. Das laufende und das kommende Schuljahr sind Pflicht;
ein fehlendes Jahr zeigt die Status-Seite als Befund „fehlt“ und bietet „von Hand anlegen“ an.

> **Vergangene Schuljahre bleiben erhalten (seit Stufe B).** Die Schuljahre liegen in der
> Datenbank; ein neues Schuljahr ändert keines der alten. Die Jahresverlaufspläne vergangener
> Schuljahre lesen ihren Kalender von dort — mit Daten statt Wochennummern. Ebenso gilt: Das
> kommende Schuljahr mit Ferien und Kalenderwochen ist Voraussetzung dafür, dass die Fachschaften
> ihre Pläne für das nächste Jahr mit echten Daten schreiben und die Vernetzung der Fächer (seit 0.66)
> den Weg einer Klasse mit Kalenderwochen zeigt. Dafür „Kommendes Schuljahr anlegen“ nutzen oder
> das Jahr von Hand anlegen.

Der Ferienimport nimmt Arbeit ab (`/settings` → Ferien übernehmen). Er **ergänzt und
ersetzt nicht**: Von der Schule selbst gelegte Tage (Reisewoche, letzter Schultag) stehen
in keinem Ferienkalender und würden sonst verschwinden.

> ⚠️ **Der Ferienimport funktioniert erst, wenn das neue Schuljahr in der
> Stundenplanquelle steht — und zwar veröffentlicht.** Solange dort nur der alte Plan
> liegt, hat der Import nichts zu holen. Das ist der häufigste Grund, warum er im August
> „nicht geht": Nicht die Plattform ist das Problem, sondern der Zeitpunkt.
>
> Zwei Stufen, an der Meldung unterscheidbar:
>
> | Was die Seite sagt | Bedeutung |
> |---|---|
> | `Die Quelle kennt kein Schuljahr '2026/27'. Bekannt: 2025/26, …` | Das neue Jahr ist dort noch **nicht angelegt**. Warten, bis die Stundenplanung es veröffentlicht. |
> | Das Jahr erscheint, aber es kommen **keine oder zu wenige** Ferienabschnitte | Das Jahr ist angelegt, die Ferien sind dort noch **nicht gepflegt**. Später erneut abrufen. |
>
> Die Liste der bekannten Schuljahre steht in der Fehlermeldung — daran sieht man sofort,
> ob es am Zeitpunkt liegt. Ein Blick in WebUntis genügt sonst auch.
>
> **Warten ist nicht nötig, um weiterzukommen:** Beginn, Ende und Halbjahreswechsel lassen
> sich von Hand eintragen (Form: `config/school_year.example.yaml`), die Ferien später
> ergänzen — der Import ergänzt ja, statt zu ersetzen. **Wichtig ist nur, dass die Ferien
> stehen, bevor der erste Zuteilungslauf greift**: Ein fehlender Ferienzeitraum erzeugt
> zusätzliche Unterrichtswochen und damit ein zu großes Jahresbudget (Schritt 2).
>
> Ferienimport und Speichern auf der Ferienseite wirken sofort; ein Neustart ist nicht nötig
> ([Wann Änderungen wirken](../admin/konfiguration.md#wann-änderungen-wirken)).

### 2. ⚠️ Die Zahl der Unterrichtswochen prüfen

**Der wichtigste Schritt.** Auf `/budget` steht sie unter der Stufentabelle:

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

Grundlage für die Entscheidung ist die **Hochrechnung des Vorjahres**: Lag die Auslastung
bei 30 %, waren die Beträge zu niedrig angesetzt oder der Nutzerkreis zu klein. Beides
lässt sich jetzt korrigieren, im laufenden Jahr nur mühsam.

### 4. Nutzerkreis und Jahrgänge

- Im SSO-System: Sind alle in ihre neuen Jahrgangsgruppen verschoben? Abgänger entfernt?
- `PUBLIC_STUDENT_GRADES` in der `.env`: noch vollständig? (Relevant, wenn ein neuer
  Jahrgang 5 dazukommt oder die 12 ausläuft.)
- Ist der Zugang zur Plattform noch für den richtigen Personenkreis freigegeben? Das
  entscheidet der Auth-Provider, nicht die Plattform.

### 5. Ersten Zuteilungslauf prüfen

Nicht auf den Montag warten, sondern trocken vorab:

```bash
docker compose exec backend python scripts/weekly_budget_accrual.py --dry-run
```

Erwartet: Für jede Nutzerin eine Zeile mit `⟲ Schuljahreswechsel, Verbrauch wird genullt`
und der neuen Grenze in Höhe **eines** Wochenbetrags.

Steht dort stattdessen „keine Unterrichtswoche", liegt der Stichtag noch in den Ferien —
das ist vor dem ersten Schultag richtig so.

⚠️ **Der erste echte Lauf muss in der ersten Schulwoche stattfinden.** Der Wechsel setzt den
Verbrauch auf null und rechnet die Zuschläge des neuen Schuljahres wieder hinzu. Kommt der
erste Lauf später, gilt alles bis dahin als nicht verbraucht: der Verbrauch der ersten Wochen
und Zuschläge, die in dieser Zeit schon aufgebraucht wurden. Ob der Lauf stattfand, zeigt
`/operations/status`.

---

## Prüfen, dass es gewirkt hat

Nach dem ersten Lauf im neuen Schuljahr:

```bash
docker compose exec backend python scripts/weekly_budget_accrual.py --dry-run
```

Erwartet: `diese Woche bereits gebucht` für alle. Ein zweiter Lauf darf nichts tun — das
ist die Idempotenz, auf der der ganze wöchentliche Betrieb beruht.

Auf `/budget` sollte die Hochrechnung neu bei null beginnen und als **unsicher**
gekennzeichnet sein (unter vier vergangenen Wochen).

## Wenn etwas schiefging

| Beobachtung | Ursache | Abhilfe |
|---|---|---|
| Zu viele Unterrichtswochen | Ferienzeitraum fehlt im Schuljahr auf der Ferienseite | Ergänzen; die Zahl auf `/budget` prüfen. Bereits gebuchte Wochen bleiben — die Grenze wird nie gekürzt |
| Nutzer:innen ohne Budget | Die alte Monatsdatei `budget_tiers.yaml` wurde nicht übernommen (`max_budget_eur`) | Stufen auf `/budget` neu eintragen; der Befund steht auf der Status-Seite |
| Grenzen nach dem ersten Lauf viel zu hoch | Erster Lauf erst Wochen nach Schulbeginn; Zuschläge des neuen Jahres waren schon verbraucht | Betroffene Konten am Proxy auf Verbrauch + ein Wochenbetrag setzen (Zuschläge in `budget_grants` bleiben als Protokoll) |
| Verbrauch nicht zurückgesetzt | Erster Lauf lief noch mit dem alten Schuljahr | Schuljahr auf der Ferienseite korrigieren; der nächste Lauf erkennt den Wechsel dann |
| „keine Unterrichtswoche" bei allen | Stichtag in den Ferien oder außerhalb des Schuljahres | Kein Fehler — vor dem ersten Schultag erwartet. **Aber prüfen, welches Schuljahr die Datei führt:** Steht dort noch das vergangene, findet der Lauf *nie* eine Unterrichtswoche |
| Ferienimport: „Die Quelle kennt kein Schuljahr …" | Das neue Jahr ist in der Stundenplanquelle noch nicht veröffentlicht | Warten oder Grenzen von Hand eintragen, Ferien später ergänzen (Schritt 1) |
| Von Hand geänderte Datei in `config/` wirkt nicht | Budget und Schuljahr liegen seit Stufe B in der Datenbank; die Datei wird nur einmal übernommen | Auf der Oberfläche ändern (`/budget`, `/settings/holidays`) |

## Weiter

- [Budget-System](../admin/budget.md) — Modell, Hochrechnung, Umstellung
- [Updates & Wartung](../admin/updates-und-wartung.md) — Abgänger, SSO-Gruppen
- [Stundenplan-Integration](../admin/stundenplan-integration.md) — Ferienimport
