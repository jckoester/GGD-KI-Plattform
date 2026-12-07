"""Die Hilfeseiten als Abschnitte für den Chat (Päckchen BI, 0.69).

Reine Zerlegung, ohne Datenbank: ``docs/user/*.md`` → ``Abschnitt`` mit Seite, Überschrift,
Anker, Rolle, Text und Hash. Der Abgleich in den Kontextspeicher baut darauf auf.

- **Zuschnitt (F1 a):** ein Abschnitt je Überschrift ``##`` samt Unterabschnitten. Der Text
  vor der ersten ``##`` ist ein eigener Abschnitt ohne Anker. Abschnitte über
  ``MAX_ZEICHEN`` werden an der nächsten Ebene geteilt (``###``, darunter ``####``); der
  Vorspann bleibt beim Abschnitt selbst. Eine Seite mit ``abschnitt_ebene: 3`` in
  ``hilfe.yaml`` teilt ihre ``##`` immer an den ``###`` (Profil: ``##`` sind Gruppen,
  ``###`` die Einstellungen; Profilseite aufräumen, 04.12.2026).
- **Rolle (F5 a):** die Rolle der Seite aus ``docs/user/hilfe.yaml``. Auf Seiten für alle
  machen Überschriften wie „… (nur Lehrkräfte)“ oder „Für Lehrkräfte: …“ einen Abschnitt zu
  einem für Lehrkräfte, ebenso eine erste Zeile ``*(nur für Lehrkräfte)*`` unter der Überschrift. Markierte Sätze mitten im Text bleiben, wie auf der Seite.
- **Nicht übernommen:** geschützte Seiten und Seiten für Admins (``guardrails``) sowie das
  Inhaltsverzeichnis der Übersicht.
- **Anker** wie ``ueberschriftId()`` in ``frontend/src/lib/markdown.js``. Dieselben Fälle
  prüfen beide Seiten (``frontend/src/lib/ueberschrift_faelle.json``).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

#: Ab hier wird ein Abschnitt an seinen ``###`` geteilt.
MAX_ZEICHEN = 4000

#: Abschnitte, die nichts erklären, sondern nur auf andere zeigen.
AUSGELASSEN = {("", "Inhaltsverzeichnis")}

ROLLEN = ("alle", "teacher")

_LEHRKRAFT = re.compile(
    r"\((?:nur\s+)?(?:für\s+)?lehrkräfte\)|^(?:für\s+lehrkräfte\b|als\s+lehrkraft\b)",
    re.IGNORECASE,
)
_ZAUN = re.compile(r"^\s*(```|~~~)")


#: Platzhalter für den Namen der Plattform in ``docs/user`` (BN, 0.82); wie
#: ``PLATZHALTER_PLATTFORM`` in ``frontend/src/lib/help-nav.js``.
PLATZHALTER_PLATTFORM = "{{plattform}}"

#: Symbole der Oberfläche in der Hilfe (`{{symbol:voll}}`, Hilfe-Durchsicht D, Schritt 7). Die
#: Hilfeseite zeichnet sie (`frontend/src/lib/hilfe_symbole.js`); das Modell bekommt das Wort.
#: Gleiche Namen und Wörter wie dort — der Test `test_hilfe_symbole.py` vergleicht beide.
SYMBOL_WORTE = {
    "voll": "eingetragen",
    "teil": "teilweise",
    "bereich": "über den Bereich",
    "fehlt": "fehlt",
}
_SYMBOL = re.compile(r"\{\{symbol:([a-z]+)\}\}")


def ohne_symbole(text: str) -> str:
    """Jedes `{{symbol:name}}` wird sein Wort; Unbekanntes bleibt stehen."""
    return _SYMBOL.sub(lambda m: SYMBOL_WORTE.get(m.group(1), m.group(0)), text)

#: Name, wenn die Schule keinen setzt: der Name der Software — wie ``VORGABE_NAME`` in
#: ``frontend/src/lib/branding.js`` und ``site_name`` in ``site/mkdocs.yml``
#: (``tests/unit/test_vorgabename.py``).
VORGABE_NAME = "GGD-KI-Plattform"


def plattformname() -> str:
    """``PUBLIC_SCHOOL_NAME`` wie im Frontend, sonst dessen Vorgabe."""
    from app.config import settings
    return settings.public_school_name or VORGABE_NAME


def standard_verzeichnis() -> Path:
    """``docs/user``: im Entwicklungsbaum neben ``backend/``, im Container ``/app/docs/user``.

    Die Wurzel kommt aus ``app.core.paths`` (beide Anordnungen), nie aus ``parents[n]``.
    """
    from app.core.paths import aufloesen
    return aufloesen("docs/user")


def ueberschrift_id(text: str) -> str:
    """Anker einer Überschrift, wie ``ueberschriftId()`` im Frontend.

    Kleingeschrieben, HTML-Tags weg, alles außer Buchstaben, Ziffern, Leerraum und ``-``
    weg, Leerraum zu ``-``. Umlaute bleiben. Eingabe ist der **rohe** Überschriftentext,
    so wie ``marked`` ihn liefert (mit ``*`` und `````).
    """
    t = str(text).lower().strip()
    t = re.sub(r"<[^>]*>", "", t)
    t = "".join(z for z in t if z.isalpha() or z.isnumeric() or z.isspace() or z == "-")
    return re.sub(r"\s+", "-", t)


_VERWEIS = re.compile(r"\]\(([^)\s]+)\)")
_DATEIVERWEIS = re.compile(r"^([a-z0-9-]+)\.md(#.*)?$", re.IGNORECASE)


def verweise_auf_hilfe(text: str, slug: str, slugs: dict[str, str]) -> str:
    """Verweise zwischen Hilfeseiten auf Adressen der Anwendung umschreiben.

    Die Seiten verlinken einander mit Dateinamen (``[Werkstatt](werkstatt.md)``), weil sie
    auch im Repository gelesen werden; auf `/help` schreibt ``alsHilfepfad()`` in
    ``markdown.js`` sie um. Im Chat tut das niemand: Übernähme das Modell einen solchen Link,
    führte er ins Leere. Deshalb hier, beim Zerlegen. Ein reiner Anker (``#abschnitt``)
    bekommt die eigene Seite davor. ``slugs``: Datei → Pfadstück aus ``hilfe.yaml``.
    """
    def ersetze(m: re.Match) -> str:
        ziel = m.group(1)
        if ziel.startswith("#"):
            return f"]({'/help/' + slug if slug else '/help'}{ziel})"
        d = _DATEIVERWEIS.match(ziel)
        if not d or d.group(1) not in slugs:
            return m.group(0)
        ziel_slug = slugs[d.group(1)]
        return f"]({'/help/' + ziel_slug if ziel_slug else '/help'}{d.group(2) or ''})"

    return _VERWEIS.sub(ersetze, text)


def _lesbar(ueberschrift: str) -> str:
    """Überschrift ohne Hervorhebung, für Titel und Prompt."""
    return re.sub(r"[*_`]", "", ueberschrift).strip()


