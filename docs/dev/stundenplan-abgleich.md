# Stundenplan-Abgleich in Lehrkraft-Hand

Der Abgleich gleicht die Jahresplanung mit dem Stundenplan ab (WebUntis, siehe
[admin/stundenplan-integration.md](../admin/stundenplan-integration.md)). Seit 0.93.0 trennt er
**Fakt** und **Folge**: Den Fakt aus dem Stundenplan schreibt er selbst (Kategorie, Verlegung).
Was daraus folgt — Inhalte umplanen, Termin anlegen — entscheidet die Lehrkraft. Die Plattform
meldet niemandem außerhalb der Planung etwas.

Plan: `Plaene/Stundenplan-Abgleich-Lehrkraft-Plan.md` (Päckchen F), Schritte 1 bis 7.

## Die Bausteine

| Baustein | Aufgabe |
|---|---|
| `app/calendar/sync.py` | `plan_sync` rechnet den Abgleich (ohne Schreiben), `apply_sync` schreibt. Die Verlegung bündelt Ursprung und Ziel zu einem Vorgang. |
| `app/calendar/groups.py` | `match_groups` ordnet Lerngruppen den Gruppen zu. Eine gespeicherte Zuordnung gilt vor dem Raten. |
| `app/calendar/router.py` | `POST /calendar/sync` (Handabgleich, liefert das Ergebnis für die Übersicht), `PUT`/`DELETE /calendar/group-mapping`, `/calendar/week-patterns` |
| `app/planning/ausfall.py` | Reine Regeln: `plane_ausfall`, `plane_ruecknahme`, `setze_kategorie`, `hat_inhalt`. Dazu die Datenbankfunktionen `wende_ausfall_an`, `nimm_ausfall_zurueck`. |
| `app/planning/umplanung.py` | Ein Dienst für Oberfläche und MCP: Ausfall eintragen und zurücknehmen; Stoff einer zurückgenommenen Verlegung zurückschieben (`POST /planning/slots/{id}/inhalt-zurueckschieben`) oder stehen lassen (`…/ruecknahme-geprueft`). Vor jeder Änderung ein Snapshot. Verlegungen und zusätzliche Termine kommen nur aus dem Abgleich (seit 0.93). |
| `app/planning/hinweise.py` | `stundenplan_hinweise(slots)`: die offenen Folgen aus den Daten, ohne eigene Tabelle |
| `app/mcp/planung.py`, `planung_schreiben.py` | `abgleich_lesen` (lesend); Ausfall schreibend, über `umplanung` |

## Regeln

**Fakt** (`source = 'import'`, aus dem Stundenplan):
- Ausfall und Vertretung setzen die Kategorie und das Kennzeichen „Anpassung nötig“.
- Eine Verlegung setzt den Ursprung auf `verlegt` mit `verlegt_auf_slot_id` (Migration 0126). Fehlt
  der Zieltermin, wird er leer angelegt.
- Eine Rücknahme einer früheren Meldung setzt `anpassung_noetig` auf wahr, wenn am Termin Inhalt steht.
- Der Abgleich ändert nie einen Slot mit `pinned` oder mit Hand gesetzter Kategorie, keinen Inhalt
  und nur leere oder selbst markierte Notizen.

**Von Hand** (`source = 'manual'`): Der Abgleich ändert sie nicht. Eine spätere Meldung wird nur als
Hinweis sichtbar (Entscheidung „nur melden“, 16.12.2026).

## Hinweisliste

`stundenplan_hinweise` liest nur Slots mit `source = 'import'` und leitet daraus vier Arten ab:

| Art | Bedingung | Oberfläche |
|---|---|---|
| `ausfall_offen` | Ausfall, Anpassung nötig, Inhalt am Termin | Knopf „Inhalte klären (Assistent)“ |
| `verlegung_offen` | Ursprung `verlegt` aus dem Import mit Inhalt, Ziel leer, nicht ausgefallen und nicht `verlegung_geprueft` | Zeile mit „Inhalte verschieben“, „Inhalte anpassen (Assistent)“, „Geprüft, passt so“ |
| `verlegung_ohne_ziel` | Ursprung `verlegt`, Ziel fehlt in der Planung | nur Text |
| `zurueckgenommen` | Unterricht, Anpassung nötig, Inhalt am Termin | Knopf „Geprüft“ (setzt `anpassung_noetig` zurück) |
| `verlegung_zurueckgenommen` | Ziel einer zurückgenommenen Verlegung mit Inhalt (`zurueckgenommen_von_slot_id`, jede Herkunft) | „Inhalte zurückschieben“ (nur wenn der Ursprung wieder stattfindet und leer ist), Assistent, „Geprüft, bleibt hier“ (nur Musterslot) |

Die Liste hat keine Tabelle: Sie verschwindet, sobald die Lehrkraft den Termin ändert. Sie liest nur
gespeicherte Termine; das Laden des Planers löst keine Abfrage beim Stundenplan aus.

