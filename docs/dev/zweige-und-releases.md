# Zweige und Releases

Entschieden am 10.12.2026. `betrieb` besteht seit 15.12.2026; bis zum Produktivstart
(01.02.2027) gehen von dort nur Fixes auf Prod, neue Minor-Versionen von `main` erst danach.

## Überblick

| Zweig | Zweck | Tags |
|---|---|---|
| `main` | Entwicklung auf 1.0 hin: Päckchen, neue Funktionen, Umbauten | Minor-Releases (`0.N.0`), wenn ein Stand in die Schule soll |
| `betrieb` | der Stand, der in der Schule läuft, plus Fixes | Patch-Releases (`0.N.x`) |
| Arbeitszweige | große Umbauten (etwa das Aufräumen vor 1.0, der eigene Datenbankbenutzer), kurzlebig | keine |

Produktion rollt **Tags** aus, nie einen Zweig ([Updates & Wartung](../admin/updates-und-wartung.md)).
Daran ändert sich nichts — neu ist nur, woher ein Patch-Tag kommt.

## Warum kein langer Zweig für 1.0

Der naheliegende Schnitt — 1.0 auf einem eigenen Zweig, auf `main` nur Fixes — hat drei Nachteile:

- **Konflikte.** Das Aufräumen vor 1.0 (Code-Review, Modularisierung) verschiebt Dateien und
  Strukturen. Jeder Fix auf `main` müsste monatelang in den umgebauten Zweig nachgezogen werden,
  am Ende stünde ein großer Merge zurück.
- **Funktionen, die vorher in die Schule müssen.** Der Schuljahreswechsel muss vor den
  Sommerferien laufen. Er gehört auf die Linie, die ausgerollt wird.
- **Migrationen.** Die Kette ist linear. Bekommen zwei Zweige über Monate eigene Migrationen,
  hat Alembic am Ende zwei Köpfe.

Deshalb bleibt `main` die Linie, auf der entwickelt wird, und der Betrieb bekommt den
Seitenzweig.

## Abläufe

### Einen Fix ausliefern

1. `git checkout betrieb`, Fix bauen, `scripts/test.sh` (mit Integrationstests), CHANGELOG-Eintrag
   unter der Patch-Version.
2. Tag `0.N.x` auf `betrieb`, mit Tags pushen.
3. **Sofort nach `main` mergen:** `git checkout main && git merge betrieb`. Kein Cherry-Pick —
   der Merge sorgt dafür, dass kein Fix verloren geht. Konflikte im CHANGELOG: beide Einträge
   behalten.

### Eine neue Minor-Version ausrollen

1. Auf `main` wie bisher vorbereiten und taggen (`0.N.0`).
2. `betrieb` auf diesen Tag vorziehen: `git checkout betrieb && git merge --ff-only 0.N.0`.
   Schlägt das fehl, liegt auf `betrieb` ein Fix, der noch nicht nach `main` gemergt ist —
   erst das nachholen, dann neu taggen.

### Arbeitszweig für einen großen Umbau

Von `main` abzweigen, regelmäßig `main` hereinmergen, nach Abschluss zurück nach `main`. Die CI
prüft jeden Zweig (`.github/workflows/tests.yml`, `branches: ["**"]`). Kleine Päckchen brauchen
keinen eigenen Zweig.

## Migrationen

**Auf `betrieb` keine Migration.** Ein Fix, der das Schema ändern muss, ist die Ausnahme:

1. Migration auf `betrieb` mit dem letzten Kopf von `betrieb` als `down_revision`.
2. Nach dem Merge hat `main` zwei Köpfe — `alembic merge heads -m "betrieb 0.N.x"` auf `main`,
   danach muss `alembic heads` genau eine Zeile zeigen.
3. `alembic check` (Teil von `scripts/test.sh`) vor dem Push.

## Neuigkeiten und Produktseite

- Eine Neuigkeit zu einem Fix trägt das Datum des Patch-Releases ([Neuigkeiten](neuigkeiten.md)).
- `.github/workflows/pages.yml` veröffentlicht bei **jedem** Release-Tag, auch auf `betrieb`.
  Das stimmt, solange der Patch der zuletzt ausgerollte Stand ist. Wer auf `main` Vorab-Tags
  einführt, prüft vorher, ob sie dem Tag-Muster des Workflows entsprechen.

## Einführung

Am 15.12.2026 aus dem Zweig `hotfixes-vor-1.0` (abgezweigt nach 0.88.7) umbenannt; erstes
Release darauf ist 0.88.8.

## Bewusst nicht

- **Kein Wartungszweig je Minor-Version** — `betrieb` wandert mit jedem Minor-Release mit.
- **Kein Cherry-Pick** von Fixes.
- **Keine Hotfix-Zweige** wie `hotfix-0.58.1` mehr; ihre Rolle übernimmt `betrieb`.