# ── Seitenliste ─────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Seite:
    label: str
    slug: str
    file: str
    fuer: str = "alle"            # alle | teacher | admin | review (Krisenteam, seit 0.85)
    geschuetzt: bool = False
    gruppe: str = ""              # Zwischenüberschrift im Verzeichnis (BN, 0.82)
    abschnitt_ebene: int = 2      # ab dieser Ebene ein Chat-Abschnitt je Überschrift (2 = ##)

    @property
    def uebernommen(self) -> bool:
        """Kommt die Seite in den Chat? Nicht, was nur Admins oder das Krisenteam betrifft
        oder gesperrt ist. Die Anleitung des Krisenteams gehört nicht in Antworten an alle."""
        return not self.geschuetzt and self.fuer not in ("admin", "review")


def seiten(verzeichnis: Path | None = None) -> list[Seite]:
    """Die Einträge aus ``hilfe.yaml``, in ihrer Reihenfolge."""
    verzeichnis = verzeichnis or standard_verzeichnis()
    daten = yaml.safe_load((verzeichnis / "hilfe.yaml").read_text(encoding="utf-8")) or []
    ergebnis = []
    for e in daten:
        fuer = e.get("fuer") or "alle"
        if fuer not in ("alle", "teacher", "admin", "review"):
            raise ValueError(f"hilfe.yaml: unbekannte Rolle {fuer!r} bei {e.get('file')!r}")
        if not str(e.get("gruppe") or "").strip():
            raise ValueError(f"hilfe.yaml: Gruppe fehlt bei {e.get('file')!r}")
        ebene = e.get("abschnitt_ebene", 2)
        if ebene not in (2, 3):
            raise ValueError(f"hilfe.yaml: abschnitt_ebene {ebene!r} bei {e.get('file')!r} (2 oder 3)")
        ergebnis.append(Seite(label=str(e["label"]), slug=str(e.get("slug") or ""),
                              file=str(e["file"]), fuer=fuer,
                              geschuetzt=bool(e.get("geschuetzt", False)),
                              gruppe=str(e["gruppe"]).strip(), abschnitt_ebene=ebene))
    return ergebnis


