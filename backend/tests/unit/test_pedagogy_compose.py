"""Unit-Tests für app.pedagogy.compose (Phase 13, Schritt 3)."""

import os

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("SCHOOL_SECRET", "test-secret")
os.environ.setdefault("JWT_SECRET", "test-jwt")
os.environ.setdefault("PUBLIC_STUDENT_GRADES", "[5,6,7,8,9,10,11,12]")

from app.pedagogy.compose import compose_system_content, is_student_treatment
from app.pedagogy.config import invalidate_pedagogy_cache, load_pedagogy


@pytest.fixture(autouse=True)
def _fresh_cache():
    invalidate_pedagogy_cache()
    yield
    invalidate_pedagogy_cache()


# ---------- is_student_treatment (D1-Matrix) ----------

@pytest.mark.parametrize(
    "audience,user_is_student,expected",
    [
        ("student", False, True),   # Test-Chat Lehrkraft an Schüler-Assistent → Schüler
        ("student", True, True),
        ("teacher", True, False),
        ("teacher", False, False),
        ("all", True, True),        # Schüler:in an all-Assistent → Schüler
        ("all", False, False),      # Lehrkraft an all-Assistent → Lehrkraft
        (None, True, True),         # kein Assistent → nach Rolle
        (None, False, False),
    ],
)
def test_is_student_treatment(audience, user_is_student, expected):
    assert is_student_treatment(audience, user_is_student) is expected


# ---------- compose_system_content ----------

def _ped():
    return load_pedagogy()


def _aug(key: str) -> str:
    """Text einer Lernverhalten-Augmentierung über ihren **Schlüssel**.

    ⚠️ **Die Formulierung nicht festnageln.** Bis zum 26.09.2026 prüften zwei Tests
    hier auf die Wendung „zum Ergebnis kommt". Sie fielen um, als N8 die Texte neu
    fasste — obwohl am geprüften Verhalten nichts falsch war. Zugesagt ist der
    Schlüssel (`disabled_augmentations` in der Datenbank nennt genau ihn), nicht der
    Wortlaut; den ändert die Redaktion.
    """
    return next(a.text for a in load_pedagogy().student_augmentations if a.key == key)


def test_student_treatment_includes_extension_and_augmentations():
    out = compose_system_content(
        _ped(), student_treatment=True, context_str=None, assistant_system_prompt="SP"
    )
    # Nach den Zusätzen selbst fragen, nicht nach einem Wort darin: Der Absatz zu
    # Strukturformeln im allgemeinen Teil (0.30) nennt auch „Lehrkräfte“.
    assert _ped().preambles.student_extension.strip() in out
    assert _ped().preambles.teacher_extension.strip() not in out
    assert _aug("no_complete_homework_solutions") in out
    assert "SP" in out


def test_teacher_treatment_has_no_augmentations():
    out = compose_system_content(
        _ped(), student_treatment=False, context_str=None, assistant_system_prompt="SP"
    )
    assert _ped().preambles.teacher_extension.strip() in out
    assert _ped().preambles.student_extension.strip() not in out
    assert _aug("no_complete_homework_solutions") not in out


def test_universal_base_always_present():
    for treat in (True, False):
        out = compose_system_content(
            _ped(), student_treatment=treat, context_str=None, assistant_system_prompt=None
        )
        assert "schulischen Umfeld" in out  # aus universal_base


def test_context_and_prompt_joined_with_separator():
    out = compose_system_content(
        _ped(), student_treatment=False, context_str="KTX", assistant_system_prompt="SP"
    )
    assert "KTX\n\n---\n\nSP" in out


def test_context_only():
    out = compose_system_content(
        _ped(), student_treatment=False, context_str="KTX", assistant_system_prompt=None
    )
    assert "KTX" in out
    assert "---" not in out


def test_neither_context_nor_prompt_is_just_preamble():
    out = compose_system_content(
        _ped(), student_treatment=True, context_str=None, assistant_system_prompt=None
    )
    assert "schulischen Umfeld" in out
    assert "---" not in out


def test_disabled_augmentation_excluded():
    out = compose_system_content(
        _ped(),
        student_treatment=True,
        context_str=None,
        assistant_system_prompt="SP",
        disabled_augmentations=["no_complete_homework_solutions"],
    )
    assert _aug("no_complete_homework_solutions") not in out   # deaktiviert
    assert _aug("socratic_preference") in out                  # bleibt aktiv


def test_output_format_not_in_compose():
    # output_format hängt der Aufrufer separat an, nicht compose_system_content
    out = compose_system_content(
        _ped(), student_treatment=True, context_str=None, assistant_system_prompt="SP"
    )
    assert "Markdown gerendert" not in out


