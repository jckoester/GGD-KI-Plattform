# Verantworten

<!-- Entwurf (Päckchen BL). Bausteine aus der Szenarien-Matrix; Nummern nur als Kommentar. Sie-Form. -->

Für Schulleitung, Datenschutz und Schulträger: Daten, Kosten, Leitbild.

Wer über den Einsatz entscheidet, fragt nicht „Was kann ich damit tun?“, sondern: Ist das rechtlich
sauber, was kostet es, und behalten wir die Kontrolle? Die drei Abschnitte antworten darauf in
dieser Reihenfolge.

> [!NOTE]
> Diese Seite beschreibt die **Software**. Verträge, Beträge und Zuständigkeiten einer bestimmten
> Schule stehen auf den Seiten dieser Schule.

<!-- V1 -->
## Pseudonyme und Löschfristen

**Datensparsamkeit ist eingebaut, nicht versprochen.**

Sie sollen unterschreiben, dass mehrere hundert Kinder mit einem KI-Dienst arbeiten. Ihr
Datenschutzbeauftragter fragt: Welche Daten gehen wohin, wie lange bleiben sie, und wer kann sie
einsehen?

**1. Der Weg der Daten.** Angemeldet wird über das vorhandene Schulkonto. Die Plattform läuft auf
einem Server der Schule; nur von dort geht eine Anfrage an den KI-Anbieter — mit dem Text des
Gesprächs, der Klassenstufe und dem Fach, und mit einem Pseudonym statt eines Namens.

```mermaid
flowchart LR
  K["Schüler:in oder Lehrkraft<br>Anmeldung mit dem Schulkonto"] --> S["Server der Schule<br>kennt den Namen, speichert die Chats"]
  S -- "Gespräch, Klassenstufe, Fach — Pseudonym statt Name" --> A["KI-Anbieter"]
  A -- "Antwort" --> S
```

**2. Die Fristen.** Konten werden 90 Tage nach der letzten Anmeldung gelöscht, Chats 93 Tage nach
der letzten Nachricht — automatisch, jede Nacht. Für jede gespeicherte Angabe, die an einem
Pseudonym hängt, ist festgelegt, wann sie gelöscht wird oder warum sie bleibt.

**3. Das Protokoll.** Wer in der Verwaltung was getan hat, steht in einem Audit-Log, das sich nur
lesen lässt. Auch dessen Einträge haben Fristen: Anmeldungen 180 Tage, Moderation ein Jahr,
Verwaltung zwei Jahre.

**Was dahinter geschieht.** Das Pseudonym entsteht auf dem Server der Schule aus der Kennung des
Schulkontos und einem geheimen Schlüssel der Schule; es lässt sich nicht zurückrechnen. Mit
KI-Anbietern spricht allein ein Vermittler auf diesem Server — keine andere Komponente, und nie
der Browser der Kinder. Vor dem Absenden prüft die Plattform jede Nachricht auf dem Server der
Schule auf Namen, Adressen, Telefonnummern und Ähnliches und warnt, bevor etwas gesendet ist.