# ── Abschnitte ──────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Abschnitt:
    seite: str            # slug, '' ist die Übersicht
    seitentitel: str
    titel: str            # lesbare Überschrift; '' beim Text vor der ersten ##
    anker: str            # Fragment ohne '#'; '' ohne Überschrift
    rolle: str            # alle | teacher
    text: str
    schluessel: str       # eindeutig je Abschnitt, Grundlage des Abgleichs

    @property
    def pfad(self) -> str:
        basis = f"/help/{self.seite}" if self.seite else "/help"
        return f"{basis}#{self.anker}" if self.anker else basis

    @property
    def anzeigetitel(self) -> str:
        return f"{self.seitentitel} › {self.titel}" if self.titel else self.seitentitel

    def einbettung(self) -> str:
        """Seite, Überschrift und Text: nie nur der Titel (stumme Falle 2)."""
        return f"{self.anzeigetitel}\n\n{self.text}"

    @property
    def hash(self) -> str:
        teile = (self.seitentitel, self.titel, self.anker, self.rolle, self.text)
        return hashlib.sha256("\x1f".join(teile).encode("utf-8")).hexdigest()


#: Marke in der ersten Zeile unter einer Überschrift, wie auf Seitenebene (Zeile 3 von
#: `curriculum.md`). Für Abschnitte, deren Anker verlinkt ist: Eine Marke in der Überschrift
#: änderte ihn (`profil#ki-programme-verbinden` steht im Backend und in der Admin-Doku).
_MARKE_IM_TEXT = re.compile(r"^\s*\*\((?:nur\s+)?(?:für\s+)?lehrkräfte\)\*\s*$", re.IGNORECASE)


def _rolle(ueberschrift: str, oben: str, text: str = "") -> str:
    if oben != "alle":
        return oben
    erste = next((z for z in text.splitlines() if z.strip()), "")
    if _LEHRKRAFT.search(_lesbar(ueberschrift)) or _MARKE_IM_TEXT.match(erste):
        return "teacher"
    return "alle"


def _bloecke(zeilen: list[str], marke: str) -> list[tuple[str, list[str]]]:
    """Teilt an Überschriften der Ebene ``marke`` (``## `` oder ``### ``), nicht in Code."""
    bloecke: list[tuple[str, list[str]]] = [("", [])]
    im_code = False
    for z in zeilen:
        if _ZAUN.match(z):
            im_code = not im_code
        if not im_code and z.startswith(marke):
            bloecke.append((z[len(marke):].strip(), []))
        else:
            bloecke[-1][1].append(z)
    return bloecke


#: Tiefer als ``####`` wird nicht geteilt.
_TIEFSTE_EBENE = 4


