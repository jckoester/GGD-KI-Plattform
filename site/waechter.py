"""Wächter der Produktseite (Päckchen BL), nach dem Bau.

1. **Keine fremden Server.** Die Seite lädt beim Lesen nichts von außen — so steht es in ihrer
   Datenschutzerklärung. Geprüft wird das gebaute HTML (`site/build/html`): Skripte, Stylesheets,
   Bilder, Rahmen und Medien mit absoluter Adresse, dazu `url(…)`/`@import` in CSS. Links (`<a>`)
   sind erlaubt — sie lädt erst, wer klickt.

   Das Theme lädt manches erst zur Laufzeit nach, und das sieht man dem HTML nicht an. Bekannt:
   Mermaid (von unpkg.com, sobald eine Seite ein Diagramm enthält). Deshalb gilt zusätzlich: Ein
   Mermaid-Diagramm auf der Seite ist ein Fehler, solange Mermaid nicht selbst ausgeliefert wird.

2. **Listen wie in der App.** Hat die Quelle einer Seite eine Unterliste, muss das gebaute HTML eine
   verschachtelte Liste haben. Python-Markdown verlangt sonst 4 Leerzeichen Einrückung, die Doku
   schreibt 2 (CommonMark) — ohne `mdx_truly_sane_lists` fielen alle Unterlisten flach (Plan BL,
   Schritt 15).

3. **Hinweiskästen auf Deutsch.** Kein Kasten trägt einen englischen Titel („Note“, „Important“ …) —
   den deutschen setzt der Vorbau (Plan BL, Schritt 19).

4. **Nichts Ausstehendes veröffentlichen** (nur mit `--veroeffentlichen`): Eine Seite in
   `site/seiten/`, die die Marke `AUSSTEHEND` trägt (Impressum, Datenschutz), hält die
   Veröffentlichung an.

Aufruf: `python site/waechter.py [--veroeffentlichen]`. Exit 1 bei einem Fund. Neben der
Standardbibliothek nur `vorbau.py` (Erkennung von Codeblöcken).
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

SITE = Path(__file__).resolve().parent
HTML = SITE / "build" / "html"
QUELLE = SITE / "build" / "docs"
SEITEN = SITE / "seiten"
MARKE = "AUSSTEHEND"

# Attribute, die der Browser beim Laden der Seite von selbst abruft.
_LADEN = {
    "script": ("src",),
    "img": ("src", "srcset"),
    "iframe": ("src",),
    "source": ("src", "srcset"),
    "video": ("src", "poster"),
    "audio": ("src",),
    "embed": ("src",),
    "object": ("data",),
    "input": ("src",),
}
# `<link>` lädt je nach `rel`; ein Link auf eine andere Fassung oder Sprache lädt nichts.
_LINK_LAEDT = {"stylesheet", "preload", "prefetch", "modulepreload", "icon", "apple-touch-icon", "manifest", "preconnect", "dns-prefetch"}
_FREMD = re.compile(r"^\s*(https?:)?//", re.IGNORECASE)
_CSS_FREMD = re.compile(r"""(?:url\(\s*['"]?|@import\s+['"])\s*((?:https?:)?//[^'")\s]+)""", re.IGNORECASE)


class _Sammler(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.funde: list[str] = []
        self.mermaid = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        werte = {k: v or "" for k, v in attrs}
        if "mermaid" in werte.get("class", "").split():
            self.mermaid = True
        if tag == "link":
            rel = set(werte.get("rel", "").lower().split())
            if rel & _LINK_LAEDT and _FREMD.match(werte.get("href", "")):
                self.funde.append(f"<link rel={werte['rel']}> {werte['href']}")
            return
        for attr in _LADEN.get(tag, ()):
            for adresse in werte.get(attr, "").split(","):
                adresse = adresse.strip().split(" ")[0]
                if _FREMD.match(adresse):
                    self.funde.append(f"<{tag} {attr}> {adresse}")
        if "style" in werte:
            self.funde += [f"<{tag} style> {m}" for m in _CSS_FREMD.findall(werte["style"])]

    def handle_data(self, data: str) -> None:
        # Inhalt von <style>-Blöcken; in normalem Text trifft das Muster kaum etwas Echtes.
        if self.lasttag == "style":
            self.funde += [f"<style> {m}" for m in _CSS_FREMD.findall(data)]


def fremde_server(html: Path = HTML) -> list[str]:
    """Alle Stellen, an denen die gebaute Seite beim Lesen einen fremden Server fragt."""
    if not html.exists():
        return [f"{html} fehlt — erst bauen"]
    funde: list[str] = []
    for datei in sorted(html.rglob("*.html")):
        sammler = _Sammler()
        sammler.feed(datei.read_text(encoding="utf-8"))
        rel = datei.relative_to(html)
        funde += [f"{rel}: {f}" for f in sammler.funde]
        if sammler.mermaid:
            funde.append(f"{rel}: Mermaid-Diagramm — das Theme lädt Mermaid von unpkg.com nach")
    for datei in sorted(html.rglob("*.css")):
        rel = datei.relative_to(html)
        funde += [f"{rel}: {m}" for m in _CSS_FREMD.findall(datei.read_text(encoding="utf-8"))]
    return funde


_LISTENPUNKT = re.compile(r"^( *)([-*+]|\d+[.)]) +\S")


def hat_unterliste(markdown: str) -> bool:
    """Steht in `markdown` (außerhalb von Code) ein Listenpunkt, der in einem anderen steckt?"""
    if str(SITE) not in sys.path:  # auch, wenn die Datei über ihren Pfad geladen wird (Tests)
        sys.path.insert(0, str(SITE))
    from vorbau import codebloecke  # gleiche Erkennung von Codeblöcken wie der Vorbau

    text = markdown
    for anfang, ende, _, _ in reversed(codebloecke(markdown)):
        text = text[:anfang] + "\n" * markdown.count("\n", anfang, ende) + text[ende:]
    zeilen = text.splitlines()
    for i, zeile in enumerate(zeilen):
        m = _LISTENPUNKT.match(zeile)
        if not m or not m.group(1):
            continue
        einzug = len(m.group(1))
        # Der nächste Inhalt darüber mit kleinerem Einzug muss ein Listenpunkt sein.
        for vorher in reversed(zeilen[:i]):
            if not vorher.strip():
                continue
            if len(vorher) - len(vorher.lstrip()) < einzug:
                if _LISTENPUNKT.match(vorher):
                    return True
                break
    return False


class _Listen(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.offen: list[str] = []
        self.verschachtelt = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("ul", "ol"):
            if "li" in self.offen and not dict(attrs).get("class"):
                self.verschachtelt = True
            self.offen.append(tag)
        elif tag == "li":
            self.offen.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("ul", "ol", "li") and tag in self.offen:
            while self.offen and self.offen.pop() != tag:
                pass


def _html_zu(quelle: Path, docs: Path, html: Path) -> Path:
    rel = quelle.relative_to(docs).with_suffix("")
    return html / (rel.parent if rel.name == "index" else rel) / "index.html"


def flache_listen(docs: Path = QUELLE, html: Path = HTML) -> list[str]:
    """Seiten, deren Quelle Unterlisten hat, deren HTML aber keine verschachtelte Liste."""
    funde = []
    for quelle in sorted(docs.rglob("*.md")):
        if not hat_unterliste(quelle.read_text(encoding="utf-8")):
            continue
        ziel = _html_zu(quelle, docs, html)
        if not ziel.exists():
            continue
        h = ziel.read_text(encoding="utf-8")
        listen = _Listen()
        listen.feed(h[h.find("<article"):h.find("</article>")])
        if not listen.verschachtelt:
            funde.append(str(quelle.relative_to(docs)))
    return funde


_ENGLISCH = {"Note", "Tip", "Important", "Warning", "Caution"}
_KASTEN_TITEL = re.compile(r'<p class="admonition-title">\s*([^<]*?)\s*</p>')


def englische_hinweise(html: Path = HTML) -> list[str]:
    """Hinweiskästen mit englischem Titel im gebauten HTML."""
    funde = []
    for datei in sorted(html.rglob("*.html")):
        for titel in _KASTEN_TITEL.findall(datei.read_text(encoding="utf-8")):
            if titel in _ENGLISCH:
                funde.append(f"{datei.relative_to(html)}: {titel}")
    return funde


def ausstehend(seiten: Path = SEITEN) -> list[str]:
    """Seiten, die noch nicht veröffentlicht werden dürfen."""
    return [str(d.relative_to(seiten)) for d in sorted(seiten.rglob("*.md")) if MARKE in d.read_text(encoding="utf-8")]


def main(argv: list[str]) -> int:
    fehler = [f"fremder Server: {f}" for f in fremde_server()]
    fehler += [f"Unterliste flach: {d} — Listen-Erweiterung in mkdocs.yml?" for d in flache_listen()]
    fehler += [f"Hinweiskasten englisch: {d} — Titel im Vorbau?" for d in englische_hinweise()]
    if "--veroeffentlichen" in argv:
        fehler += [f"{MARKE}: {d} — erst fertigstellen, dann die Marke löschen" for d in ausstehend()]
    for f in fehler:
        print(f, file=sys.stderr)
    if not fehler:
        print("Wächter: keine Funde", file=sys.stderr)
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
