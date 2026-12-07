"""Zerlegung der Hilfeseiten in Abschnitte für den Chat (Päckchen BI, 0.69)."""
import json
from pathlib import Path

import pytest

from app.context import hilfe
from app.context.hilfe import Seite, sichtbar, ueberschrift_id, zerlege

WURZEL = Path(__file__).resolve().parents[3]
DOCS = WURZEL / "docs" / "user"
FAELLE = WURZEL / "frontend" / "src" / "lib" / "ueberschrift_faelle.json"

ALLE = Seite(label="Test", slug="test", file="test")
LEHRKRAFT = Seite(label="Test", slug="test", file="test", fuer="teacher")


# ── Anker ───────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,anker", json.loads(FAELLE.read_text(encoding="utf-8"))["faelle"])
def test_anker_wie_im_frontend(text, anker):
    """⚠️ Gegenstück zu doku_anker.test.js: Ein abweichender Anker führt ins Leere."""
    assert ueberschrift_id(text) == anker


# ── Seitenliste ─────────────────────────────────────────────────────────────────────────

def test_hilfe_yaml_und_dateien_passen_in_beide_richtungen():
    eingetragen = {s.file for s in hilfe.seiten(DOCS)}
    vorhanden = {p.stem for p in DOCS.glob("*.md")}
    assert vorhanden - eingetragen == set(), "Datei ohne Eintrag in hilfe.yaml"
    assert eingetragen - vorhanden == set(), "Eintrag ohne Datei"


def test_jede_seite_hat_eine_gruppe_und_gruppen_stehen_zusammen():
    gruppen = [s.gruppe for s in hilfe.seiten(DOCS)]
    assert all(gruppen)
    folge = [g for i, g in enumerate(gruppen) if i == 0 or gruppen[i - 1] != g]
    assert len(folge) == len(set(folge)), f"Gruppe zerrissen: {folge}"


def test_rollen_der_seiten():
    s = {x.slug: x for x in hilfe.seiten(DOCS)}
    assert s["curriculum"].fuer == "teacher"
    assert s["chat"].fuer == "alle"
    assert s["guardrails"].geschuetzt and not s["guardrails"].uebernommen
    # Die Anleitung des Krisenteams (0.85) gehört nicht in Antworten des Chats an alle.
    assert s["krisenteam"].fuer == "review" and not s["krisenteam"].uebernommen
    assert s[""].file == "README"


# ── Zerlegung ───────────────────────────────────────────────────────────────────────────

SEITE = """# Den Chat nutzen

Kurz vorweg.

## Modell wechseln

Oben rechts.

## Bevorzugte Modelle (nur Lehrkräfte)

Nur für euch.

## Für Lehrkräfte: Assistenten, die mitplanen

Planung.

## Leer

## Code

```bash
## keine Überschrift
```
"""


def test_ein_abschnitt_je_ueberschrift_und_der_vorspann():
    a = zerlege(SEITE, ALLE)
    assert [x.titel for x in a] == ["", "Modell wechseln", "Bevorzugte Modelle (nur Lehrkräfte)",
                                    "Für Lehrkräfte: Assistenten, die mitplanen", "Code"]
    assert a[0].pfad == "/help/test" and a[0].anzeigetitel == "Den Chat nutzen"
    assert a[1].pfad == "/help/test#modell-wechseln"
    assert a[1].anzeigetitel == "Den Chat nutzen › Modell wechseln"
    assert "## keine Überschrift" in a[4].text          # im Code nicht geteilt


def test_rolle_aus_der_ueberschrift():
    rollen = {x.titel: x.rolle for x in zerlege(SEITE, ALLE)}
    assert rollen["Modell wechseln"] == "alle"
    assert rollen["Bevorzugte Modelle (nur Lehrkräfte)"] == "teacher"
    assert rollen["Für Lehrkräfte: Assistenten, die mitplanen"] == "teacher"


def test_seite_fuer_lehrkraefte_gibt_jedem_abschnitt_die_rolle():
    assert {x.rolle for x in zerlege(SEITE, LEHRKRAFT)} == {"teacher"}


