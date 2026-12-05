# GGD-KI-Plattform

Eine selbst gehostete KI-Plattform für Schulen: Chat mit großen Sprachmodellen für Schüler:innen und Lehrkräfte, dazu Werkzeuge für Unterrichtsplanung und Schulcurricula. Sie ist datenschutzfreundlich gebaut: Namen und Konten bleiben auf dem Schulserver, externe KI-Anbieter erhalten nur den Gesprächsinhalt und ein Pseudonym.

Entwickelt für ein Gymnasium in Baden-Württemberg (rund 750 Schüler:innen, 75 Lehrkräfte); Erprobung seit 2026, Produktivbetrieb ab Februar 2027.

---

## Funktionsumfang

**Für alle**

- **Chat** mit Streaming, Markdown, Formeln, Diagrammen, Schaltplänen, Funktionsgraphen und Strukturformeln; Dateianhänge (PDF, Bilder, Text)
- **Assistenten** für bestimmte Fächer und Tätigkeiten; der Chat schlägt passende vor
- **Bilder erzeugen** über eigene Bild-Assistenten
- **Werkstatt**: Bilder, Diagramme und Dokumente aufbewahren, bearbeiten und als PDF, Word oder ODT exportieren
- **Bibliothek**: Bildungspläne Baden-Württemberg, Schulcurricula und Bausteine der Fachschaften, die der Chat beim Antworten nutzt
- **Hilfe im Chat**: Fragen zur Bedienung beantwortet der Chat aus der Anwenderhilfe, mit Link zur Stelle

**Für Schüler:innen**

- Fächer als Unterrichtsgruppen mit den Assistenten ihrer Lehrkraft
- **Lernbegleitung statt Lösungen**: Im freien Chat begleitet die KI bei Aufgaben, statt das Ergebnis vorwegzunehmen; Aufgaben gehen dafür automatisch an ein stärkeres Modell
- Warnung vor dem Senden persönlicher Daten (Namen, Wohnorte, E-Mail-Adressen, Telefonnummern)

**Für Lehrkräfte**

- **Unterrichtsplanung**: Jahresplan je Unterrichtsgruppe, Unterrichtseinheiten, Stundenentwürfe, Nachbereitung, Abgleich mit dem Stundenplan (WebUntis); unterstützt durch Planungsassistenten
- **Schulcurricula** der Fachschaften mit Kompetenzen aus dem Bildungsplan, Jahresverlaufspläne, Vernetzung der Fächer
- **Eigene Assistenten** für die eigenen Klassen, mit Vorschau aus Schülersicht
- **Schnittstelle für KI-Programme (MCP)**: Curricula und Bildungspläne lesen, mit Zustimmung auch die eigene Unterrichtsplanung

**Für den Betrieb**

- **Budget** in Euro je Unterrichtswoche, nach Rolle und Jahrgang; automatische Umrechnung nach EZB-Kurs
- **Modellfreigabe** je Gruppe, schulweite Leitplanken und Jugendschutz-Filter
- **Krisenerkennung**: Hinweise auf Hilfsangebote im Chat, Einsicht in gemeldete Gespräche nur durch das Krisenteam, mit erneuter Anmeldung und Protokoll
- **Datenlebenszyklus**: Löschung nach Fristen (Konten nach 90 Tagen ohne Anmeldung, Chats nach 93 Tagen), Widerspruch, Auskunft und Löschen eigener Inhalte, Audit-Log, tägliche Datensicherung
- **Betrieb überwachen**: Zustand der automatischen Läufe, Speicherplatz und Jugendschutz-Filter, Mail bei Problemen
- Anmeldung über das Schulkonto (OAuth2/OIDC), anpassbares Branding

### Geplant

- Begleitung von GFS (gleichwertige Feststellung von Schülerleistungen): Themen planen, Ausarbeitung prüfen
- Verständlichere Anzeige des eigenen Budgets
- Bessere Navigation in der Hilfe

Was sich je Version geändert hat: [CHANGELOG.md](CHANGELOG.md).

---

## Datenschutzprinzip

Pseudonymisierung findet im Backend statt, bevor Daten das Schulnetz verlassen. Aus der schulinternen Nutzer-ID wird per HMAC-SHA256 ein Pseudonym berechnet; ohne den schulgeheimen Schlüssel `SCHOOL_SECRET` lässt es sich nicht zurückrechnen. Der Proxy LiteLLM ist der einzige Dienst, der mit externen KI-Anbietern spricht. Er übermittelt den Gesprächsinhalt, das gewählte Modell und das Pseudonym als technische Nutzer-ID — nie Namen, E-Mail-Adresse, Klasse oder IP-Adresse.

→ Details: [docs/admin/datenschutz-betrieb.md](docs/admin/datenschutz-betrieb.md), [docs/dev/architektur.md](docs/dev/architektur.md)

---

## Dokumentation

| Zielgruppe | Dokument |
|-----------|---------|
| Schüler:innen & Lehrkräfte | [docs/user/](docs/user/README.md) |
| IT-Administration & Betrieb | [docs/admin/](docs/admin/README.md) |
| Entwickler:innen | [docs/dev/](docs/dev/README.md) |

---

## Lizenz

EUPL-1.2 — siehe [LICENSE](LICENSE)
