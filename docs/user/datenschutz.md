# Datenschutz

## Was wird gespeichert?

{{plattform}} speichert deine Chat-Verläufe auf dem Schulserver. Das ist notwendig, damit du frühere Gespräche wiederfinden kannst.

Gespeichert werden:
- Die Inhalte deiner Gespräche (Fragen und Antworten)
- Der Zeitpunkt der Nachrichten
- Welches KI-Modell verwendet wurde
- Die anfallenden Kosten pro Gespräch (für die Budgetübersicht und „Mein Verbrauch“ im Profil, die nur du siehst)

**Nicht** gespeichert werden:
- Dein echter Name oder deine E-Mail-Adresse in Verbindung mit den Chat-Inhalten
- Passwörter oder andere Zugangsdaten

Das sind nur die wichtigsten Punkte. **Vollständig** — mit Werkstatt, Einstellungen,
Gruppen, Rückmeldungen und allem anderen — zeigt es dir **Profil → Meine Daten** (siehe
[unten](#deine-daten-ansehen-herunterladen-löschen)).

## Was landet beim KI-Anbieter?

Wenn du eine Nachricht sendest, geht sie über einen schuleigenen Vermittlungsserver an den KI-Anbieter. Übertragen wird der **Inhalt der Konversation**, also deine Fragen und die bisherigen Antworten im aktuellen Gespräch. Dazu kommen die Anweisungen der Plattform an die KI. Damit die Antwort passt, stehen darin einige Angaben:

- bei Schüler:innen die **Klassenstufe**, etwa „Klasse 8“;
- das **Fach**, wenn der Chat zu einem Fach gehört;
- in Chats zu einer **Unterrichtsgruppe** der aktuelle Unterricht (siehe unten); bei Lehrkräften auch der Name der Gruppe, etwa „Chemie, 8b“, damit Parallelklassen unterscheidbar bleiben. Bei Schüler:innen steht dort nur das Fach, nie die Klasse;
- das heutige Datum und die schulfreien Tage;
- die Anweisungen des Assistenten und passende Bausteine aus der Bibliothek.

Der KI-Anbieter erhält **nichts**, was dich als Person erkennbar macht: keinen Namen, keine E-Mail-Adresse, kein Schulkonto. Statt deines Namens wird ein anonymer Code übermittelt, der keinen Rückschluss auf deine Identität zulässt. Die Zuordnung zwischen Code und Person liegt ausschließlich auf dem Schulserver.

### Aktueller Unterricht in Gruppen-Chats

Führst du einen Chat **mit Bezug zu einer Unterrichtsgruppe**, gibt die Plattform der KI ein paar Sätze zum aktuellen Unterricht mit, damit der Assistent passend helfen kann: Thema und Inhalte der letzten und vorletzten Stunde, das nächste Thema sowie Termin und Umfang der nächsten Klassenarbeit. „Inhalte“ heißt: welche Kompetenzen aus dem Bildungsplan und welche Fachbegriffe die Lehrkraft für die Stunde eingetragen hat. Hat sie die Stunde noch nicht nachbereitet, steht dabei „laut Plan“. Dazu kommen die Namen der Fachbegriffe, die die Gruppe in der laufenden Unterrichtseinheit schon hatte. Es geht nur mit, was alle in der Gruppe ohnehin lesen dürfen.

**Assistenten-Vorschlag im Chat**: Passt eine Nachricht im normalen Chat zu einem Assistenten, fragt die Plattform ein kurzes Modell, welcher passt. Dafür geht **dieselbe Nachricht ein zweites Mal** an einen KI-Anbieter — über denselben Vermittlungsserver, ohne deinen Code, zusammen mit den Namen und Beispielsätzen der infrage kommenden Assistenten. Gespeichert wird nur, welche Assistenten in diesem Chat schon angeboten wurden (ihre Nummern, damit derselbe nicht noch einmal kommt); diese Angabe wird mit dem Chat gelöscht.

**Begriffsvorschläge im Stundenentwurf**: Schlägt die Leiste „Kompetenzen und Fachbegriffe" Begriffe vor, geht der Text des Entwurfs — Titel, Stundenziel und Phasen — an den KI-Anbieter, auf demselben Weg und mit demselben anonymen Code wie im Chat. Das geschieht auf Knopfdruck und automatisch, nachdem der Stundenassistent den Entwurf geändert hat; den Entwurf kennt der Assistent dann ohnehin.

**In den Chats der Gruppe nicht** übermittelt werden interne Planungsfelder der Lehrkraft — etwa Kommentare, Reflexionen, Fixpunkte oder die einzelnen Phasen einer Stunde. (Die Phasen gehen nur mit, wenn die Lehrkraft selbst für ihren Entwurf Begriffe vorschlagen lässt, siehe oben.) In den Chats der Gruppe werden nur Angaben weitergegeben, die ohnehin für die Gruppe bestimmt sind (Themen, Stundenziele, Kompetenzen und Fachbegriffe der Stunden, Klassenarbeits-Umfang). Material bleibt draußen — ein Arbeitsblatt mit Lösungen etwa.

Dasselbe gilt für die **Bibliothek**: Jahrespläne, Unterrichtseinheiten und Stundenentwürfe sind den **Lehrkräften ihrer Unterrichtsgruppe** vorbehalten. Schüler:innen derselben Gruppe finden sie weder über die Suche noch über einen Direktaufruf.

## Warnung bei persönlichen Daten

Auch wenn der KI-Anbieter deinen Namen nie erfährt (siehe oben): Der **Inhalt** deiner
Nachricht wird übertragen. Tippst du dort echte Namen, Adressen oder Kontaktdaten —
von dir oder von anderen — hinein, landen diese beim Anbieter, obwohl das selten
nötig ist.

Damit das nicht aus Versehen passiert, prüft die Plattform deine Nachricht **vor dem
Senden lokal auf dem Schulserver** auf personenbezogene Daten: Namen, Wohnorte und
Adressen sowie E-Mail-Adressen, Telefonnummern und IBANs.

Wird etwas gefunden, erscheint ein Hinweis mit den markierten Stellen — **gesendet
wurde zu diesem Zeitpunkt noch nichts.** Du entscheidest:

- **Bearbeiten:** zurück zur Nachricht, um die Angaben zu entfernen oder zu ändern.
- **Trotzdem senden:** wenn die Daten bewusst gewollt sind (z. B. eine erfundene
  Beispieladresse für eine Übung), sendest du die Nachricht unverändert.

Der Hinweis ist eine **Empfehlung, keine Sperre.** Die Prüfung läuft vollständig auf
dem Schulserver, **ruft nichts extern auf** und **speichert nichts**.

**Dateien prüft die Warnung nicht.** Hängst du eine Datei an, erinnert dich ein Hinweis
darüber, selbst hineinzuschauen. Abschalten kannst du ihn mit „Nicht mehr anzeigen“, wieder
einschalten im [Profil](profil.md). Eine Prüfung der Dateien schlüge bei fast jedem Arbeitsblatt
an, weil Texte aus dem Unterricht viele Namen enthalten, und Bilder ließen sich ohnehin nicht
prüfen.

> [!WARNING]
> **Ehrlich gesagt:** Die Erkennung findet vieles, aber nicht alles — verlass dich
> nicht allein darauf. Die Entscheidung, welche Daten du teilst, bleibt bei dir.

> 📷 *Screenshot folgt: Hinweis auf persönliche Daten vor dem Senden.*
<!-- Ersetzen durch: ![PII-Warnung](/help-images/datenschutz/pii-warnung.png) -->

## Hinweis auf Hilfsangebote

Damit du in schwierigen Situationen nicht allein bleibst, prüft die Plattform deine
Nachrichten **lokal auf dem Schulserver** auf Anzeichen einer persönlichen Krise —
mit einer einfachen Stichwortliste, **ohne KI**. Die Prüfung selbst schickt nichts an
den KI-Anbieter.

Erkennt die Plattform einen solchen Hinweis, geschieht dreierlei:

- Im Chat erscheint ein **Hilfe-Banner** mit schulischen und externen Anlaufstellen.
- Die KI bekommt für ihre Antwort eine zusätzliche Anweisung: ruhig nachfragen, wie es dir
  geht, auf Hilfe hinweisen, keine Mengen oder Methoden nennen. Diese Anweisung geht mit
  deiner Nachricht an den KI-Anbieter. Sie enthält keine Angaben über dich.
- Das Gespräch wird für das **Krisenteam** markiert, ohne deinen Namen (siehe
  [Wer kann meine Chats lesen?](#wer-kann-meine-chats-lesen)).

Dein Gespräch wird dabei **nicht** unterbrochen. Weitere Inhalte als die Konversation selbst
werden nicht gespeichert.

> 📷 *Screenshot folgt: Hilfe-Banner mit Anlaufstellen im Chat.*
<!-- Ersetzen durch: ![Hilfe-Banner](/help-images/datenschutz/hilfe-banner.png) -->

## Wer kann meine Chats lesen?

Deine Gespräche sind für andere Nutzerinnen und Nutzer — auch für Lehrkräfte — **nicht**
einsehbar. In zwei eng geregelten Ausnahmefällen ist ein Zugriff möglich:

- **Hinweis auf eine Krise:** Erkennt die Plattform Anzeichen einer Notlage (siehe
  „Hinweis auf Hilfsangebote"), kann das **Krisenteam** der Schule in das betroffene
  Gespräch sehen — Personen, die dafür ausgebildet und benannt sind, etwa die
  Schulsozialarbeit. Wer einen Fall öffnet, muss sich dafür neu anmelden. Der Zugriff ist
  zeitlich befristet, erfolgt **nur lesend**, und **jeder** Zugriff wird protokolliert.
  Die Administration der Plattform sieht deine Gespräche dabei nicht. Eine Nachricht, die du später bearbeitet und
  ersetzt hast, ist in dieser Einsicht weiterhin zu sehen (als ersetzt gekennzeichnet) —
  in deinem eigenen Verlauf nicht mehr.
- **Rechtliche Verpflichtung:** etwa auf richterliche Anordnung.

Außerdem kannst du einen Chat selbst weitergeben: Hängst du ihn an eine
[Rückmeldung](#rückmeldungen), lesen die Administrator:innen der Schule diese Kopie.

Die Plattform kann ein Gespräch **nicht** von sich aus deiner Person zuordnen: Die
Verbindung zwischen dem anonymen Code und einer Person liegt allein auf dem Schulserver.
Braucht das Krisenteam sie, um dir helfen zu können, bittet es die Administration darum.
Auch das wird protokolliert, und auch dann sieht die Administration nicht, was du
geschrieben hast.

## Wie lange bleiben meine Daten?

| Was | Löschung |
|-----|---------|
| Einzelne Konversation | 3 Monate nach der letzten Nachricht |
| Gesamter Account | 3 Monate nach dem letzten Login |
| Eigene Bausteine, die nur du siehst *(Lehrkräfte)* | mit dem Account |
| Eigene Bausteine, die du geteilt hast *(Lehrkräfte)* | bleiben — ohne deinen Namen |
| Eigene Assistenten, die nur du nutzt *(Lehrkräfte)* | mit dem Account |
| Eigene Assistenten, die du geteilt hast *(Lehrkräfte)* | bleiben — ohne deinen Namen; ändern können sie dann nur Admins |
| Deine Werkstatt (Bilder, Diagramme, Dokumente) | nach der Aufbewahrungsfrist — ab Werk 1 Jahr für Schüler:innen, 2 Jahre für Lehrkräfte, die Schule kann es ändern; jedes Bearbeiten beginnt sie neu — oder mit dem Account |
| Gruppenmitgliedschaften, Lernstand, eigene Einstellungen | mit dem Account |
| Rückmeldungen (Feedback) | 180 Tage nach dem Abschluss; offene bleiben stehen |

Die Löschung erfolgt automatisch. Es gibt keine manuelle Wiederherstellung gelöschter Daten.

**Was du aus dem Chat behältst, liegt in deiner [Werkstatt](werkstatt.md)** — nur du siehst
es, auch keine Lehrkraft. Löschen kannst du jedes Produkt dort selbst. Sonst verschwindet es
nach der Aufbewahrungsfrist (sie beginnt bei jedem Bearbeiten neu) oder mit deinem Account.
Schüler:innen legen keine Bausteine in der Bibliothek an; das tun nur Lehrkräfte.

Was du mit einer Klasse, einer Fachschaft oder der Schule geteilt hast, wird beim
Löschen deines Accounts **nicht** mitgelöscht — sonst fehlte es plötzlich in den
Planungen anderer. Der Baustein bleibt, die Verbindung zu dir wird entfernt.

> [!NOTE]
> **Ausnahme bei Krisen-Hinweisen:** Wird ein Gespräch wegen eines möglichen
> Krisen-Hinweises markiert, bleibt es länger erhalten — solange die Schule den Fall
> bearbeitet und danach noch bis zu 180 Tage, auch wenn du es selbst löschst. So ist
> sichergestellt, dass Hilfe nicht an einer zu frühen Löschung scheitert.

> [!IMPORTANT]
> Was du über die Aufbewahrungsfrist hinaus brauchst, lade aus der Werkstatt herunter —
> {{plattform}} ist kein dauerhaftes Archiv.

## Deine Daten ansehen, herunterladen, löschen

<!-- bild: datenschutz/meine-daten — Seite „Meine Daten“ mit Aufstellung je Art, Kopie herunterladen, Inhalte löschen -->

Unter **Profil → Meine Daten** siehst du alles, was {{plattform}} zu dir speichert: je Art, wie
viele Einträge es gibt, aus welcher Zeit und wann sie gelöscht werden. Die Liste ist
vollständig, denn sie entsteht aus derselben Aufstellung, nach der dein Konto gelöscht wird.

- **Vermerke in Daten anderer** stehen getrennt. Dort steht nur, *dass* du etwas getan hast,
  zum Beispiel einen Stand der Unterrichtsplanung gespeichert. Die Einträge gehören anderen oder
  der Schule.
- **Kopie herunterladen:** Du bekommst eine Datei (JSON) mit allen deinen Daten, auch deinen
  Chats und Nachrichten. Bilder und Dateien aus der Werkstatt stehen nur mit ihren Angaben
  darin. Herunterladen kannst du sie in der [Werkstatt](werkstatt.md). Bewahre die Datei
  sorgfältig auf: Sie enthält alles, was du geschrieben hast.
- **Alle meine Inhalte löschen:**
  - Es gehen deine Chats, deine Werkstatt, deine Einstellungen, private Bausteine und
    Assistenten und deine Zugänge für KI-Programme.
  - Dein Konto und dein Budget bleiben, ebenso alles, was du mit anderen teilst. Die Einrichtung
    beginnt danach von vorn.
  - Zum Bestätigen tippst du „löschen“ ein. Rückgängig machen lässt sich das nicht.

In der Vorschau einer Lehrkraft zeigt die Seite nichts: Sie gehört zum eigenen Konto.

### Wenn du der Nutzung widersprichst

Du darfst der Verarbeitung deiner Daten widersprechen. Bei Schüler:innen entscheiden darüber
meist die Erziehungsberechtigten. Der Widerspruch geht an die **Schule**, nicht an
{{plattform}}. Die Schule trägt dich dann in eine Gruppe deines Schulkontos ein.

Bei der nächsten Anmeldung schaltet {{plattform}} sich für dich ab und löscht deine Daten.
**Wichtig:** Eine Anmeldung bleibt bis zu 30 Tage gültig. Bis dahin läuft {{plattform}} noch.
Willst du, dass der Widerspruch sofort wirkt, melde dich ab (Nutzermenü → „Abmelden“) und
wieder an, nachdem die Schule dich eingetragen hat. Nur ein
Gespräch, das die Schule wegen eines möglichen Krisen-Hinweises noch aufbewahren muss, bleibt bis
zum Ende dieser Frist. Statt der Plattform siehst du dann eine Seite, auf der steht, wie du wieder
Zugang bekommst.

## Rückmeldungen

Wenn du über **„Feedback geben"** eine Meldung schreibst, werden drei Arten von Daten
gespeichert:

| Was | Woher | Löschung |
|-----|-------|---------|
| Dein Meldungstext samt technischem Kontext (Version, Seite, Browser, Fenstergröße; aus dem Chat auch Assistent und Modell) | Du schreibst ihn, den Kontext legt die Plattform bei | 180 Tage nach dem Abschluss der Meldung |
| Eine **freiwillige** Kontaktangabe | nur wenn du das Feld ausfüllst | beim Abschluss der Meldung, spätestens mit der Meldung |
| Eine **Kopie des Chats**, wenn du ihn anhängst | nur mit gesetztem Häkchen (über das Symbol im Chat ist es schon gesetzt) | beim Abschluss der Meldung, sofern sie nicht ausdrücklich behalten wird |

Die Meldung trägt dein Pseudonym (den anonymen Code, siehe oben) und deine Rolle — sonst keine Identität. Lesen können sie
nur die Administrator:innen der Schule; sie dient allein der Verbesserung der Plattform.
Eine Kontaktangabe wird **ausschließlich** für Rückfragen zu dieser einen Meldung
genutzt, nie als Grundlage für Einsicht in Chats.

Den angehängten Chat lesen die Administrator:innen ebenfalls. Er bleibt **länger erhalten**
als die normalen drei Monate, denn er folgt der Frist der Meldung. Öffnest du das Formular über
das Symbol im Chat, ist das Häkchen schon gesetzt; nimm es heraus, wenn du den Chat nicht
mitschicken willst.

Wird dein Konto gelöscht, bleibt die Meldung als Befund über die Software bestehen,
verliert aber Pseudonym und Kontaktangabe und ist dann niemandem mehr zuzuordnen.

### Daumen an Antworten

Bewertest du eine Antwort mit Daumen hoch oder runter, wird die Bewertung **an der Antwort**
gespeichert und mit dem Chat gelöscht. Zusätzlich zählt die Plattform sie in eine
Wochensumme je Assistent, Modell und Rolle (Schüler:in oder Lehrkraft) — **ohne** dich und
ohne den Chat. Diese Summen bleiben auch nach dem Löschen der Chats; aus ihnen lässt sich
nicht ablesen, wer wie bewertet hat. Die Administration sieht die Wochensummen; die Lehrkraft,
die einen Assistenten gebaut hat, nur die Gesamtsumme für ihn, und das erst ab 10 Bewertungen
von Schüler:innen bzw. von Lehrkräften.

Mehr dazu: [Feedback geben](/help/feedback).

## Weiterführende Informationen

Für die vollständige [Datenschutzerklärung](/info/datenschutz) und das [Impressum](/info/impressum) besuch bitte die entsprechenden Seiten.