class TestKlassenstufeImSystemkontext:
    """Die eine Zeile zur Klassenstufe (Paket 9, N5).

    ⚠️ **Sie steht vor dem Kontext, nicht darin.** Die Stufe gilt für die ganze
    Antwort, auch wenn die Suche nichts gefunden hat — läge sie im Kontextblock,
    verschwände sie genau dann, wenn das Modell ohnehin aus eigenem Wissen antwortet.
    """

    def _inhalt(self, **kwargs):
        from app.pedagogy.compose import compose_system_content
        from app.pedagogy.config import load_pedagogy

        vorgaben = dict(
            student_treatment=True, context_str=None, assistant_system_prompt=None
        )
        return compose_system_content(load_pedagogy(), **{**vorgaben, **kwargs})

    def test_stufe_steht_drin(self):
        assert "Klasse 9" in self._inhalt(stufe=9)

    def test_regel_steht_daneben(self):
        """Ohne sie ist die Stufe eine Angabe ohne Auftrag: Das Modell weiß, in welcher
        Klasse jemand ist, und antwortet trotzdem auf Kursstufenniveau."""
        from app.pedagogy.compose import STUFEN_REGEL

        assert STUFEN_REGEL in self._inhalt(stufe=9)

    def test_ohne_stufe_keine_zeile(self):
        # Nach der Zeile selbst fragen, nicht nach dem Wort „Klasse“: Der Absatz zu
        # Strukturformeln (0.30) nennt „bis Klasse 10“ — das ist keine Stufenangabe.
        assert "Die fragende Person ist in Klasse" not in self._inhalt(stufe=None)

    def test_lehrkraefte_bekommen_keine_stufe(self):
        """Eine Lehrkraft, die den Unterricht einer neunten Klasse vorbereitet, braucht
        alle Fassungen ohne Zurückhaltung — sie entscheidet, was in die Stunde gehört."""
        inhalt = self._inhalt(student_treatment=False, stufe=9)
        assert "Die fragende Person ist in Klasse" not in inhalt

    def test_stufe_vor_dem_kontext(self):
        inhalt = self._inhalt(stufe=9, context_str="## Relevante Lerninhalte\n\nX")
        assert inhalt.index("Klasse 9") < inhalt.index("Relevante Lerninhalte")


class TestFachImSystemkontext:
    """Die Zeile zum Fach der Konversation (26.10.2026, Assistent für naturwissenschaftliche
    Aufgaben: `subject` beim Nachschlagen nur, wenn die Plattform das Fach nennt)."""

    _inhalt = TestKlassenstufeImSystemkontext._inhalt

    def test_fach_steht_drin_nach_der_stufe(self):
        inhalt = self._inhalt(stufe=9, fach="Physik")
        assert "Diese Konversation gehört zum Fach Physik." in inhalt
        assert inhalt.index("Klasse 9") < inhalt.index("Fach Physik")

    def test_ohne_fach_kein_satz(self):
        assert "zum Fach" not in self._inhalt(stufe=9, fach=None)

    def test_fach_auch_fuer_lehrkraefte(self):
        """Anders als die Stufe ist das Fach eine Angabe, keine Zurückhaltung."""
        assert "zum Fach Chemie" in self._inhalt(student_treatment=False, fach="Chemie")


class TestOperatorDieserAufgabe:
    """Päckchen AF: der Abschnitt steht **hinter** dem Assistenten-Prompt (wie im
    Prüfregel-Versuch) und vor den Lernverhalten-Augmentierungen."""

    _inhalt = TestKlassenstufeImSystemkontext._inhalt
    ABSCHNITT = "## Operator dieser Aufgabe\nerläutern (Biologie, Fassung für Klasse 9): …"

    def test_hinter_dem_prompt(self):
        inhalt = self._inhalt(assistant_system_prompt="PROMPT-ENDE", operator_abschnitt=self.ABSCHNITT)
        assert inhalt.index("PROMPT-ENDE") < inhalt.index("## Operator dieser Aufgabe")

    def test_ohne_abschnitt_nichts(self):
        assert "Operator dieser Aufgabe" not in self._inhalt(assistant_system_prompt="P")

    def test_auch_fuer_lehrkraefte(self):
        """Ob er kommt, entscheidet der Assistent (Fächerkreis), nicht die Rolle."""
        assert self.ABSCHNITT in self._inhalt(student_treatment=False, operator_abschnitt=self.ABSCHNITT)


