# Fachbegriffe pflegen

Fachbegriffe und Stoffsteckbriefe sind **Schulinhalt, kein Softwareinhalt**. Die
Plattform liefert keine Begriffssätze mit; sie liefert den Weg, auf dem eine Fachschaft
ihre eigenen Begriffe hinein- und wieder herausbekommt.

Diese Seite richtet sich an Lehrkräfte, die diesen Bestand pflegen. Sie beschreibt das
Dateiformat und die beiden Wege — einspielen und wieder herausholen.

> [!NOTE]
> **Wozu der Aufwand?** Ein gepflegter Fachbegriff wirkt an drei Stellen: Er ist über
> Namen und Suchbegriffe auffindbar, er steht in der Sammlung zum Nachschlagen, und ein
> Assistent bekommt ihn ungefragt dazugelegt, wenn eine Frage dazu passt. Die letzte
> Stelle ist die wichtigste: Dort entscheidet dein Text, ob die KI die Sprache deiner
> Fachschaft spricht oder ihre eigene.

## Zwei Wege, einer davon zurück

Du kannst deine Begriffe **in Dateien pflegen** (etwa in einem Obsidian-Vault) und
einspielen, oder du pflegst sie **in der Oberfläche** im Editor. Beides geht, und du
kannst wechseln: Der Export gibt dir den Bestand jederzeit wieder als Dateien.

Beides findest du auf der **Fachseite**: **Meine Fächer → dein Fach → „weiterer Kontext"**.
Im gleichnamigen Reiter auf der Seite einer Unterrichtsgruppe stehen „Aus Dateien“ und „Als Zip“
nicht — nur „+ Neuer Baustein“.

| Schaltfläche | Was sie tut |
|---|---|
| **Aus Dateien** | Dateien wählen, Vorschau ansehen, einspielen |
| **Als Zip** | den ganzen Bestand des Fachs als Dateien sichern |
| **+ Neuer Baustein** | einen einzelnen Eintrag im Editor anlegen |

Einen einzelnen Eintrag holst du in seiner Detailansicht über **Als Markdown** heraus.

**Wer darf das?** Lehrkräfte des Fachs — genauer: wer in der **Fachschaftsgruppe** des
Fachs ist. Eine Rolle „Fachschaftsleitung" gibt es nicht; innerhalb der Fachschaft sind
alle gleichberechtigt. Dasselbe gilt für das Ändern, Archivieren und Verknüpfen im Editor.

> [!NOTE]
> Die Fachschaftsgruppe übernimmt die Plattform aus deinem Schulkonto. Wenn du das Fach
> unterrichten, die Schaltfläche aber mit einer Absage antwortet, fehlt diese Gruppe —
> das ist eine Sache der Administration, nicht deines Kontos.
>
> **Begriffe eines anderen Fachs** spielst du nicht in dein Fach ein — dort pflegt sie
> dessen Fachschaft. Fehlen sie, kann die Administration sie unter **Einstellungen →
> Fachbegriffe** in das richtige Fach einspielen, auch wenn es dort keine Fachschaft gibt.

## Eine Datei ist ein Eintrag

Am schnellsten geht es mit der **Vorlage**: Im Dialog „Aus Dateien" steht „Vorlage
herunterladen" — ein kleines Paket mit zwei Musterbegriffen, einem Stoffsteckbrief und
einer Kurzfassung dieser Seite. Ändere darin Titel und Inhalt, und du hast deine
erste eigene Datei.

Eine Datei besteht aus einem **Kopf** zwischen zwei Zeilen aus drei Strichen und einem
**Textteil** in Abschnitten:

Die erste Zeile im Kopf, `knotentyp`, sagt, welche Art Eintrag die Datei ist: ein
Fachbegriff (`begriff`) oder ein Stoffsteckbrief (`stoffsteckbrief`).

```markdown
---
knotentyp: begriff
titel: Energie
fassung: Grundfassung
ab_klasse: 6
bevorzugter_begriff: Energie
aliase: [Energieform, Power]
vertieft_in: ["[[Energie (Erhaltung)]]"]
---

## Definition

Energie ist die Fähigkeit eines Körpers oder Systems, Arbeit zu verrichten.

## Erklärung

…
```

Zeilen im Kopf, die mit `#` beginnen, sind Anmerkungen und werden nicht eingespielt.

### Der Kopf