Jede Person sieht unter „Meine Daten“, was zu ihr gespeichert ist, kann eine Kopie herunterladen
und ihre Inhalte löschen. Chats anderer kann niemand öffnen — keine Lehrkraft, nicht die
Schulleitung, nicht die Administration der Plattform. Die eine vorgesehene Ausnahme ist der
Verdacht auf eine Notlage: Dann kann das von der Schule benannte Krisenteam das eine gemeldete
Gespräch lesen, befristet und protokolliert; wer dahintersteht, ermittelt auf Auftrag eine zweite
Person ([Wenn es meinem Kind schlecht geht](lernen.md#wenn-es-meinem-kind-schlecht-geht)).

Dass diese Regeln halten, prüfen automatische Tests bei jeder Änderung am Code — etwa, dass für
keine Tabelle mit Pseudonym die Löschregel fehlt.

**Die Grenze.** Die Software ersetzt keinen Vertrag zur Auftragsverarbeitung mit dem Anbieter,
keine Datenschutz-Folgenabschätzung und keine Information der Eltern — sie liefert dafür die
Fakten. Was Kinder selbst in den Chat schreiben, geht an den Anbieter. Und ob ein Anbieter Anfragen
speichert oder zum Training nutzt, regelt der Vertrag mit ihm, nicht die Plattform.

<!-- V2 -->
## Kosten steuern über Budgets

**Die Schule legt fest, was es höchstens kostet — vorher, nicht hinterher.**

Ihr Schulträger fragt, was das kostet — und ob die Rechnung am Jahresende höher ausfallen kann als
geplant.

**1.** Die Schule trägt ein, was sie im Haushaltsjahr einplant, und je Klassenstufe und für
Lehrkräfte einen Betrag je Unterrichtswoche. Die Plattform zeigt sofort, worauf sich die Schule
damit festlegt: Wochenbetrag × Unterrichtswochen × Personen.

**2.** Jede Person sieht ihr eigenes Budget. Günstige Modelle verbrauchen es langsam, starke Modelle
und Bilder schneller. Es wächst mit jeder Unterrichtswoche; ist es aufgebraucht, kommt in der
nächsten Woche neues dazu.

**3.** Die Verwaltung sieht den Verbrauch je Stufe, eine Hochrechnung aufs Jahr und den Stand
gegenüber dem Haushaltsansatz — früh genug, um die Wochenbeträge nachzustellen.

**Ein Rechenbeispiel** — mit den Beispielwerten, die der Software beiliegen, nicht mit dem Budget
einer bestimmten Schule:

| | je Woche | im Schuljahr (40 Unterrichtswochen) |
|---|---|---|
| Schüler:in Klasse 5–7 | 0,04 € | 1,60 € |
| Schüler:in Klasse 8–9 | 0,06 € | 2,40 € |
| Schüler:in Klasse 10 | 0,08 € | 3,20 € |
| Schüler:in Kursstufe | 0,14 € | 5,60 € |
| Lehrkraft | 0,31 € | 12,40 € |

Für eine Schule mit 90 Kindern je Jahrgang von Klasse 5 bis 12 und 70 Lehrkräften ergibt das eine
Zusage von rund 3.000 € im Schuljahr: 2.160 € für die Schüler:innen, 868 € für die Lehrkräfte.
Dazu kommt, was die Plattform selbst verbraucht, etwa für die Suche in der Bibliothek; die Vorgabe
rechnet dafür mit 15 % des Schüleranteils, hier rund 320 €. Die Zusage ist die Obergrenze, nicht
die Rechnung: Bezahlt wird, was tatsächlich verbraucht wird.

**Was dahinter geschieht.** Die Obergrenze jeder Person wächst mit jeder Unterrichtswoche. Ferien
bekommen nichts, und ansparen lässt sich höchstens ein Vorsprung von wenigen Wochen. Was darüber
hinaus ungenutzt bliebe, fließt in einen gemeinsamen Topf, aus dem sich jede Person einige Male im
Halbjahr einen Nachschlag holen kann. Reicht der Haushaltsansatz nur noch für die zugesagten
Wochenbeträge, pausiert die Plattform die Nachschläge von selbst. Durchgesetzt wird die Grenze vom
Vermittler auf dem Server der Schule, bevor eine Anfrage den Anbieter erreicht.

**Die Grenze.** Ist ein Budget aufgebraucht, gibt es kein Ausweichen auf ein anderes Modell; das
ist Absicht. Rechnet ein Anbieter in Dollar ab, bleibt ein Kursrisiko. Server und Betreuung sind in
den Beträgen nicht enthalten. Und was ein Wochenbetrag im Alltag hergibt, hängt von den gewählten
Modellen und ihren Preisen ab — die Beispielwerte sind ein Ausgangspunkt, keine Empfehlung.

<!-- V3 -->
## Die Leitlinien der Schule in den Curricula

**Das Leitbild wird nachprüfbar.**

Ihre Schule hat sich Bildung für nachhaltige Entwicklung ins Leitbild geschrieben. Ob und wo das im
Unterricht vorkommt, weiß niemand genau — es steht in dreißig Curricula verteilt.

**1.** Die Schule legt ihre Leitlinien in der Bibliothek an, etwa die Nachhaltigkeitsziele oder ihr
Medienkonzept, jede mit ihren Aspekten.

**2.** Fachschaften verweisen in ihren Curricula darauf, so wie auf die Leitperspektiven des
Bildungsplans. Der Curriculum-Assistent schlägt passende Stellen vor.

**3.** Eine Übersicht zeigt je Leitlinie, in welchen Fächern und Klassenstufen sie vorkommt — und
wo nicht.

**Was dahinter geschieht.** Leitlinien, Leitperspektiven, Kompetenzen und Kapitel sind miteinander
verknüpft. Die Übersicht ist deshalb keine Liste, die jemand pflegt, sondern das, was in den
Curricula steht.

**Die Grenze.** Die Übersicht zeigt, was in den Curricula steht, nicht, was im Unterricht
geschieht. Eine Leitlinie muss nicht in jedem Fach vorkommen; die Zahl ist eine Information, kein
Maßstab.
