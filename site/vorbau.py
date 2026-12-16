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
- Hinweiskästen (`> [!NOTE]` usw.) bekommen den deutschen Titel der App (`HINWEIS_ARTEN` in
  `frontend/src/lib/markdown.js`) — nur in der Kopie; in `docs/` steht nie ein Titel hinter der Marke.
- Marke `<!-- verzeichnis -->` der Hilfe-Übersicht → Verzeichnis aus `hilfe.yaml`, wie in der App.
- Pfade der App: `/help`, `/help/<slug>` → Seite in `user/`; `/help-images/…` → mitkopierte
  Bilder aus `frontend/static/help-images`; `/info/…` → Text ohne Link (Plan BL, F7). Ein
  anderer App-Pfad bricht den Vorbau ab — er wäre auf der Seite tot.
- Mermaid-Diagramme → SVG beim Bau (`diagramme.mjs`, Pele aus dem Frontend). Auf der Seite gibt
  es kein Mermaid-JavaScript: Das Theme lüde es sonst von unpkg.com.
- KaTeX aus `frontend/node_modules/katex/dist` nach `assets/katex` — dieselbe Fassung wie die App,
  ausgeliefert von der Seite selbst, nicht von einem CDN.
- Navigation als `.nav.yml` (Plugin `awesome-nav`): „Hilfe“ aus `docs/user/hilfe.yaml`,
  „Betrieb“ und „Mitentwickeln“ aus ihrer `README.md` — deren `###`-Überschriften werden Abschnitte.

Aufruf von überall: `python site/vorbau.py`. Braucht PyYAML (in der venv der Seite über
Zensical vorhanden, im Backend ohnehin).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

SITE = Path(__file__).resolve().parent
WURZEL = SITE.parent
SEITEN = SITE / "seiten"
ENTWUERFE = SITE / "entwuerfe"
DOCS = WURZEL / "docs"
HILFE_BILDER = WURZEL / "frontend" / "static" / "help-images"
KATEX = WURZEL / "frontend" / "node_modules" / "katex" / "dist"
PELE = WURZEL / "frontend" / "node_modules" / "pele"
# Was die Seite von KaTeX braucht (`mkdocs.yml`, `extra_javascript`/`extra_css`).
KATEX_DATEIEN = ("katex.min.js", "katex.min.css", "contrib/mhchem.min.js", "fonts")
ZIEL = SITE / "build" / "docs"
KONFIG = SITE / "mkdocs.yml"

PLATZHALTER = "{{plattform}}"
BEREICHE = ("user", "admin", "dev", "runbooks")

# Titel der Hinweiskästen wie in der App (`HINWEIS_ARTEN` in `frontend/src/lib/markdown.js`; ein Test
# vergleicht). Ohne sie zeigte die Seite „Note“, „Important“ … — Python-Markdown übersetzt nicht.
HINWEIS_TITEL = {
    "NOTE": "Hinweis",
    "TIP": "Tipp",
    "IMPORTANT": "Wichtig",
    "WARNING": "Achtung",
    "CAUTION": "Vorsicht",
}
_HINWEIS_MARKE = re.compile(r"^([ \t]*(?:>[ \t]*)+)\[!(" + "|".join(HINWEIS_TITEL) + r")\][ \t]*$", re.MULTILINE)

# Steht über der Übersicht von „Nutzen“: Die Seite siezt, die Hilfe duzt (Plan BL).
HINWEIS_DUZEN = (
    "> [!NOTE]\n"
    "> Das ist die Hilfe, wie sie in der Plattform erscheint. Dort duzt die Plattform alle — "
    "Schüler:innen, Lehrkräfte und Administration.\n"
)

# Links in Code bleiben, wie sie sind: Eine Seite, die einen App-Pfad erklärt, soll ihn zeigen.
# Erst Codeblöcke (`codebloecke`), dann Inline-Code.
_ZAUN = re.compile(r"^([ \t]*)(`{3,}|~{3,})(.*)$")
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