| Feld | Bedeutung |
|---|---|
| `knotentyp` | `begriff` oder `stoffsteckbrief`. **Pflicht** — fehlt er, gehört die Datei nicht hierher und wird übergangen |
| `titel` | der Anzeigename. Gleichnamige Einträge sind erlaubt und normal |
| `id` | die Kennung, an der die Plattform den Eintrag wiedererkennt (siehe unten) |
| `fassung` | unterscheidet gleichnamige Einträge |
| `ab_klasse` | **nur** bei Begriffen mit mehreren Fassungen |
| `fach` | kannst du weglassen; eingespielt wird in das Fach, dessen Seite du offen hast |
| `bevorzugter_begriff` | die Bezeichnung, mit der ein Assistent antwortet |
| `aliase` | Suchbegriffe (siehe unten) |
| `genus`, `plural` | Artikel und Mehrzahl — eine Hilfe für alle, die Deutsch als Zweitsprache lernen |
| `bildungsplan` | Fundstellen, Schema `<Fachkürzel> <Abschnitt> (<Nummer>)` |
| `oberbegriff`, `verwandt`, `voraussetzung`, `vertieft_in` | Verbindungen zu anderen Einträgen, als `[[Dateiname]]` |
| `illustrationen` | Abbildungen mit Datei und Beschreibung |
| `quelle` | woher der Entwurf stammt |
| `angebot` | meist weglassen; `nur wenn genannt` für Einträge, deren Thema alltäglich klingt (siehe Punkt 2 unten) |

Stoffsteckbriefe haben zusätzlich `formel`, `smiles`, `trivialnamen`, `stoffklasse`,
`teilchen`, `eigenschaften`, `nachweis` und `ghs`.

> [!WARNING]
> **Ein Feld, das die Plattform nicht kennt, verschwindet** — mit einer Zeile im
> Bericht. Der Eintrag selbst bleibt: Über einen falschen Artikel die Definition und
> zehn Verbindungen zu verlieren, stünde in keinem Verhältnis.

### Der Textteil

| Abschnitt | Wohin |
|---|---|
| `## Definition` | der Anfang des Eintrags. Kurz, ein Merksatz |
| `## Erklärung`, `## Beispiele` | der weitere Text, in dieser Reihenfolge |
| `## Abgrenzung` | Verbindungen mit Erklärung. Jede Zeile braucht mindestens einen `[[Verweis]]`; gibt es nichts abzugrenzen: `- (keine)` |
| `## Fehlvorstellungen` | häufige Irrtümer |
| `## Offene Fragen` | wird **nicht** eingespielt — Platz für Notizen an die Fachschaft |

Einen anderen Abschnitt übernimmt die Plattform in den Text, meldet ihn aber als
Abweichung. Das ist Absicht: Ihn stillschweigend fallen zu lassen wäre der schlimmere
Fehler.

## Fünf Dinge, die den Unterschied machen

**1. Das Wichtigste zuerst.** Ein Assistent bekommt von langen Einträgen nur den Anfang
zu sehen. Die Definition sollte höchstens etwa 250 Zeichen lang sein, und der erste
Absatz der Erklärung trägt die zentrale Unterscheidung. Beispiele sind Zusatz für die
Detailansicht — verlass dich nicht darauf, dass sie ankommen.

**2. Aliase sind Suchbegriffe, keine Antwortbegriffe.** Hier gehört alles hinein, womit
jemand nach dem Begriff *fragt*: Synonyme, Schreibweisen anderer Quellen, Formelzeichen
— **auch unsaubere oder fachlich falsche Wörter**, die Schüler:innen benutzen. Sie
machen den Eintrag auffindbar. Geantwortet wird immer mit `bevorzugter_begriff`.

Ist ein Alias fachlich falsch, gehört die Richtigstellung als Fehlvorstellung daneben.

Ein Suchbegriff wirkt auch **mitten im Satz**: Steht er in einer
Chat-Nachricht, bietet die Plattform der KI den Eintrag mit seinem Titel an — sie holt ihn,
wenn er für die Antwort zählt —, legt ihn aber nicht ungefragt dazu. Wähle
Suchbegriffe deshalb als **zweite Namen** des Begriffs, nicht als Themenwörter: „Umwelt" am
Gefahrenpiktogramm GHS09 ließe die KI bei jedem Satz über Umweltschutz an das Piktogramm
denken. Welche Einträge oft angeboten und nie nachgeschlagen werden, kann dir die Administration
aus ihrer Statistik nennen — das ist die Liste zum Aufräumen.