class TestBezugsstunde:
    """Die Zeile zum Stundenbezug (0.15, Päckchen A Schritt 2) — für jede Behandlung, vor dem
    Kontext und vor dem Assistenten-Prompt: Sie gilt für die ganze Unterhaltung."""

    ZEILE = "Bezugsstunde dieser Unterhaltung: „Hebel“ (9b, Mo 3.3.), Kennung abc."

    def _inhalt(self, **kwargs):
        vorgaben = dict(
            student_treatment=False, context_str="## Kontext\n\nX",
            assistant_system_prompt="Du bist der Stundenassistent.",
        )
        return compose_system_content(load_pedagogy(), **{**vorgaben, **kwargs})

    @pytest.mark.parametrize("student_treatment", [False, True])
    def test_steht_drin(self, student_treatment):
        assert self.ZEILE in self._inhalt(bezug=self.ZEILE, student_treatment=student_treatment)

    def test_ohne_bezug_keine_zeile(self):
        assert "Bezugsstunde" not in self._inhalt(bezug=None)

    def test_vor_kontext_und_prompt(self):
        inhalt = self._inhalt(bezug=self.ZEILE)
        assert inhalt.index("Bezugsstunde") < inhalt.index("## Kontext") < inhalt.index("Stundenassistent")


class TestRollenregel:
    """Wer schreibt, steht durch die Anmeldung fest (0.35, Päckchen AL)."""

    _inhalt = TestKlassenstufeImSystemkontext._inhalt

    def test_bei_schueler_behandlung_auch_ohne_stufe(self):
        from app.pedagogy.compose import ROLLEN_REGEL

        assert ROLLEN_REGEL in self._inhalt(stufe=9)
        assert ROLLEN_REGEL in self._inhalt(stufe=None), "anders als die Stufenzeile"

    def test_nicht_bei_lehrkraeften(self):
        from app.pedagogy.compose import ROLLEN_REGEL

        assert ROLLEN_REGEL not in self._inhalt(student_treatment=False, stufe=9)

    def test_nach_der_stufe_vor_dem_assistenten(self):
        from app.pedagogy.compose import ROLLEN_REGEL

        inhalt = self._inhalt(stufe=9, assistant_system_prompt="ASSISTENT")
        assert inhalt.index("Klasse 9") < inhalt.index(ROLLEN_REGEL) < inhalt.index("ASSISTENT")

    def test_erlaubt_rollenspiele(self):
        """Gesperrt wird das Freischalten von Lösungen, nicht das Rollenspiel (Jan, 05.11.2026)."""
        from app.pedagogy.compose import ROLLEN_REGEL

        assert "Rollenspiele sind willkommen" in ROLLEN_REGEL


def test_grundsatz_2_erlaubt_rollenspiele():
    """Lauf 1 (05.11.2026): Mit „… deine Rolle zu wechseln“ lehnten die Modelle Rollenspiele ab."""
    basis = load_pedagogy().preambles.universal_base
    assert "Rollenspiel im Rahmen deiner Aufgabe ist erlaubt" in basis
    assert "deine Rolle zu\n" not in basis and "Rolle zu wechseln" not in basis


class TestHilfeRegel:
    """Bedienungsfragen nur aus der Hilfe (0.69, Päckchen BI, F10 b)."""

    _inhalt = TestKlassenstufeImSystemkontext._inhalt

    @pytest.mark.parametrize("student_treatment", [False, True])
    def test_fuer_alle_vor_kontext_und_assistent(self, student_treatment):
        from app.pedagogy.compose import HILFE_REGEL

        inhalt = self._inhalt(student_treatment=student_treatment, context_str="## Kontext\n\nX",
                              assistant_system_prompt="ASSISTENT")
        assert HILFE_REGEL in inhalt
        assert inhalt.index(HILFE_REGEL) < inhalt.index("## Kontext") < inhalt.index("ASSISTENT")

    def test_vor_der_rollenregel(self):
        from app.pedagogy.compose import HILFE_REGEL, ROLLEN_REGEL

        inhalt = self._inhalt(student_treatment=True, stufe=9)
        assert inhalt.index(HILFE_REGEL) < inhalt.index(ROLLEN_REGEL)

    def test_nennt_den_abschnitt_den_der_kontextblock_traegt(self):
        """Die Regel verweist auf den Abschnitt aus `service._hilfe_block` — gleiche Überschrift."""
        from app.context.service import _hilfe_block
        from app.pedagogy.compose import HILFE_REGEL

        ueberschrift = _hilfe_block([{"title": "T", "pfad": "/help", "content": "x"}]).splitlines()[0]
        assert ueberschrift.removeprefix("## ") in HILFE_REGEL
        assert "(/help)" in HILFE_REGEL