def codebloecke(text: str) -> list[tuple[int, int, str, str]]:
    """Codeblöcke mit Zaun: `(anfang, ende, zaun, info)`, Offsets in `text`.

    Ein Block endet erst an einem Zaun aus demselben Zeichen und mindestens gleicher Länge —
    ein ```` ```` ````-Block mit einem ```` ```mermaid ```` darin ist *ein* Block (Beispiel in Code),
    kein Diagramm. Ein Backtick-Zaun mit Backtick in der Info ist keiner (CommonMark). Ohne
    schließenden Zaun reicht der Block bis zum Ende.
    """
    bloecke, offen, pos = [], None, 0
    for zeile in text.splitlines(keepends=True):
        m = _ZAUN.match(zeile.rstrip("\n"))
        if offen is None:
            if m and not (m.group(2)[0] == "`" and "`" in m.group(3)):
                offen = (pos, m.group(2), m.group(3).strip())
        elif m and m.group(2)[0] == offen[1][0] and len(m.group(2)) >= len(offen[1]) and not m.group(3).strip():
            bloecke.append((offen[0], pos + len(zeile), offen[1], offen[2]))
            offen = None
        pos += len(zeile)
    if offen is not None:
        bloecke.append((offen[0], len(text), offen[1], offen[2]))
    return bloecke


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
    for anfang, ende, _, _ in codebloecke(text):
        stuecke += [inline(text[pos:anfang]), text[anfang:ende]]
        pos = ende
    stuecke.append(inline(text[pos:]))
    return "".join(stuecke)


def diagramme_finden(text: str) -> list[tuple[int, int, str]]:
    """Mermaid-Diagramme: `(anfang, ende, quelle)` je ```` ```mermaid ````-Block auf oberster Ebene."""
    funde = []
    for anfang, ende, zaun, info in codebloecke(text):
        if zaun[0] == "`" and info == "mermaid":
            zeilen = text[anfang:ende].splitlines()
            einzug = len(zeilen[0]) - len(zeilen[0].lstrip())
            schluss = -1 if _ZAUN.match(zeilen[-1]) and len(zeilen) > 1 else None
            quelle = "\n".join(z[einzug:] for z in zeilen[1:schluss])
            funde.append((anfang, ende, quelle))
    return funde


def diagramme_rendern(quellen: list[str]) -> list[str]:
    """SVG je Quelle über `diagramme.mjs` (Pele aus dem Frontend), ein Node-Aufruf für alle."""
    if not quellen:
        return []
    if not shutil.which("node"):
        raise VorbauFehler("node fehlt — für Diagramme gebraucht (Pele aus frontend/node_modules)")
    if not PELE.exists():
        raise VorbauFehler(f"Pele fehlt unter {PELE.relative_to(WURZEL)} — einmalig: cd frontend && npm ci")
    lauf = subprocess.run(
        ["node", str(SITE / "diagramme.mjs")], input=json.dumps(quellen), capture_output=True, text=True
    )
    if lauf.returncode:
        raise VorbauFehler(f"diagramme.mjs: {lauf.stderr.strip()}")
    ergebnisse = json.loads(lauf.stdout)
    fehler = [f"Diagramm {i + 1}: {e['fehler']}" for i, e in enumerate(ergebnisse) if "fehler" in e]
    if fehler:
        raise VorbauFehler("; ".join(fehler))
    return [e["svg"] for e in ergebnisse]


def diagramme_ersetzen(texte: dict[str, str]) -> dict[str, str]:
    """Jedes Mermaid-Diagramm in `texte` durch sein SVG (eine Zeile, in `<figure class="diagramm">`)."""
    funde = {datei: diagramme_finden(text) for datei, text in texte.items()}
    svgs = iter(diagramme_rendern([q for liste in funde.values() for _, _, q in liste]))
    neu = dict(texte)
    for datei, liste in funde.items():
        ersatz = [(anfang, ende, " ".join(next(svgs).split())) for anfang, ende, _ in liste]
        text = texte[datei]
        for anfang, ende, svg in reversed(ersatz):
            # Einrückung des Codeblocks übernehmen — sonst fiele ein Diagramm in einer Liste aus ihr heraus.
            zeile = text[anfang:text.find("\n", anfang)]
            einzug = zeile[: len(zeile) - len(zeile.lstrip())]
            text = text[:anfang] + f'{einzug}<figure class="diagramm" markdown="0">{svg}</figure>\n' + text[ende:]
        neu[datei] = text
    return neu


def hinweise_betiteln(text: str) -> str:
    """`> [!NOTE]` → `> [!NOTE] Hinweis` usw., außerhalb von Code."""
    return ausser_code(
        text, lambda t: _HINWEIS_MARKE.sub(lambda m: f"{m.group(1)}[!{m.group(2)}] {HINWEIS_TITEL[m.group(2)]}", t)
    )


