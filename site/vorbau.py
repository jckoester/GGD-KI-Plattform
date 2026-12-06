"""Vorbau der Produktseite (Päckchen BL).

Zensical kennt keine Hooks und keine eigenen Plugins. Was die Seite über das Markdown hinaus
braucht, geschieht deshalb hier, vor dem Bau: Das Skript schreibt das Quellverzeichnis
`site/build/docs`, aus dem Zensical baut.

Schritt 1 (Gerüst): Produktseiten aus `site/seiten/` übernehmen, Platzhalter `{{plattform}}`
ersetzen. Die Doku aus `docs/` kommt in Schritt 2 dazu.

Aufruf von überall: `python site/vorbau.py`. Nur Standardbibliothek.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
SEITEN = SITE / "seiten"
ZIEL = SITE / "build" / "docs"
KONFIG = SITE / "mkdocs.yml"

PLATZHALTER = "{{plattform}}"

# Code bleibt, wie er ist: Eine Seite, die den Platzhalter erklärt, soll ihn auch zeigen.
# Erst Codeblöcke (``` oder ~~~), dann Inline-Code.
_CODEBLOCK = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
_INLINE_CODE = re.compile(r"(`+)(?:(?!\1).)+?\1", re.DOTALL)


def name_der_software(konfig: Path = KONFIG) -> str:
    """`site_name` aus der Konfiguration — die eine Stelle für den Namen.

    Bewusst ohne YAML-Parser: `mkdocs.yml` enthält `!!python/…`-Tags, die `yaml.safe_load`
    ablehnt, und der Vorbau soll ohne Zusatzpakete laufen.
    """
    for zeile in konfig.read_text(encoding="utf-8").splitlines():
        treffer = re.match(r"site_name:\s*(.+?)\s*$", zeile)
        if treffer:
            return treffer.group(1).strip("'\"")
    raise SystemExit(f"site_name fehlt in {konfig}")


def _ausser_code(text: str, ersetze) -> str:
    """Wendet `ersetze` nur auf die Teile von `text` an, die kein Code sind."""

    def inline(teil: str) -> str:
        stuecke, pos = [], 0
        for m in _INLINE_CODE.finditer(teil):
            stuecke += [ersetze(teil[pos:m.start()]), m.group(0)]
            pos = m.end()
        stuecke.append(ersetze(teil[pos:]))
        return "".join(stuecke)

    stuecke, pos = [], 0
    for m in _CODEBLOCK.finditer(text):
        stuecke += [inline(text[pos:m.start()]), m.group(0)]
        pos = m.end()
    stuecke.append(inline(text[pos:]))
    return "".join(stuecke)


def platzhalter_ersetzen(text: str, name: str) -> str:
    return _ausser_code(text, lambda t: t.replace(PLATZHALTER, name))


def vorbau(ziel: Path = ZIEL) -> int:
    name = name_der_software()
    if ziel.exists():
        shutil.rmtree(ziel)
    shutil.copytree(SEITEN, ziel)
    anzahl = 0
    for datei in ziel.rglob("*.md"):
        datei.write_text(platzhalter_ersetzen(datei.read_text(encoding="utf-8"), name), encoding="utf-8")
        anzahl += 1
    return anzahl


if __name__ == "__main__":
    n = vorbau()
    print(f"Vorbau: {n} Seiten nach {ZIEL.relative_to(SITE.parent)}", file=sys.stderr)