def test_lange_abschnitte_werden_an_den_unterueberschriften_geteilt():
    lang = "x " * (hilfe.MAX_ZEICHEN // 2 + 10)
    md = f"# T\n\n## Planen\n\nVorspann.\n\n### Als Lehrkraft\n\n{lang}\n\n### Danach\n\nEnde.\n"
    a = zerlege(md, ALLE)
    assert [(x.titel, x.anker, x.rolle) for x in a] == [
        ("Planen", "planen", "alle"),
        ("Planen › Als Lehrkraft", "als-lehrkraft", "teacher"),
        ("Planen › Danach", "danach", "alle"),
    ]
    assert a[0].text == "Vorspann."


def test_kurze_abschnitte_bleiben_samt_unterabschnitten_zusammen():
    a = zerlege("# T\n\n## Planen\n\nA\n\n### Teil\n\nB\n", ALLE)
    assert len(a) == 1 and "### Teil" in a[0].text


GRUPPIERT = Seite(label="Test", slug="test", file="test", abschnitt_ebene=3)


def test_abschnitt_ebene_3_teilt_jede_gruppe_an_den_einstellungen():
    """Profil: ``##`` sind Gruppen. Auch kurz wird geteilt, sonst verlöre „(nur Lehrkräfte)“ die Rolle."""
    md = ("# T\n\n## Darstellung\n\n### Hell\n\nA\n\n### Kacheln (nur Lehrkräfte)\n\nB\n\n"
          "## Verbindungen\n\n*(nur für Lehrkräfte)*\n\n### Token\n\nC\n")
    a = zerlege(md, GRUPPIERT)
    assert [(x.titel, x.anker, x.rolle) for x in a] == [
        ("Darstellung › Hell", "hell", "alle"),
        ("Darstellung › Kacheln (nur Lehrkräfte)", "kacheln-nur-lehrkräfte", "teacher"),
        ("Verbindungen › Token", "token", "teacher"),   # Vorspann nur aus der Marke: kein Abschnitt
    ]
    # Ohne die Angabe bleibt alles wie bisher: eine Gruppe, ein Abschnitt.
    assert [x.titel for x in zerlege(md, ALLE)] == ["Darstellung", "Verbindungen"]


def test_zu_lange_einstellung_wird_an_den_vierten_ueberschriften_geteilt():
    lang = "x " * (hilfe.MAX_ZEICHEN // 2 + 10)
    md = f"# T\n\n## Kosten\n\n### Budget\n\nVorspann.\n\n#### Nachschlag\n\n{lang}\n\n#### Kennung\n\nK\n"
    a = zerlege(md, GRUPPIERT)
    assert [(x.titel, x.anker) for x in a] == [
        ("Kosten › Budget", "budget"),
        ("Kosten › Budget › Nachschlag", "nachschlag"),
        ("Kosten › Budget › Kennung", "kennung"),
    ]
    assert a[0].text == "Vorspann."


def test_abschnitt_ebene_nur_2_oder_3(tmp_path):
    (tmp_path / "hilfe.yaml").write_text(
        "- {gruppe: G, label: A, slug: a, file: a, abschnitt_ebene: 4}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="abschnitt_ebene"):
        hilfe.seiten(tmp_path)


def test_profil_folgt_den_gruppen_der_seite():
    """Profilseite aufräumen (Schritt 7): Einstellungen einzeln, mit ihrer Rolle, verlinkte Anker bleiben."""
    a = {x.anker: x for x in hilfe.abschnitte(DOCS) if x.seite == "profil"}
    for anker in ("budget", "nachschlag-aus-dem-schultopf", "mehr-budget-bekommen", "kostenanzeige",
                  "umfang-der-oberfläche", "enter-taste-im-chat", "meine-daten",
                  "ki-programme-verbinden", "unterrichtsplanung-freigeben"):
        assert anker in a, anker
    assert a["kacheln-der-startseite-nur-lehrkräfte"].rolle == "teacher"
    assert a["bevorzugte-modelle-nur-lehrkräfte"].rolle == "teacher"
    assert a["zugangstoken"].rolle == "teacher"
    assert a["erscheinungsbild"].titel == "Darstellung › Erscheinungsbild"


def test_schluessel_sind_eindeutig_auch_bei_gleichen_ueberschriften():
    lang = "x " * (hilfe.MAX_ZEICHEN // 2 + 10)
    md = (f"# T\n\n## Eins\n\n{lang}\n\n### Export\n\na\n\n"
          f"## Zwei\n\n{lang}\n\n### Export\n\nb\n")
    schluessel = [x.schluessel for x in zerlege(md, ALLE)]
    assert len(set(schluessel)) == len(schluessel)
    assert "test#export~2" in schluessel


def test_hash_folgt_dem_inhalt():
    a = zerlege(SEITE, ALLE)[1]
    b = zerlege(SEITE.replace("Oben rechts.", "Oben links."), ALLE)[1]
    assert a.hash != b.hash
    assert a.hash == zerlege(SEITE, ALLE)[1].hash


def test_einbettung_traegt_titel_und_text():
    a = zerlege(SEITE, ALLE)[1]
    assert a.einbettung() == "Den Chat nutzen › Modell wechseln\n\nOben rechts."


def test_sichtbarkeit():
    alle, nur = zerlege(SEITE, ALLE)[1], zerlege(SEITE, ALLE)[2]
    assert sichtbar(alle, ["student"]) and not sichtbar(nur, ["student"])
    assert sichtbar(nur, ["teacher"]) and sichtbar(nur, ["admin"])
    assert not sichtbar(nur, [])


# ── Die echte Hilfe ─────────────────────────────────────────────────────────────────────

def test_die_echte_hilfe():
    a = hilfe.abschnitte(DOCS)
    assert len(a) > 150
    assert not [x for x in a if x.seite == "guardrails"], "geschützte Seite übernommen"
    assert not [x for x in a if x.titel == "Inhaltsverzeichnis"]
    assert len({x.schluessel for x in a}) == len(a)
    rollen = {x.pfad: x.rolle for x in a}
    assert rollen["/help/profil#zugangstoken"] == "teacher"
    assert rollen["/help/profil#budget"] == "alle"
    assert rollen["/help/erste-30-minuten#die-einrichtung"] == "teacher"
    assert rollen["/help/erste-schritte#die-einrichtung"] == "alle"
    assert rollen["/help/curriculum#ein-curriculum-anlegen"] == "teacher"


def test_plattformname_statt_platzhalter_im_chat():
    a = hilfe.abschnitte(DOCS, name="ki@beispielschule")
    texte = " ".join(x.titel + x.text for x in a)
    assert "ki@beispielschule" in texte
    assert hilfe.PLATZHALTER_PLATTFORM not in texte


def test_kein_fester_plattformname_in_der_hilfe():
    """Der Name ist je Schule anders — in ``docs/user`` steht nur der Platzhalter (BN, 0.82).

    Auch nicht der Vorgabename: Er gilt nur, wo die Schule keinen Namen setzt."""
    for name in ("ki@schule", hilfe.VORGABE_NAME):
        fest = [p.name for p in DOCS.glob("*.md") if name in p.read_text(encoding="utf-8")]
        assert not fest, f"„{name}“ fest in {fest} — {hilfe.PLATZHALTER_PLATTFORM} verwenden"


def test_jeder_anker_der_echten_hilfe_ist_ein_ziel_im_frontend():
    """Der Anker steht so in der Seite: Er kommt aus derselben Überschrift."""
    for x in hilfe.abschnitte(DOCS):
        if not x.anker:
            continue
        datei = next(s.file for s in hilfe.seiten(DOCS) if s.slug == x.seite)
        md = (DOCS / f"{datei}.md").read_text(encoding="utf-8")
        ueberschriften = [z.lstrip("#").strip() for z in md.splitlines()
                          if z.startswith(("## ", "### ", "#### "))]
        assert x.anker in {ueberschrift_id(u) for u in ueberschriften}, x.pfad


# ── Die Hilfe im Backend-Abbild (F3 b) ──────────────────────────────────────────────────
# Docker ist in der Entwicklung nicht installiert, also statisch geprüft.

def test_backend_abbild_baut_aus_der_wurzel_und_bringt_die_hilfe_mit():
    import yaml

    dienste = yaml.safe_load((WURZEL / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    for name in ("backend", "cron"):
        assert dienste[name]["build"] == {"context": ".", "dockerfile": "backend/Dockerfile"}, name
    dockerfile = (WURZEL / "backend" / "Dockerfile").read_text(encoding="utf-8")
    # Ziel /app/docs/user: dort sucht app.core.paths.aufloesen("docs/user") im Container.
    assert "COPY docs/user/ ./docs/user/" in dockerfile
    assert "WORKDIR /app" in dockerfile
    # Die docker-compose.yml darf nicht ins Abbild: Sie ist das Merkmal des Entwicklungsbaums.
    assert "COPY . ." not in dockerfile


def test_ausschluesse_des_backend_abbilds():
    zeilen = [z.strip() for z in (WURZEL / "backend" / "Dockerfile.dockerignore")
              .read_text(encoding="utf-8").splitlines() if z.strip() and not z.startswith("#")]
    assert zeilen[0] == "*", "Positivliste: erst alles aus"
    assert {"!backend/", "!docs/user/"} <= set(zeilen)
    for weg in ("backend/venv/", "backend/tests/", "backend/.env"):
        assert weg in zeilen, weg
    assert not (WURZEL / "backend" / ".dockerignore").exists(), (
        "backend/.dockerignore wirkt beim Kontext Wurzel nicht mehr — Regeln gehören in "
        "backend/Dockerfile.dockerignore")


# ── Der Abschnitt im Prompt (Schritt 5) ─────────────────────────────────────────────────

def test_hilfe_block_steht_hinter_der_grundschicht():
    from app.context.service import HILFE_SATZ, _assemble_context

    h = [{"title": "Den Chat nutzen › Modell wechseln", "pfad": "/help/chat#modell-wechseln",
          "content": "Oben rechts."}]
    text = _assemble_context([], [], [], [{"titel": "Mol"}], (), hilfe=h)
    assert text.index("Mol") < text.index("## Aus der Hilfe der Plattform")
    assert text.endswith("### Den Chat nutzen › Modell wechseln\nPfad: /help/chat#modell-wechseln"
                         "\n\nOben rechts.")
    assert "[Modell wechseln](/help/chat#modell-wechseln)" in HILFE_SATZ
    assert _assemble_context([], [], [], [], (), hilfe=[]) == ""


def test_hilfe_satz_ohne_erste_person():
    from app.context.service import HILFE_SATZ

    for wort in (" ich ", " mich ", " mir ", " wir "):
        assert wort not in f" {HILFE_SATZ.lower()} "


def test_verweise_zwischen_seiten_werden_adressen_der_anwendung():
    """Im Chat schreibt niemand `werkstatt.md` um — ein übernommener Link führte ins Leere."""
    from app.context.hilfe import verweise_auf_hilfe

    slugs = {"werkstatt": "werkstatt", "README": "", "profil": "profil"}
    text = ("In der [Werkstatt](werkstatt.md), unter [Token](profil.md#zugangstoken-nur-lehrkräfte), "
            "zur [Übersicht](README.md), [weiter unten](#export), [extern](https://example.org/a.md), "
            "[unbekannt](gibtsnicht.md).")
    assert verweise_auf_hilfe(text, "chat", slugs) == (
        "In der [Werkstatt](/help/werkstatt), unter [Token](/help/profil#zugangstoken-nur-lehrkräfte), "
        "zur [Übersicht](/help), [weiter unten](/help/chat#export), [extern](https://example.org/a.md), "
        "[unbekannt](gibtsnicht.md).")


def test_die_echte_hilfe_hat_keine_dateiverweise_mehr():
    import re

    rest = [(x.pfad, m) for x in hilfe.abschnitte(DOCS)
            for m in re.findall(r"\]\(([a-z0-9-]+\.md[^)]*)\)", x.text, re.IGNORECASE)]
    assert rest == []


def test_rollenmarke_in_der_ersten_zeile_unter_der_ueberschrift():
    """Für verlinkte Abschnitte: Die Marke in der Überschrift änderte den Anker."""
    md = ("# T\n\n## KI-Programme verbinden\n\n*(nur für Lehrkräfte)*\n\nText.\n\n"
          "## Budget\n\nAlle.\n\n*(nur für Lehrkräfte)*\n")
    rollen = {x.anker: x.rolle for x in zerlege(md, ALLE)}
    assert rollen == {"ki-programme-verbinden": "teacher", "budget": "alle"}


def test_ki_programme_verbinden_ist_fuer_lehrkraefte():
    rollen = {x.pfad: x.rolle for x in hilfe.abschnitte(DOCS)}
    assert rollen["/help/profil#ki-programme-verbinden"] == "teacher"
    assert rollen["/help/chat#warten-und-antwort-stoppen"] == "alle"


def test_sieht_nach_hilfe_an_den_grenzen():
    from app.context.search import HILFE_FRAGE_ABSTAND as G, HILFE_FRAGE_SCHWELLE as S, sieht_nach_hilfe

    assert sieht_nach_hilfe(S, G)
    assert not sieht_nach_hilfe(S + 0.001, G)
    assert not sieht_nach_hilfe(S, G - 0.001)
    assert sieht_nach_hilfe(0.30, None)          # ohne Fachkandidaten zählt nur die Schwelle
    assert not sieht_nach_hilfe(None, None)