def platzhalter_ersetzen(text: str, name: str) -> str:
    """Wie die App: überall, auch in Code."""
    return text.replace(PLATZHALTER, name)


# Symbole der Oberfläche (`{{symbol:voll}}`, Hilfe-Durchsicht D, Schritt 7). Eine Quelle: die Liste
# der App (`frontend/src/lib/hilfe_symbole.js`), Wort und SVG werden dort gelesen. Farben fest (Flexoki
# 600/400 wie die Tokens der App) — die Seite kennt die Tailwind-Klassen der App nicht.
SYMBOLE_JS = SITE.parent / "frontend" / "src" / "lib" / "hilfe_symbole.js"
SYMBOL_FARBE = {"voll": "#66800B", "teil": "#DA702C", "bereich": "#205EA6", "fehlt": "#AF3029"}
_SYMBOL = re.compile(r"\{\{symbol:([a-z]+)\}\}")


def symbole_lesen(quelle: Path = SYMBOLE_JS) -> dict[str, tuple[str, str]]:
    """Name → (Wort, SVG-Inhalt) aus der Liste der App."""
    text = quelle.read_text(encoding="utf-8")
    eintraege = re.findall(
        r"^    (\w+): \{\n        wort: '([^']+)',\n        farbe: '[^']*',\n        svg: _svg\('([^']*)'\)",
        text, re.MULTILINE,
    )
    return {name: (wort, svg) for name, wort, svg in eintraege}


def symbole_ersetzen(text: str, symbole: dict[str, tuple[str, str]]) -> str:
    """`{{symbol:name}}` → kleines Inline-SVG mit Wort für Bildschirmleser, außerhalb von Code."""
    def eines(m: re.Match) -> str:
        if m.group(1) not in symbole:
            return m.group(0)
        wort, svg = symbole[m.group(1)]
        farbe = SYMBOL_FARBE.get(m.group(1), "currentColor")
        return (
            f'<span role="img" aria-label="{wort}" title="{wort}" style="color:{farbe};vertical-align:-0.15em">'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            f'aria-hidden="true">{svg}</svg></span>'
        )
    return ausser_code(text, lambda t: _SYMBOL.sub(eines, t))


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


def _readme_gliederung(verzeichnis: Path) -> tuple[list[str], dict[str, list[str]]]:
    """Seiten des Verzeichnisses in der Ordnung ihrer `README.md`: je `###`-Überschrift eine Gruppe.

    Steht eine Seite in einer Gruppe, gehört sie dorthin — auch wenn die README sie vorher schon
    verlinkt (etwa im „Quick Start“); bei mehreren Gruppen zählt die erste. Seiten, die nur außerhalb
    einer Gruppe verlinkt sind, stehen einzeln vor den Gruppen."""
    dateien = {p.name for p in verzeichnis.glob("*.md") if p.name != "README.md"}
    readme = verzeichnis / "README.md"
    if not readme.exists():
        return [], {}
    links: list[tuple[str | None, str]] = []
    gruppe = None
    for zeile in readme.read_text(encoding="utf-8").splitlines():
        kopf = re.match(r"^### +(.+?)\s*$", zeile)
        if kopf:
            gruppe = kopf.group(1)
            continue
        links += [(gruppe, m.group(1)) for m in re.finditer(r"\]\(([a-z0-9-]+\.md)", zeile) if m.group(1) in dateien]
    gruppen: dict[str, list[str]] = {}
    eingeordnet: set[str] = set()
    for g, datei in links:
        if g and datei not in eingeordnet:
            gruppen.setdefault(g, []).append(datei)
            eingeordnet.add(datei)
    einzeln = list(dict.fromkeys(d for g, d in links if d not in eingeordnet))
    return einzeln, gruppen


def nicht_eingeordnet(verzeichnis: Path) -> list[str]:
    """Seiten, die in keiner Gruppe der `README.md` stehen (sie landeten am Ende der Navigation)."""
    _, gruppen = _readme_gliederung(verzeichnis)
    eingeordnet = {d for liste in gruppen.values() for d in liste}
    return sorted(p.name for p in verzeichnis.glob("*.md") if p.name != "README.md" and p.name not in eingeordnet)


