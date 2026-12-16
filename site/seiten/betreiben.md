# Betreiben

<!-- Entwurf (Päckchen BL). Bausteine aus der Szenarien-Matrix; Nummern nur als Kommentar. Sie-Form. -->

Für die Schul-IT: Betrieb, Modelle, Quellcode.

> [!NOTE]
> Diese Seite beschreibt die **Software**. Die Einzelheiten stehen in der
> [Dokumentation für den Betrieb](admin/index.md).

<!-- B1 -->
## Selbst gehostet, Modelle und Anbieter jederzeit wechselbar

**Die Schule wählt Modell und Anbieter — und kann beides jederzeit ändern.**

Sie wollen keinen Dienst, der Ihre Schule an einen Anbieter bindet. Modelle und Preise ändern sich
alle paar Monate; was heute das beste Angebot ist, ist es im nächsten Schuljahr nicht mehr.

**1.** Die Plattform läuft auf einem eigenen Server der Schule, als Docker-Compose-Verbund hinter
einem Reverse Proxy mit TLS. Angemeldet wird über das vorhandene Schulkonto (OAuth2/OpenID Connect).

**2.** Assistenten und Einstellungen nennen kein bestimmtes Modell, sondern eine Modellstufe: ein
Standardmodell für den Alltag, ein stärkeres für anspruchsvolle Aufgaben, ein Bildmodell. Welches
Modell welches Anbieters hinter einer Stufe steht, tragen Sie an einer einzigen Stelle ein.
Tauschen Sie es dort aus — etwa ein Modell von IONOS gegen eines von Mistral —, arbeiten alle
Assistenten und Budgets unverändert weiter.

**3.** In der Verwaltung schalten Sie frei, welche Klassenstufe welche Modellstufe nutzen darf.

**Was dahinter geschieht.** Diese eine Stelle ist ein Vermittler zwischen Plattform und Anbietern
(LiteLLM, ein eigener Dienst im selben Verbund). Er spricht viele Anbieter über dieselbe
Schnittstelle an, führt die Zuordnung von Modellstufe zu Modell und setzt die Budgets durch. Für die
gängigen Fälle liegen fertige Konfigurationen bei: ein europäischer Anbieter allein (IONOS,
Mistral), OpenAI, Anthropic oder mehrere gemischt. Löschläufe, der Abgleich mit dem Stundenplan und
der wöchentliche Budgetzuwachs laufen von selbst; eine Statusseite zeigt, ob sie gelaufen sind, und
die Plattform prüft ihre eigene Konfiguration und meldet, was fehlt.

**Die Grenze.** Ein Sonderfall ist das Modell für die Suche in der Bibliothek: Wer es wechselt,
muss alle Bausteine neu einlesen lassen und braucht ein Wartungsfenster. Ein eigenes KI-Modell
liefert die Plattform nicht mit; wer die Hardware dafür hat, bindet es selbst an. Jeder Wechsel
verlangt, die Assistenten danach zu prüfen — Modelle halten Anweisungen verschieden gut. Und
Bildungsplan und Ferienkalender sind bisher auf Baden-Württemberg zugeschnitten.

<!-- B2 „Was der Betrieb an Zeit kostet“ fehlt bewusst: braucht Zahlen aus dem eigenen Betrieb (Beta-Bilanz). -->

<!-- B3 -->
## Offener Quellcode

**Nachprüfbar statt versprochen — und ohne Lizenzkosten.**

Ihre Schule will keine Software einsetzen, deren Arbeitsweise sie nicht prüfen kann — erst recht
nicht, wenn diese Software Daten von Kindern verarbeitet.

**1.** Der Quellcode liegt offen auf [GitHub](https://github.com/jckoester/GGD-KI-Plattform), unter
der Lizenz der Europäischen Union (EUPL 1.2).

**2.** Jede Version nennt im
[Änderungsprotokoll](https://github.com/jckoester/GGD-KI-Plattform/blob/main/CHANGELOG.md), was neu
ist und was nach dem Update zu tun ist.

**3.** Die Dokumentation führt auf drei Wegen hinein: [nutzen](user/index.md),
[betreiben](admin/index.md), [mitentwickeln](dev/index.md).

**Was dahinter geschieht.** Entwickelt wird die Plattform an einer Schule, für den eigenen
Unterricht. Regeln, die halten müssen — etwa dass kein Name den Server verlässt —, sind durch
automatische Tests abgesichert, die bei jeder Änderung laufen.

**Die Grenze.** Hinter der Software steht kein Unternehmen mit Supportvertrag. Wer sie einsetzt,
trägt Betrieb und Verantwortung selbst und braucht jemanden, der einen Linux-Server pflegen kann.
Eine geführte Installation für weitere Schulen ist in Arbeit; bis dahin gelingt die Einrichtung am
besten mit Begleitung.
