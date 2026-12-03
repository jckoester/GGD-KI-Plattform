"""Hilfe-Abschnitte in der Vorab-Suche und in der Suche (0.69, Päckchen BI, F5 a und F6′ a).

Vektoren von Hand wie in ``test_vorab_suche_db.py``: Nur so sind Distanzen bekannte Zahlen
und die Regel „nah an der Hilfe, weit weg vom Fach“ prüfbar.
"""
import math
import uuid

import pytest

from app.config import settings
from app.context.search import (VORAB_HILFE_ABSTAND, VORAB_HILFE_MAX, VORAB_HILFE_SCHWELLE,
                                Suchprofil, suche, vorab)
from app.db.models import ContextNode, Subject

pytestmark = pytest.mark.asyncio

DIM = settings.embedding_dimensions


def _vektor(winkel: float) -> list[float]:
    v = [0.0] * DIM
    v[0], v[1] = math.cos(winkel), math.sin(winkel)
    return v


FRAGE = _vektor(0.0)


def _fuer_distanz(d: float) -> list[float]:
    return _vektor(math.acos(1.0 - d))


@pytest.fixture
async def bestand(db_session):
    fach = Subject(slug=f"vh-{uuid.uuid4().hex[:8]}", name="Testfach BI", fach_code="VBI1")
    db_session.add(fach)
    await db_session.flush()

    def hilfe(titel, distanz, rolle="alle"):
        return ContextNode(
            category="document", content_type="hilfe_abschnitt", title=titel, content="So geht es.",
            status="active", read_scope="global", write_scope="global",
            metadata_={"rolle": rolle, "pfad": f"/help/test#{titel.lower()}", "schluessel": titel},
            embedding=_fuer_distanz(distanz),
        )

    def begriff(titel, distanz):
        return ContextNode(
            category="concept", content_type="begriff", title=titel, content="Inhalt",
            subject_id=fach.id, status="active", read_scope="school", write_scope="school",
            embedding=_fuer_distanz(distanz),
        )

    return hilfe, begriff


def _profil(rolle="student", **extra) -> Suchprofil:
    return Suchprofil(pseudonym="p-bi", rollen=(rolle,), **extra)


async def _hilfe(db, rolle="student") -> list[str]:
    return [t["title"] for t in (await vorab("egal", _profil(rolle), db, vektor=FRAGE)).hilfe]


class TestRegel:
    async def test_nah_an_der_hilfe_und_weit_vom_fach(self, db_session, bestand):
        hilfe, begriff = bestand
        db_session.add_all([hilfe("Modell wechseln", 0.30), begriff("Mol", 0.60)])
        await db_session.flush()
        ergebnis = await vorab("egal", _profil(), db_session, vektor=FRAGE)
        assert [t["title"] for t in ergebnis.hilfe] == ["Modell wechseln"]
        t = ergebnis.hilfe[0]
        assert t["pfad"] == "/help/test#modell wechseln"
        assert t["distanz"] == pytest.approx(0.30, abs=1e-4)
        assert t["abstand_fach"] == pytest.approx(0.30, abs=1e-4)
        # Kein Weg in die Stufen der Fachbausteine
        assert "Modell wechseln" not in [x["title"] for x in ergebnis.sicher + ergebnis.angebot]

    async def test_zu_weit_von_der_hilfe(self, db_session, bestand):
        hilfe, begriff = bestand
        db_session.add_all([hilfe("Fern", VORAB_HILFE_SCHWELLE + 0.02), begriff("Mol", 0.90)])
        await db_session.flush()
        assert await _hilfe(db_session) == []

    async def test_fach_zu_nah(self, db_session, bestand):
        """Eine Fachfrage, die zufällig auch der Hilfe nahe liegt, bekommt keinen Abschnitt."""
        hilfe, begriff = bestand
        db_session.add_all([hilfe("Nah", 0.30),
                            begriff("Mol", 0.30 + VORAB_HILFE_ABSTAND - 0.02)])
        await db_session.flush()
        assert await _hilfe(db_session) == []

    async def test_genau_an_den_grenzen(self, db_session, bestand):
        hilfe, begriff = bestand
        # Etwas innerhalb beider Grenzen (Gleitkomma der Kosinus-Distanz)
        d = VORAB_HILFE_SCHWELLE - 0.001
        db_session.add_all([hilfe("Grenze", d), begriff("Mol", d + VORAB_HILFE_ABSTAND + 0.001)])
        await db_session.flush()
        assert await _hilfe(db_session) == ["Grenze"]

    async def test_hoechstens_zwei(self, db_session, bestand):
        hilfe, begriff = bestand
        db_session.add_all([hilfe("A", 0.20), hilfe("B", 0.21), hilfe("C", 0.22), begriff("Mol", 0.9)])
        await db_session.flush()
        assert await _hilfe(db_session) == ["A", "B"][:VORAB_HILFE_MAX]

    async def test_ohne_fachbausteine_zaehlt_nur_die_schwelle(self, db_session, bestand):
        hilfe, _ = bestand
        db_session.add(hilfe("Allein", 0.30))
        await db_session.flush()
        # Andere Fachknoten der Test-DB könnten näher liegen; hier zählt, dass ohne Fachkandidaten
        # nichts abbricht. Mit leerem Bestand an Vorab-Typen ist `abstand_fach` None.
        ergebnis = await vorab("egal", _profil(), db_session, vektor=FRAGE)
        for t in ergebnis.hilfe:
            assert t["abstand_fach"] is None or t["abstand_fach"] >= VORAB_HILFE_ABSTAND

    async def test_archiviert_bleibt_draussen(self, db_session, bestand):
        hilfe, begriff = bestand
        alt = hilfe("Alt", 0.20)
        alt.status = "archived"
        db_session.add_all([alt, begriff("Mol", 0.9)])
        await db_session.flush()
        assert await _hilfe(db_session) == []