**Rücknahme einer Verlegung.** `apply_sync` leert `verlegt_auf_slot_id` am Ursprung und setzt
`verlegung_geprueft` zurück. Das alte Ziel: leer, `source='import'` und von keinem Termin mehr
referenziert → gelöscht; leerer Musterslot → bleibt; mit Inhalt → `anpassung_noetig = true` und
`zurueckgenommen_von_slot_id` = Ursprung (Migration 0128). Die Herkunft bleibt unverändert; an ihr
entscheidet der Hinweis, ob „Geprüft, bleibt hier“ sinnvoll ist. Verlegt der Stundenplan erneut auf
denselben Termin, wird `zurueckgenommen_von_slot_id` geleert.

⚠️ **Zurückschieben und „Rückgängig“.** `verlegung_zurueckschieben` löscht ein leeres Import-Ziel.
`restore_snapshot` überspringt gelöschte Termine und setzte den Ursprung auf den leeren Stand davor —
der Stoff wäre weg. Deshalb nimmt die Funktion beide Termine aus dem Snapshot dieses Schritts.

Endpunkt: `GET /planning/groups/{group_id}/stundenplan-hinweise` (nur Gruppenlehrkräfte,
`require_group_teacher`).

## Zuordnung Lerngruppe → Gruppe

Tabelle `calendar_group_mapping` (Migration 0127): `pseudonym`, `lerngruppen_kennung`, `group_id`,
eindeutig je Pseudonym und Kennung. Die Lehrkraft setzt sie im Wochenmuster („Zuordnung wählen“),
`PUT /calendar/group-mapping`; `DELETE /calendar/group-mapping?lerngruppe=` hebt sie auf. Eine
Zuordnung gilt nur für eine eigene Gruppe mit passendem Fach, sonst `404`. `match_groups` wendet
gespeicherte Zuordnungen zuerst an; jede Gruppe höchstens einmal.

Datenschutz: Die Spalte `pseudonym` steht in `pseudonymspalten.py`, die Tabelle wird bei der
Kontolöschung entfernt, `test_doku_deckt_wirklichkeit.py` und die Betriebsdoku führen sie.

## Umplanung

Oberfläche: Ausfall `POST /planning/absences` (Rücknahme `DELETE /planning/absences`). Verlegungen und
zusätzliche Stunden entstehen nur aus dem Import; von Hand gibt es sie nicht mehr (Entscheidung 18.12.).
Der Hinweis „Verlegung offen“ trägt seine Knöpfe in der Zeile (`StundenplanHinweise.svelte`). MCP: `ausfall_eintragen`,
`ausfall_zuruecknehmen`; jede Änderung legt einen Snapshot mit Herkunft `mcp` an, `rueckgaengig` nimmt sie zurück.

Gruppenbezug: Ein Werkzeug arbeitet nur in der angegebenen Gruppe. Die Verlegung bewegt über MCP den
Inhalt nicht; dafür bleibt `plan_umbauen` zuständig.

## Tests

- Unit: `tests/unit/test_calendar_sync.py`, `test_calendar_groups.py`, `test_stundenplan_hinweise.py`,
  `test_mcp_nur_lesend.py` (Wächter über Schreib- und Lesewerkzeuge)
- Integration: `tests/integration/test_umplanung.py`, `test_calendar_group_mapping.py`,
  `test_mcp_planung.py` (Ausfall mit Rückgängig, `abgleich_lesen`)
- Frontend: `stundenplan_abgleich.test.js`, `mein_tag.test.js`

## Bekannte Grenzen (Stand 0.93.0)

- **Quittieren einer Verlegung** setzt `lesson_slots.verlegung_geprueft` (Migration 0128, Feld in `SlotUpdate`). Das ist eine eigene Entscheidung der Lehrkraft; `anpassung_noetig` taugt dafür nicht, weil der Abgleich es bei Verlegungen selbst auf „nein“ setzt. Von Hand eingetragene Verlegungen stehen nicht in der Hinweisliste (`source = 'manual'`).
- **Inhalte wandern über zwei Wege.** Der Knopf „Inhalte verschieben“ in der Hinweiszeile ruft
  `POST /planning/slots/{id}/inhalt-verschieben` auf; dahinter steht die Operation `move_content` (Snapshot,
  Undo, Anpassungsbedarf am Ursprung wird abgeräumt). Der Assistent bleibt daneben für Fälle, in denen der
  Stoff umgebaut werden soll.
- **Zurücknahme eines von Hand eingetragenen Ausfalls** lässt `source = 'manual'` am Slot stehen; der
  Abgleich meldet danach nur noch. Offen, nicht entschieden.
- **`zurueckgenommen`** liest `anpassung_noetig` an Unterrichtsslots. Andere Abläufe (Verschieben,
  Umhängen) setzen das Kennzeichen ebenfalls; eine Hinweis-Art mit eigener Markierung bräuchte eine
  Migration.
- Der Lauf um 05:30 kann eine bestehende Verlegung beim nächsten Lauf neu schreiben. Nicht geändert.