def _sammle(roh: list, titel: str, anker: str, rolle: str, inhalt: list[str],
            ebene: int, teilen_ab: int) -> None:
    """Block unter einer Überschrift der Ebene ``ebene`` (2 = ``##``) → Abschnitte in ``roh``.

    Ganz, wenn er kurz genug ist und die Seite ab hier nicht immer teilt
    (``teilen_ab``); sonst an der nächsten Ebene, der Vorspann bleibt beim Block selbst.
    """
    text = "\n".join(inhalt).strip()
    if ebene >= _TIEFSTE_EBENE or (ebene >= teilen_ab and len(text) <= MAX_ZEICHEN):
        if text:
            roh.append((titel, anker, rolle, text))
        return
    for i, (unter, uinhalt) in enumerate(_bloecke(inhalt, "#" * (ebene + 1) + " ")):
        utext = "\n".join(uinhalt).strip()
        if i == 0:
            # Ein Vorspann, der nur die Rollenmarke ist, erklärt nichts (Gruppe „Verbindungen“).
            if utext and not _MARKE_IM_TEXT.match(utext):
                roh.append((titel, anker, rolle, utext))
            continue
        _sammle(roh, f"{titel} › {_lesbar(unter)}" if titel else _lesbar(unter),
                ueberschrift_id(unter), _rolle(unter, rolle, utext), uinhalt,
                ebene + 1, teilen_ab)


def zerlege(markdown: str, seite: Seite, slugs: dict[str, str] | None = None) -> list[Abschnitt]:
    """Eine Seite → ihre Abschnitte. Schlüssel sind je Seite eindeutig.

    ``slugs`` (Datei → Pfadstück) schreibt Verweise auf andere Seiten um
    (:func:`verweise_auf_hilfe`); ohne Angabe nur die Anker der eigenen Seite.
    """
    markdown = verweise_auf_hilfe(markdown, seite.slug, slugs or {})
    zeilen = markdown.splitlines()
    seitentitel = seite.label
    for i, z in enumerate(zeilen):
        if z.startswith("# "):
            seitentitel = _lesbar(z[2:])
            zeilen = zeilen[:i] + zeilen[i + 1:]
            break
    oben = "teacher" if seite.fuer == "teacher" else "alle"

    roh: list[tuple[str, str, str, str]] = []      # (titel, anker, rolle, text)
    for ueberschrift, inhalt in _bloecke(zeilen, "## "):
        titel = _lesbar(ueberschrift)
        if (seite.slug, titel) in AUSGELASSEN:
            continue
        text = "\n".join(inhalt).strip()
        rolle = _rolle(ueberschrift, oben, text) if ueberschrift else oben
        anker = ueberschrift_id(ueberschrift) if ueberschrift else ""
        # Der Vorspann vor der ersten ## ist keine Gruppe: Er wird nur nach Länge geteilt.
        teilen_ab = seite.abschnitt_ebene if ueberschrift else 2
        _sammle(roh, titel, anker, rolle, inhalt, 2, teilen_ab)

    gesehen: dict[str, int] = {}
    ergebnis = []
    for titel, anker, rolle, text in roh:
        basis = f"{seite.slug}#{anker}"
        n = gesehen[basis] = gesehen.get(basis, 0) + 1
        ergebnis.append(Abschnitt(seite=seite.slug, seitentitel=seitentitel, titel=titel,
                                  anker=anker, rolle=rolle, text=text,
                                  schluessel=basis if n == 1 else f"{basis}~{n}"))
    return ergebnis


def abschnitte(verzeichnis: Path | None = None, name: str | None = None) -> list[Abschnitt]:
    """Alle Abschnitte der Hilfe, die in den Chat kommen, in der Reihenfolge der Seiten.

    Der Platzhalter für den Plattformnamen wird **vor** dem Zerlegen ersetzt — so stimmen
    Anker und Text mit der Seite im Browser überein.
    """
    verzeichnis = verzeichnis or standard_verzeichnis()
    name = name or plattformname()
    alle = seiten(verzeichnis)
    slugs = {s.file: s.slug for s in alle}
    ergebnis = []
    for s in alle:
        if not s.uebernommen:
            continue
        text = (verzeichnis / f"{s.file}.md").read_text(encoding="utf-8")
        ergebnis += zerlege(ohne_symbole(text.replace(PLATZHALTER_PLATTFORM, name)), s, slugs)
    return ergebnis


def sichtbar(abschnitt: Abschnitt, rollen) -> bool:
    """Bekommt jemand mit diesen Rollen den Abschnitt? Admins zählen als Lehrkräfte."""
    if abschnitt.rolle == "alle":
        return True
    r = set(rollen or ())
    return "teacher" in r or "admin" in r