class TestRolle:
    async def test_lehrkraefte_abschnitt_nicht_fuer_schueler(self, db_session, bestand):
        hilfe, begriff = bestand
        db_session.add_all([hilfe("Curriculum anlegen", 0.20, rolle="teacher"),
                            hilfe("Modell wechseln", 0.25), begriff("Mol", 0.9)])
        await db_session.flush()
        assert await _hilfe(db_session, "student") == ["Modell wechseln"]
        assert await _hilfe(db_session, "teacher") == ["Curriculum anlegen", "Modell wechseln"]
        assert await _hilfe(db_session, "admin") == ["Curriculum anlegen", "Modell wechseln"]

    async def test_auch_die_suche_des_werkzeugs_filtert(self, db_session, bestand):
        """`search_context_nodes` geht über `suche()` — dieselbe Grundabfrage."""
        hilfe, _ = bestand
        db_session.add_all([hilfe("Zugangstoken anlegen", 0.10, rolle="teacher"),
                            hilfe("Budget ansehen", 0.10)])
        await db_session.flush()

        async def titel(rolle):
            erg = await suche("Zugangstoken anlegen Budget ansehen", _profil(rolle), db_session,
                              nur_identifikation=True)
            return {t["title"] for t in erg.identifikation.treffer}

        assert "Zugangstoken anlegen" not in await titel("student")
        assert "Zugangstoken anlegen" in await titel("teacher")

    async def test_knoten_ohne_typ_fallen_nicht_heraus(self, db_session, bestand):
        """⚠️ `IS DISTINCT FROM`: Mit `!=` verschwänden Knoten mit content_type NULL."""
        db_session.add(ContextNode(category="concept", content_type=None, title="Ohne Typ BI",
                                   content="x", status="active", read_scope="school",
                                   write_scope="school"))
        await db_session.flush()
        erg = await suche("Ohne Typ BI", _profil("student"), db_session, nur_identifikation=True)
        assert "Ohne Typ BI" in {t["title"] for t in erg.identifikation.treffer}


class TestPrompt:
    """Schritt 5: Die Abschnitte stehen mit Pfad im Kontextblock und unter der Antwort."""

    async def test_grundschicht_bringt_hilfe_in_text_und_bausteine(self, db_session, bestand):
        from app.context.service import HILFE_SATZ, _assemble_context, _grundschicht

        hilfe, begriff = bestand
        db_session.add_all([hilfe("Modell wechseln", 0.30), begriff("Mol", 0.60)])
        await db_session.flush()
        grund = await _grundschicht("egal", db_session, pseudonym="p-bi", rollen=("student",),
                                    chat_id=None, anchor_ids=(), jwt_stufe=None, vektor=FRAGE)
        assert [b.titel for b in grund.bausteine] == ["Modell wechseln"]
        assert grund.bausteine[0].herkunft == "vorab"
        assert grund.eintraege == []          # keine Fachbausteine sicher
        text = _assemble_context([], [], [], grund.eintraege, grund.angebot, hilfe=grund.hilfe)
        assert "## Aus der Hilfe der Plattform" in text
        assert HILFE_SATZ in text
        assert "### Modell wechseln\nPfad: /help/test#modell wechseln\n\nSo geht es." in text

    async def test_ohne_treffer_kein_abschnitt(self, db_session, bestand):
        from app.context.service import _assemble_context, _grundschicht

        _, begriff = bestand
        db_session.add(begriff("Mol", 0.60))
        await db_session.flush()
        grund = await _grundschicht("egal", db_session, pseudonym="p-bi", rollen=("student",),
                                    chat_id=None, anchor_ids=(), jwt_stufe=None, vektor=FRAGE)
        assert grund.hilfe == []
        assert "Hilfe der Plattform" not in _assemble_context([], [], [], grund.eintraege,
                                                              grund.angebot, hilfe=grund.hilfe)