Manchmal liegt nicht ein Wort, sondern das **Thema** zu nah am Alltag: Das Piktogramm GHS09
handelt von Umweltschäden, und die Plattform bot es auch ohne den Suchbegriff bei „Ich will
etwas für die Umwelt tun.“ an. Für solche Einträge gibt es das Feld `angebot: nur wenn genannt`
— in der Oberfläche **„Im Chat anbieten“**. Die Plattform bietet den Eintrag dann nur an, wenn
sein Titel oder ein Suchbegriff in der Nachricht steht. Eine Frage, die ihn deutlich trifft
(„Was bedeutet das Piktogramm mit dem toten Fisch?“), findet ihn weiter. Setze das Feld
nur, wenn dir ein Eintrag in fremden Zusammenhängen auffällt: Ohne es bietet die Plattform
auch Umschreibungen an, die keinen Suchbegriff treffen.

**3. Fehlvorstellungen im Wortlaut der Schüler:innen.** „Die Blasen in kochendem Wasser
sind Luft" wirkt, „Aggregatzustandsänderung wird häufig fehlinterpretiert" nicht. Ein
Assistent spricht die vermerkten Irrtümer an, wenn sie zur Frage passen — er zählt sie
nicht auf.

<!-- bild: fachbegriffe-pflegen/zwei-fassungen — Fachbegriff „Oxidation“ in zwei Fassungen (Kl. 8 Sauerstoffaufnahme, Kl. 10 Elektronenabgabe) mit „vertieft in“ -->

**4. Zwei Fassungen statt eines Kompromisses.** Bedeutet ein Begriff in Klasse 8 etwas
anderes als in Klasse 10, leg **zwei** Einträge an, unterscheide sie über
`fassung` und verbinde sie mit `vertieft_in`. Ein Eintrag, der beides zugleich zu
sagen versucht, ist für beide Jahrgänge falsch.

**5. Keine Verweise nach außen.** „Siehe Buch S. 42" oder „wie im Unterricht besprochen"
kann ein Assistent nicht auflösen.

## Verweise, die ins Leere zeigen

`[[Oxidationsmittel]]` verweist auf die **Datei** dieses Namens in deinem Paket. Gibt es
sie noch nicht, entsteht keine Verbindung — und das ist kein Fehler, sondern der
Normalfall beim Aufbau. Der Bericht listet solche Verweise nach Häufigkeit auf: Das ist
deine Arbeitsliste für die nächste Runde. Sobald das Ziel da ist, schließt der nächste
Lauf die Lücke von selbst.

## Begriffe anderer Fächer

**Verweisen statt doppelt anlegen.** NwT braucht „Fotosynthese", Biologie hat den Eintrag
schon: Verweise auf ihn, statt einen eigenen anzulegen. `[[Fotosynthese]]` findet ihn,
wenn Biologie ein **Bezugsfach** von NwT ist (das legt die Schule in ihrer Fächerliste
fest). Eindeutig in jedem Fach ist die **Kennung** des Eintrags, etwa `[[bio-fotosynthese]]`.
Sie steht in seiner Detailansicht oben, neben Typ und Fassung. Führen zwei Bezugsfächer
denselben Titel, entsteht über den Titel keine Verbindung — dann hilft nur die Kennung.

**Ein eigener Eintrag braucht eine Abgrenzung.** Führt ein anderes Fach schon einen Begriff
desselben Namens — oder ist dein Titel dort ein Suchbegriff —, legt die Plattform deinen nur an,
wenn er den vorhandenen unter `## Abgrenzung` nennt, mit dem Unterschied:

```markdown
## Abgrenzung

- [[bio-fotosynthese]] – in NwT die Energiewandlung im Blatt, ohne die Stoffwechselchemie
```