def nav_nach_readme(verzeichnis: Path) -> dict:
    """Navigation eines Bereichs aus seiner `README.md`: die Zwischenüberschriften (`###`) des
    Inhaltsverzeichnisses werden Abschnitte, Seiten ohne Gruppe stehen davor, Seiten ohne Link
    alphabetisch am Ende."""
    einzeln, gruppen = _readme_gliederung(verzeichnis)
    verlinkt = set(einzeln) | {d for liste in gruppen.values() for d in liste}
    rest = sorted(p.name for p in verzeichnis.glob("*.md") if p.name != "README.md" and p.name not in verlinkt)
    kopf = ["index.md"] if (verzeichnis / "README.md").exists() else []
    return {"nav": kopf + einzeln + [{g: liste} for g, liste in gruppen.items()] + rest}


# Die vier Einstiege der Matrix in ihrer Reihenfolge. In der Navigation steht, wer als Seite da ist.
EINSTIEGE = (
    ("Lernen", "lernen.md"),
    ("Unterrichten", "unterrichten.md"),
    ("Verantworten", "verantworten.md"),
    ("Betreiben", "betreiben.md"),
)

# Die Doku für Nutzende und Schul-IT als ein Reiter. Ihre Abschnitte heißen nicht „Nutzen/Betreiben“:
# „Betreiben“ ist schon ein Einstieg.
NAV_DOKU = {
    "Dokumentation": [
        {"Hilfe": "user"},
        {"Betrieb": ["admin", {"Runbooks": "runbooks"}]},
    ]
}
# Die Entwicklerdoku als eigener Reiter (Plan BL, Schritt 17): In „Dokumentation“ nahm sie den größten
# Teil der Leiste ein.
NAV_MITENTWICKELN = {"Mitentwickeln": "dev"}


def nav_wurzel(ziel: Path) -> dict:
    einstiege = [{titel: datei} for titel, datei in EINSTIEGE if (ziel / datei).exists()]
    return {"nav": ["index.md", *einstiege, NAV_DOKU, NAV_MITENTWICKELN]}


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
    if entwuerfe and ENTWUERFE.exists():  # leer, seit alle Einstiege veröffentlicht sind — git führt keine leeren Ordner
        shutil.copytree(ENTWUERFE, ziel, dirs_exist_ok=True)
    _katex_kopieren(ziel / "assets" / "katex")
    if HILFE_BILDER.exists():
        shutil.copytree(HILFE_BILDER, ziel / "help-images", ignore=shutil.ignore_patterns("*.md"))

    texte: dict[str, str] = {}
    symbole = symbole_lesen()
    for bereich in BEREICHE:
        for quelle in sorted((DOCS / bereich).glob("*.md")):
            datei = f"{bereich}/{seitenname(quelle.name)}"
            text = quelle.read_text(encoding="utf-8")
            if bereich == "user":
                text = symbole_ersetzen(platzhalter_ersetzen(text, name), symbole)
            if datei == "user/index.md":
                text = _nach_ueberschrift(text, HINWEIS_DUZEN)
                text = text.replace("<!-- verzeichnis -->", verzeichnis(eintraege))
            texte[datei] = hinweise_betiteln(links_umschreiben(text, datei, hilfe_slugs))
    for datei in ziel.glob("*.md"):
        texte[datei.name] = hinweise_betiteln(platzhalter_ersetzen(datei.read_text(encoding="utf-8"), name))

    for datei, text in diagramme_ersetzen(texte).items():
        (ziel / datei).parent.mkdir(parents=True, exist_ok=True)
        (ziel / datei).write_text(text, encoding="utf-8")

    _schreibe_nav(ziel, nav_wurzel(ziel))
    _schreibe_nav(ziel / "user", nav_nutzen(eintraege))
    for bereich in ("admin", "dev", "runbooks"):
        _schreibe_nav(ziel / bereich, nav_nach_readme(DOCS / bereich))
    return len(texte)


def _katex_kopieren(ziel: Path) -> None:
    if not KATEX.exists():
        raise VorbauFehler(f"KaTeX fehlt unter {KATEX.relative_to(WURZEL)} — einmalig: cd frontend && npm ci")
    for teil in KATEX_DATEIEN:
        quelle, nach = KATEX / teil, ziel / teil
        nach.parent.mkdir(parents=True, exist_ok=True)
        if quelle.is_dir():
            shutil.copytree(quelle, nach)
        else:
            shutil.copy2(quelle, nach)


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