class TestBedienungsfrage:
    """F11: Die Vorab-Suche meldet die Nähe zur Hilfe auch ohne sicheren Treffer."""

    async def test_graubereich_nicht_im_prompt_aber_bedienungsfrage(self, db_session, bestand):
        from app.context.search import HILFE_FRAGE_SCHWELLE, sieht_nach_hilfe

        hilfe, begriff = bestand
        d = (VORAB_HILFE_SCHWELLE + HILFE_FRAGE_SCHWELLE) / 2
        db_session.add_all([hilfe("Dunkelmodus", d), begriff("Mol", 0.9)])
        await db_session.flush()
        e = await vorab("egal", _profil(), db_session, vektor=FRAGE)
        assert e.hilfe == []
        assert e.hilfe_naechster == pytest.approx(d, abs=1e-4)
        assert sieht_nach_hilfe(e.hilfe_naechster, e.hilfe_abstand_fach)

    async def test_fachfrage_bleibt_vorschlagbar(self, db_session, bestand):
        from app.context.search import sieht_nach_hilfe

        hilfe, begriff = bestand
        db_session.add_all([hilfe("Irgendwas", 0.38), begriff("Mol", 0.40)])
        await db_session.flush()
        e = await vorab("egal", _profil(), db_session, vektor=FRAGE)
        assert not sieht_nach_hilfe(e.hilfe_naechster, e.hilfe_abstand_fach)

    async def test_grundschicht_reicht_es_durch(self, db_session, bestand):
        from app.context.service import _grundschicht

        hilfe, begriff = bestand
        db_session.add_all([hilfe("Dunkelmodus", 0.40), begriff("Mol", 0.9)])
        await db_session.flush()
        grund = await _grundschicht("egal", db_session, pseudonym="p-bi", rollen=("student",),
                                    chat_id=None, anchor_ids=(), jwt_stufe=None, vektor=FRAGE)
        assert grund.nach_hilfe is True and grund.hilfe == []

    async def test_lehrkraefte_abschnitt_zaehlt_fuer_die_frage_nicht_fuer_den_prompt(self, db_session, bestand):
        """„Wie lege ich ein Curriculum an?“ als Schülerin: kein Abschnitt, aber auch kein Vorschlag."""
        from app.context.search import sieht_nach_hilfe

        hilfe, begriff = bestand
        db_session.add_all([hilfe("Curriculum anlegen", 0.25, rolle="teacher"), begriff("Mol", 0.9)])
        await db_session.flush()
        e = await vorab("egal", _profil("student"), db_session, vektor=FRAGE)
        assert e.hilfe == []
        assert sieht_nach_hilfe(e.hilfe_naechster, e.hilfe_abstand_fach)


class TestHilfeNachSinn:
    """Suche nach Sinn in der Hilfe (0.82, Päckchen BN, E6)."""

    async def test_reihenfolge_schwelle_und_nur_hilfe(self, db_session, bestand):
        from app.context.search import HILFESUCHE_SCHWELLE, hilfe_nach_sinn
        hilfe, begriff = bestand
        db_session.add_all([
            hilfe("Weiter", 0.50), hilfe("Nah", 0.20),
            hilfe("Zu weit", HILFESUCHE_SCHWELLE + 0.05), begriff("Mol", 0.01),
        ])
        await db_session.flush()
        treffer = await hilfe_nach_sinn(FRAGE, _profil(), db_session)
        titel = [t["titel"] for t in treffer]
        assert titel[:2] == ["Nah", "Weiter"]
        assert "Zu weit" not in titel and "Mol" not in titel
        assert treffer[0]["pfad"] == "/help/test#nah"

    async def test_rolle(self, db_session, bestand):
        from app.context.search import hilfe_nach_sinn
        hilfe, _ = bestand
        db_session.add(hilfe("Curriculum anlegen", 0.10, rolle="teacher"))
        await db_session.flush()
        schueler = [t["titel"] for t in await hilfe_nach_sinn(FRAGE, _profil(), db_session)]
        lehrkraft = [t["titel"] for t in await hilfe_nach_sinn(FRAGE, _profil("teacher"), db_session)]
        assert "Curriculum anlegen" not in schueler
        assert "Curriculum anlegen" in lehrkraft