Ohne Abgrenzung überspringt der Import die Datei und nennt den vorhandenen Eintrag. Im Editor
fragt die Plattform beim Speichern nach („Mit Abgrenzung speichern"); den Unterschied trägst
du danach unter „Verknüpfen" als Hinweis ein. Gleiche **Suchbegriffe** in zwei Fächern sind
erlaubt — der Bericht nennt sie nur.

Einträge, die schon vor dieser Prüfung doppelt angelegt waren, bleiben bearbeitbar. Die Admins haben
eine Liste davon; ob einer zurücktritt oder beide sich abgrenzen, entscheiden die
Fachschaften.

## Abbildungen

Leg SVG-Dateien in einen Unterordner `_Abb/`, trag sie unter
`illustrationen` mit einer **Beschreibung** ein und setze `![[dateiname.svg]]` an
die Stelle im Text, an der die Abbildung erklärt wird.

Die Beschreibung ist kein Beiwerk. Sie ist das, was ein Assistent über das Bild weiß —
er sieht die Zeichnung nicht — und das, was ein Screenreader vorliest.

> [!IMPORTANT]
> **Nur SVG, und nur ohne Beiwerk.** Zeichnungen mit Skripten, eingebetteten Dokumenten
> oder Verweisen auf fremde Server werden abgewiesen. Der Eintrag wird trotzdem
> eingespielt, nur ohne das Bild; der Grund steht im Bericht. Ein **Foto oder gerendertes
> Bild in der SVG** (PNG, JPEG, GIF oder WebP, in die Datei eingebettet) ist erlaubt —
> so exportieren viele Programme etwa Orbital-Darstellungen.

## Einspielen: erst Vorschau, dann bestätigen

1. Auf der Fachseite, Reiter **„weiterer Kontext“**: **„Aus Dateien“**.
2. **„Dateien wählen“** — einzelne `.md`-Dateien, einzelne `.svg` oder ein **Zip-Paket** mit
   allem darin.
3. **„Vorschau“**. Bis hierher ist nichts geschrieben; was die Vorschau zeigt, steht unten.
   Hast du Dateien geändert, holt **„Vorschau erneuern“** den neuen Stand.
4. **„Einspielen“**. Geklappt hat es, wenn **„Eingespielt: …“** mit den Zahlen erscheint.
5. **„Schließen“.**

<!-- bild: fachbegriffe-pflegen/vorschau — Vorschau vor dem Einspielen: Gruppen Neu, Wird aktualisiert, In der Oberfläche bearbeitet, Hinweise -->

Die Vorschau zeigt je Datei, was geschähe:

| | |
|---|---|
| **In der Oberfläche bearbeitet** | siehe unten — hier fragt die Vorschau nach |
| **Nicht eingespielt** | die Datei konnte nicht zugeordnet werden; der Grund steht unter „Hinweise" |
| **Neu** | kommt hinzu |
| **Wird aktualisiert** | die Datei gewinnt |
| **Unverändert** | steht schon genau so im Speicher |

Dazu die Hinweise und die Verweise ins Leere.

> [!WARNING]
> **Einspielen heißt veröffentlichen.** Es gibt keinen Entwurfszustand: Was eingespielt
> ist, sehen alle, die das Fach lesen dürfen — auch Schüler:innen. Der Prüfschritt liegt
> **vor** dem Einspielen. Tragen deine Dateien ein Feld `pruefstatus`, wird es nicht
> übernommen; die Vorschau weist aber darauf hin, wenn etwas nicht als geprüft markiert
> ist.

### Wenn jemand in der Oberfläche gearbeitet hat

Hat jemand einen Eintrag seit dem letzten Einspielen im Editor bearbeitet, wird er
**nicht** überschrieben. Er erscheint in der Vorschau ganz oben, und du entscheidest je
Zeile: behalten (die Vorgabe) oder mit der Datei überschreiben.

Das ist der Grund, warum diese Gruppe oben steht — sie ist das Einzige, wozu die
Vorschau eine Frage stellt.

### Wann die Einträge auffindbar sind

Über **Namen und Suchbegriffe** sofort. Damit ein Assistent sie auch **inhaltlich**
findet, muss die Plattform sie erst verarbeiten; das beginnt gleich nach dem Einspielen
und dauert wenige Augenblicke. Klappt es einmal nicht — etwa weil der KI-Dienst gerade
nicht erreichbar ist —, holt die Plattform es in der Nacht nach.

## Umbenennen und die Kennung `id`

Jeder Eintrag hat eine **Kennung**, an der die Plattform ihn wiedererkennt. Du brauchst
sie nicht zu setzen: Beim ersten Einspielen wird eine vergeben (aus Fachkürzel und
Dateiname, etwa `ch-oxidation-sauerstoffaufnahme`), und der Export trägt sie in die
Datei ein.

> [!CAUTION]
> **Solange keine `id` in deiner Datei steht, hängt die Identität am Dateinamen.**
> Benennst du die Datei dann um, entsteht beim nächsten Einspielen ein **zweiter**
> Eintrag. Willst du umbenennen, trag vorher die Kennung ein, die der Bericht
> nennt — oder exportiere einmal, dann steht sie überall drin.

Erlaubt sind Kleinbuchstaben, Ziffern und Bindestriche. Eine Kennung, die davon
abweicht, wird verworfen und gemeldet; die Datei wird trotzdem gelesen.

**Der alte Name bleibt als Alias.** Änderst du bei gleicher Kennung den `titel:`, übernimmt
die Plattform den bisherigen Titel als Alias — ebenso beim Umbenennen in der Bibliothek.
So finden Curricula und Stundenentwürfe, die den Begriff unter dem alten Namen nennen, ihn
weiter. Der Export schreibt ihn unter `aliase:` in die Datei.

## Gerüste aus dem Curriculum

Ein Curriculum zeigt über der Tabelle, welche Begriffe es nennt, die es in der Bibliothek
noch nicht gibt; **Gerüste (Zip)** lädt sie als Dateien in diesem Format herunter
([Schulcurriculum](curriculum.md)). Jede Datei hat schon Titel und Fach und im Kopf die
Zeile `geruest: true`. Schreib die Definition darunter und spiel das Bündel wie gewohnt ein.

Ein Gerüst **ohne Definition** spielt der Import nicht ein — es steht in der Vorschau unter
„Nicht eingespielt" mit dem Grund. Sonst landete ein leerer Begriff in der Sammlung, die
auch Schüler:innen sehen. Ausgefüllte Gerüste werden ganz normale Einträge.

## Herausholen: Export

„Als Zip" gibt dir den Bestand des Fachs als Dateien — dasselbe Format, das der Import
liest. Ein einzelner Eintrag geht über „Als Markdown" in seiner Detailansicht.

> [!WARNING]
> **Der Export ersetzt deinen Arbeitsordner nicht.** Er ist der Stand der
> Bibliothek, nicht deine Datei von vorgestern. Nicht mitkommen können:
>
> - **Verweise auf Begriffe, die es noch nicht gibt.** Sie sind zu keiner Verbindung
>   geworden und daher im Speicher nicht abgebildet. Wer damit einen gepflegten Ordner
>   überschreibt, verliert genau die Arbeitsliste für die Breite.
> - `pruefstatus`, Verweise im Fließtext und der Abschnitt „Offene Fragen".
>
> Dieselbe Liste liegt dem Paket als `_Export-Hinweise.txt` bei. Zum Sichern und
> Weitergeben taugt der Export; zum Zurückspielen in einen gepflegten Ordner erst, wenn
> der Bestand vollständig ist.

## Was schiefgehen kann

| Meldung | Was zu tun ist |
|---|---|
| „nicht lesbar" | Der Kopf ist kaputt — meist ein Anführungszeichen zu viel. Enthält ein Wert selbst Anführungszeichen, nimm einfache: `'…'` |
| „Fach „X" unbekannt" / „importiert wird nach Y" | Die Datei nennt ein anderes Fach. Zeile löschen oder das richtige Fach öffnen |
| „keine `id` ableitbar" | Der Dateiname besteht nur aus Sonderzeichen. Datei umbenennen oder `id:` setzen |
| „Kennung … gehört in diesem Bündel schon zu …" | Zwei Dateien im Paket beanspruchen dieselbe Kennung — meist eine kopierte Datei, deren `id:` mitkam, oder zwei Dateinamen, die sich nur in Groß- und Kleinschreibung oder Satzzeichen unterscheiden. Die zweite Datei wurde übersprungen. Trag in ihr eine eigene `id:` ein (oder lösch die kopierte Zeile) und spiel erneut ein |
| „Abbildung abgelehnt" | Die SVG enthält Skripte oder Verweise nach außen |
| „Gerüst ohne Definition" | Ein Gerüst aus dem Curriculum ist noch leer. Definition eintragen und erneut einspielen |
| „größer als …" / „entpackt … MB" | Das Paket ist zu groß. In mehreren Läufen einspielen |

## Verwandte Seiten

- [Bibliothek](bibliothek.md) — wie Bausteine im Chat wirken
- [Fächer und Gruppen](faecher.md)
