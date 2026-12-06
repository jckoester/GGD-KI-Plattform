"""Vorbau der Produktseite (Päckchen BL).

Zensical kennt keine Hooks und keine eigenen Plugins. Was die Seite über das Markdown hinaus
braucht, geschieht deshalb hier, vor dem Bau: Das Skript schreibt das Quellverzeichnis
`site/build/docs`, aus dem Zensical baut.

- Produktseiten aus `site/seiten/` an die Wurzel. Entwürfe aus `site/entwuerfe/` nur mit
  `--entwuerfe` (zum Ansehen) — was dort liegt, wird nicht veröffentlicht, auch nicht unter
  einer direkten Adresse. Einen Einstieg veröffentlichen = Datei nach `seiten/` verschieben
  (Plan BL, F5/F6).
- `docs/user`, `docs/admin`, `docs/dev`, `docs/runbooks` unter gleichem Namen — so bleiben die
  42 Querverweise zwischen den Bereichen (`../admin/…`) gültig.
- `README.md` wird `index.md` (Übersicht des Bereichs), Links darauf ebenso.
- `{{plattform}}` → Name der Software aus `mkdocs.yml` — in `docs/user` und `seiten/` überall,
  auch in Code (wie die App: `mitPlattformname` in `frontend/src/lib/help-nav.js`; die
  Zitier-Beispiele in `zitieren.md` stehen in Codeblöcken). In `admin`, `dev`, `runbooks` gar
  nicht: Die App zeigt sie nie, und `dev` erklärt den Platzhalter.
- Marke `<!-- verzeichnis -->` der Hilfe-Übersicht → Verzeichnis aus `hilfe.yaml`, wie in der App.
- Pfade der App: `/help`, `/help/<slug>` → Seite in `user/`; `/help-images/…` → mitkopierte
  Bilder aus `frontend/static/help-images`; `/info/…` → Text ohne Link (Plan BL, F7). Ein
  anderer App-Pfad bricht den Vorbau ab — er wäre auf der Seite tot.
- Navigation als `.nav.yml` (Plugin `awesome-nav`): „Nutzen“ aus `docs/user/hilfe.yaml`,
  „Betreiben“ und „Mitentwickeln“ in der Reihenfolge ihrer `README.md`.

Aufruf von überall: `python site/vorbau.py`. Braucht PyYAML (in der venv der Seite über
Zensical vorhanden, im Backend ohnehin).
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

import yaml

SITE = Path(__file__).resolve().parent
WURZEL = SITE.parent
SEITEN = SITE / "seiten"
ENTWUERFE = SITE / "entwuerfe"
DOCS = WURZEL / "docs"
HILFE_BILDER = WURZEL / "frontend" / "static" / "help-images"
ZIEL = SITE / "build" / "docs"
KONFIG = SITE / "mkdocs.yml"

PLATZHALTER = "{{plattform}}"
BEREICHE = ("user", "admin", "dev", "runbooks")

# Steht über der Übersicht von „Nutzen“: Die Seite siezt, die Hilfe duzt (Plan BL).
HINWEIS_DUZEN = (
    "> [!NOTE]\n"
    "> Das ist die Hilfe, wie sie in der Plattform erscheint. Dort duzt die Plattform alle — "
    "Schüler:innen, Lehrkräfte und Administration.\n"
)

# Links in Code bleiben, wie sie sind: Eine Seite, die einen App-Pfad erklärt, soll ihn zeigen. Erst Codeblöcke (``` oder ~~~, auch eingerückt in Listen), dann Inline-Code.
_CODEBLOCK = re.compile(r"^([ \t]*)(```|~~~).*?^\1\2[ \t]*$", re.MULTILINE | re.DOTALL)
_INLINE_CODE = re.compile(r"(`+)(?:(?!\1).)+?\1", re.DOTALL)
# Ziel eines Markdown-Links oder -Bilds: `](ziel)` bzw. `](ziel "Titel")`.
_LINKZIEL = re.compile(r"\]\(([^)\s]+)((?:\s+\"[^\"]*\")?)\)")
_INFO_LINK = re.compile(r"\[([^\]]+)\]\(/info/[^)]*\)")


class VorbauFehler(Exception):
    pass


def name_der_software(konfig: Path = KONFIG) -> str:
    """`site_name` aus der Konfiguration — die eine Stelle für den Namen.

    Ohne YAML-Parser: `mkdocs.yml` enthält `!!python/…`-Tags, die `yaml.safe_load` ablehnt.
    """
    for zeile in konfig.read_text(encoding="utf-8").splitlines():
        treffer = re.match(r"site_name:\s*(.+?)\s*$", zeile)
        if treffer:
            return treffer.group(1).strip("'\"")
    raise VorbauFehler(f"site_name fehlt in {konfig}")


def ausser_code(text: str, ersetze) -> str:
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
    """Wie die App: überall, auch in Code."""
    return text.replace(PLATZHALTER, name)


FUER = {"teacher": "Lehrkräfte", "admin": "Administration", "review": "Krisenteam"}


def verzeichnis(eintraege: list[dict]) -> str:
    """Inhaltsverzeichnis der Hilfe wie auf `/help` — dort nach Rolle gefiltert, hier alle Seiten
    mit Angabe, für wen sie sind."""
    gruppen: dict[str, list[str]] = {}
    for e in eintraege:
        if e["file"] == "README":
            continue
        zeile = f"- [{e['label']}]({e['file']}.md)"
        if e.get("kurz"):
            zeile += f" — {e['kurz']}"
        if e.get("fuer"):
            zeile += f" *({FUER[e['fuer']]})*"
        gruppen.setdefault(e["gruppe"], []).append(zeile)
    return "\n\n".join(f"### {g}\n\n" + "\n".join(z) for g, z in gruppen.items())


def _relativ(von_datei: str, zu: str) -> str:
    """Pfad von der Seite `von_datei` zur Datei `zu`, beide relativ zur Wurzel der Seite."""
    return os.path.relpath(zu, os.path.dirname(von_datei) or ".").replace(os.sep, "/")


def ziel_umschreiben(ziel: str, datei: str, hilfe_slugs: dict[str, str]) -> str:
    """Ein Linkziel für die Seite umschreiben. `datei`: Pfad der Seite in `build/docs`."""
    pfad, raute, anker = ziel.partition("#")
    if pfad.startswith(("http://", "https://", "mailto:")) or pfad == "":
        return ziel
    if pfad.startswith("/help-images/"):
        return _relativ(datei, pfad.lstrip("/"))
    if pfad == "/help" or pfad.startswith("/help/"):
        slug = pfad.removeprefix("/help").strip("/")
        if slug not in hilfe_slugs:
            raise VorbauFehler(f"{datei}: unbekannte Hilfeseite {pfad}")
        neu = _relativ(datei, f"user/{hilfe_slugs[slug]}.md")
    elif pfad.startswith("/"):
        raise VorbauFehler(f"{datei}: App-Pfad {pfad} gibt es auf der Seite nicht — im Vorbau ergänzen")
    else:
        neu = pfad
    if neu == "README.md" or neu.endswith("/README.md"):
        neu = neu[: -len("README.md")] + "index.md"
    return neu + raute + anker


def links_umschreiben(text: str, datei: str, hilfe_slugs: dict[str, str]) -> str:
    def teil(t: str) -> str:
        t = _INFO_LINK.sub(r"\1", t)
        return _LINKZIEL.sub(
            lambda m: f"]({ziel_umschreiben(m.group(1), datei, hilfe_slugs)}{m.group(2)})", t
        )

    return ausser_code(text, teil)


def hilfe_eintraege() -> list[dict]:
    return yaml.safe_load((DOCS / "user" / "hilfe.yaml").read_text(encoding="utf-8"))


def seitenname(datei: str) -> str:
    """Dateiname in `build/docs`: README.md → index.md."""
    return "index.md" if datei == "README.md" else datei


def nav_nutzen(eintraege: list[dict]) -> dict:
    """Navigation „Nutzen“ aus `hilfe.yaml`: Gruppen als Abschnitte, Reihenfolge wie dort.

    Die Übersicht (`README`) steht als Startseite des Bereichs vorn, nicht in einer Gruppe.
    """
    gruppen: dict[str, list] = {}
    for e in eintraege:
        if e["file"] == "README":
            continue
        gruppen.setdefault(e["gruppe"], []).append({e["label"]: seitenname(e["file"] + ".md")})
    return {"nav": ["index.md", *({g: seiten} for g, seiten in gruppen.items())]}


def nav_nach_readme(verzeichnis: Path) -> dict:
    """Reihenfolge der Seiten nach ihrem ersten Link in `README.md`, der Rest alphabetisch."""
    dateien = sorted(p.name for p in verzeichnis.glob("*.md") if p.name != "README.md")
    readme = verzeichnis / "README.md"
    reihenfolge: list[str] = []
    if readme.exists():
        for m in re.finditer(r"\]\(([a-z0-9-]+\.md)", readme.read_text(encoding="utf-8")):
            if m.group(1) in dateien and m.group(1) not in reihenfolge:
                reihenfolge.append(m.group(1))
    reihenfolge += [d for d in dateien if d not in reihenfolge]
    return {"nav": (["index.md"] if readme.exists() else []) + reihenfolge}


# Die vier Einstiege der Matrix in ihrer Reihenfolge. In der Navigation steht, wer als Seite da ist.
EINSTIEGE = (
    ("Lernen", "lernen.md"),
    ("Unterrichten", "unterrichten.md"),
    ("Verantworten", "verantworten.md"),
    ("Betreiben", "betreiben.md"),
)

# Die Doku als ein Reiter. Ihre Abschnitte heißen nicht „Nutzen/Betreiben“: „Betreiben“ ist schon
# ein Einstieg.
NAV_DOKU = {
    "Dokumentation": [
        {"Hilfe": "user"},
        {"Betrieb": ["admin", {"Runbooks": "runbooks"}]},
        {"Entwicklung": "dev"},
    ]
}


def nav_wurzel(ziel: Path) -> dict:
    einstiege = [{titel: datei} for titel, datei in EINSTIEGE if (ziel / datei).exists()]
    return {"nav": ["index.md", *einstiege, NAV_DOKU]}


def _schreibe_nav(verzeichnis: Path, nav: dict) -> None:
    (verzeichnis / ".nav.yml").write_text(
        yaml.safe_dump(nav, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def vorbau(ziel: Path = ZIEL, entwuerfe: bool = False) -> int:
    name = name_der_software()
    eintraege = hilfe_eintraege()
    hilfe_slugs = {e["slug"]: seitenname(e["file"] + ".md").removesuffix(".md") for e in eintraege}

    if ziel.exists():
        shutil.rmtree(ziel)
    shutil.copytree(SEITEN, ziel)
    if entwuerfe:
        shutil.copytree(ENTWUERFE, ziel, dirs_exist_ok=True)
    if HILFE_BILDER.exists():
        shutil.copytree(HILFE_BILDER, ziel / "help-images", ignore=shutil.ignore_patterns("*.md"))

    anzahl = 0
    for bereich in BEREICHE:
        for quelle in sorted((DOCS / bereich).glob("*.md")):
            datei = f"{bereich}/{seitenname(quelle.name)}"
            text = quelle.read_text(encoding="utf-8")
            if bereich == "user":
                text = platzhalter_ersetzen(text, name)
            if datei == "user/index.md":
                text = _nach_ueberschrift(text, HINWEIS_DUZEN)
                text = text.replace("<!-- verzeichnis -->", verzeichnis(eintraege))
            text = links_umschreiben(text, datei, hilfe_slugs)
            (ziel / datei).parent.mkdir(parents=True, exist_ok=True)
            (ziel / datei).write_text(text, encoding="utf-8")
            anzahl += 1

    for datei in ziel.glob("*.md"):
        datei.write_text(platzhalter_ersetzen(datei.read_text(encoding="utf-8"), name), encoding="utf-8")
        anzahl += 1

    _schreibe_nav(ziel, nav_wurzel(ziel))
    _schreibe_nav(ziel / "user", nav_nutzen(eintraege))
    for bereich in ("admin", "dev", "runbooks"):
        _schreibe_nav(ziel / bereich, nav_nach_readme(DOCS / bereich))
    return anzahl


def _nach_ueberschrift(text: str, einschub: str) -> str:
    """`einschub` als eigenen Absatz nach der ersten `#`-Überschrift."""
    m = re.search(r"^# .*\n", text, re.MULTILINE)
    if not m:
        return einschub + "\n" + text
    return text[: m.end()] + "\n" + einschub + text[m.end():]


if __name__ == "__main__":
    try:
        n = vorbau(entwuerfe="--entwuerfe" in sys.argv[1:])
    except VorbauFehler as fehler:
        sys.exit(f"Vorbau abgebrochen: {fehler}")
    print(f"Vorbau: {n} Seiten nach {ZIEL.relative_to(WURZEL)}", file=sys.stderr)
