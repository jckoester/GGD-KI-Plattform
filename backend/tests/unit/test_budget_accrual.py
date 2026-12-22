"""Wöchentliche Aufstockung der Budget-Obergrenze.

Zwei Eigenschaften tragen das Modell, und beide sind hier festgehalten:

1. **Der Vorsprung deckelt.** Sonst wäre das Wochenmodell ein Ansparkonto, und ein Kind
   könnte ein halbes Schuljahr an einem Nachmittag in Bilder umsetzen.
2. **Der Lauf ist idempotent.** Bei ~40 Läufen im Schuljahr fällt ein doppelter oder
   ausgefallener Lauf nicht auf — er darf deshalb nichts kaputt machen.
"""
import os
from datetime import date

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("SCHOOL_SECRET", "test-school-secret")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret")

from app.budget.accrual import berechne

WOCHE = 1.00  # USD je Unterrichtswoche, glatt gewählt für lesbare Erwartungen
VORSPRUNG = 3


def _berechne(grenze, verbrauch, wochen=1, vorsprung=VORSPRUNG):
    return berechne(
        wochenbetrag_usd=WOCHE,
        aktuelle_grenze_usd=grenze,
        verbrauch_usd=verbrauch,
        fehlende_wochen=wochen,
        vorsprung=vorsprung,
    )


# ── Normalfall ──────────────────────────────────────────────────────────────────────


def test_grenze_waechst_um_den_wochenbetrag():
    """Wer fleißig verbraucht, bekommt jede Woche einen Wochenbetrag dazu."""
    assert _berechne(grenze=5.0, verbrauch=4.5) == 6.0


def test_erstzuteilung_ohne_bestehende_grenze():
    assert _berechne(grenze=None, verbrauch=0.0) == 1.0


# ── Der Vorsprung ───────────────────────────────────────────────────────────────────


def test_vorsprung_deckelt_die_ansammlung():
    """Am Deckel angekommen, wächst die Grenze nicht weiter.

    Wer nichts verbraucht, steht bei drei Wochenbeträgen — die vierte Woche legt nichts
    mehr drauf.
    """
    assert _berechne(grenze=3.0, verbrauch=0.0) == 3.0


def test_deckel_richtet_sich_nach_dem_verbrauch_nicht_nach_der_zeit():
    """Wer viel verbraucht hat, darf entsprechend weiter vorauseilen."""
    assert _berechne(grenze=20.0, verbrauch=18.0) == 21.0


def test_nachholen_ist_ebenfalls_gedeckelt():
    """Ein ausgefallener Cron ist kein Freibrief.

    Sechs versäumte Wochen auf einmal ergeben trotzdem nur den Vorsprung — sonst könnte
    ein Betriebsfehler das Tempolimit aushebeln, das die Rücksetzung ersetzt hat.
    """
    assert _berechne(grenze=2.0, verbrauch=1.0, wochen=6) == 4.0


def test_grenze_wird_nie_gekuerzt():
    """Der Deckel bremst, er nimmt nicht weg.

    Durch Aufstocken allein kann die Grenze nie über den Deckel steigen. Sehr wohl aber
    von außen: wenn die Administration ein Budget anhebt oder eine Stufe in
    `budget_tiers.yaml` gesenkt wird. Dann darf der nächste Lauf das bereits zugesagte
    Guthaben nicht wieder einziehen — für die Nutzerin wäre das ein unerklärlich
    verschwundener Betrag.
    """
    assert _berechne(grenze=9.0, verbrauch=0.0) == 9.0


def test_vorsprung_eins_erlaubt_genau_eine_woche():
    assert _berechne(grenze=5.0, verbrauch=2.0, vorsprung=1) == 5.0
    assert _berechne(grenze=2.0, verbrauch=2.0, vorsprung=1) == 3.0


# ── Jahressumme ─────────────────────────────────────────────────────────────────────


def test_jahressumme_bleibt_unter_der_zusage():
    """Die harte Zusage: Betrag × Wochen wird nie überschritten.

    Simuliert ein Schuljahr mit 40 Wochen und einer Nutzerin, die jede Woche alles
    ausgibt — der Fall mit der höchsten Grenze.
    """
    grenze, verbrauch = 0.0, 0.0
    for _ in range(40):
        grenze = _berechne(grenze=grenze, verbrauch=verbrauch)
        verbrauch = grenze  # verbraucht sofort alles
    assert grenze == pytest.approx(40 * WOCHE)


def test_wer_nichts_nutzt_sammelt_nichts_an():
    grenze = 0.0
    for _ in range(40):
        grenze = _berechne(grenze=grenze, verbrauch=0.0)
    assert grenze == VORSPRUNG * WOCHE


# ── Planung gegen den Merkposten ────────────────────────────────────────────────────


class _FakeDb:
    """Minimaler Ersatz für `AsyncSession.get` / `add` / `scalar` — kein Postgres nötig.

    `scalar` beantwortet nur eine Frage: die Zuschlagssumme (0.12, AP1). Vorgabe 0,0 —
    damit prüfen alle Fälle von vor 0.12 genau das, was sie vorher prüften.
    """

    def __init__(self, stand=None, zuschlag=0.0):
        self.stand = stand
        self.zuschlag = zuschlag
        self.hinzugefuegt = []

    async def get(self, _modell, _pk):
        return self.stand

    async def scalar(self, _abfrage):
        return self.zuschlag

    def add(self, obj):
        self.hinzugefuegt.append(obj)


def _schuljahr():
    from app.planning.calendar import SchoolYearConfig

    return SchoolYearConfig(
        schuljahr="2026/27",
        beginn=date(2026, 9, 14),
        ende=date(2026, 10, 16),
        halbjahreswechsel=date(2026, 10, 1),
        ferien=[],
        feiertage=[],
        unterrichtsfreie_tage=[],
    )


@pytest.mark.asyncio
async def test_zweiter_lauf_derselben_woche_bucht_nicht():
    """Die Idempotenz — bei ~40 Läufen im Jahr die wichtigste Eigenschaft."""
    from app.budget.accrual import plane
    from app.db.models import BudgetAccrual

    stand = BudgetAccrual(pseudonym="p", schuljahr="2026/27", letzte_woche=2)
    zuteilung = await plane(
        _FakeDb(stand), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, verbrauch_usd=4.0,
        stichtag=date(2026, 9, 22),   # Dienstag der 2. Woche
        cfg=_schuljahr(),
    )

    assert not zuteilung.zu_tun
    assert "bereits gebucht" in zuteilung.grund


@pytest.mark.asyncio
async def test_in_ferien_wird_nichts_gebucht():
    from app.budget.accrual import plane

    cfg = _schuljahr()
    cfg = cfg.model_copy(update={"ferien": [
        type(cfg).model_fields["ferien"].annotation.__args__[0](
            name="Herbst", von=date(2026, 9, 21), bis=date(2026, 9, 25)
        )
    ]})
    zuteilung = await plane(
        _FakeDb(), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, verbrauch_usd=0.0,
        stichtag=date(2026, 9, 23),
        cfg=cfg,
    )

    assert not zuteilung.zu_tun
    assert zuteilung.grund == "keine Unterrichtswoche (Ferien)"


@pytest.mark.asyncio
async def test_stichtag_ausserhalb_des_schuljahres_wird_benannt():
    """Ferien und „falsches Schuljahr in der Config" dürfen nicht gleich klingen.

    Beides liefert keine Unterrichtswoche, aber das eine ist erwartet und das andere ein
    Konfigurationsfehler, nach dem **nie** wieder zugeteilt wird: Die Wochenbeträge kommen
    nicht an, und der Jahreswechsel-Reset löst auch nicht aus — er hängt am Wechsel des
    Config-Jahres. Auf Produktion hat die gemeinsame Zählung
    (`keine Unterrichtswoche=7`) genau das am 30.08.2026 verdeckt.
    """
    from app.budget.accrual import plane

    cfg = _schuljahr()                       # 2026/27, 14.09. – 16.10.2026
    zuteilung = await plane(
        _FakeDb(), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, verbrauch_usd=0.0,
        stichtag=date(2027, 8, 30),          # nach dem Stichtag 2027 — das neue Jahr fehlt
        cfg=cfg,
    )

    assert not zuteilung.zu_tun
    assert "außerhalb des Schuljahres" in zuteilung.grund
    # Die Meldung muss zeigen, WAS konfiguriert ist — sonst sucht man an der falschen Stelle.
    assert "2026/27" in zuteilung.grund
    assert "2026-09-14" in zuteilung.grund and "2026-10-16" in zuteilung.grund
    assert "Ferien" not in zuteilung.grund


@pytest.mark.asyncio
async def test_nach_dem_schuljahresende_ebenso():
    """Der Fall, der auf Produktion auftrat: Config auf dem vergangenen Jahr."""
    from app.budget.accrual import plane

    zuteilung = await plane(
        _FakeDb(), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, verbrauch_usd=0.0,
        stichtag=date(2027, 11, 2),          # nach dem Ende und nach dem Stichtag 2027
        cfg=_schuljahr(),
    )

    assert "außerhalb des Schuljahres" in zuteilung.grund


@pytest.mark.asyncio
@pytest.mark.parametrize("tag", [date(2026, 8, 30), date(2026, 11, 2), date(2027, 7, 31)])
async def test_sommerferien_sind_kein_fehler(tag):
    """Vor dem ersten Schultag und nach dem letzten bis zum Stichtag des Folgejahrs: Sommer (Q)."""
    from app.budget.accrual import plane

    zuteilung = await plane(
        _FakeDb(), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, verbrauch_usd=0.0,
        stichtag=tag, cfg=_schuljahr(),      # 2026/27, 14.09. – 16.10.2026
    )

    assert not zuteilung.zu_tun
    assert zuteilung.grund.startswith("Sommerferien") and "2026/27" in zuteilung.grund


@pytest.mark.asyncio
async def test_neue_nutzerin_bekommt_nur_die_laufende_woche():
    """Wer im März dazukommt, hat nicht seit September Anspruch."""
    from app.budget.accrual import plane

    zuteilung = await plane(
        _FakeDb(), "neu",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=None, verbrauch_usd=0.0,
        stichtag=date(2026, 10, 13),   # 5. Woche
        cfg=_schuljahr(),
    )

    assert zuteilung.gebuchte_wochen == 1, "kein rückwirkendes Nachholen ab Woche 1"
    assert zuteilung.neue_grenze_usd == 1.0
    assert zuteilung.bis_woche == 5


@pytest.mark.asyncio
async def test_ausgefallene_laeufe_werden_nachgeholt():
    from app.budget.accrual import plane
    from app.db.models import BudgetAccrual

    stand = BudgetAccrual(pseudonym="p", schuljahr="2026/27", letzte_woche=1)
    zuteilung = await plane(
        _FakeDb(stand), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=1.0, verbrauch_usd=1.0,
        stichtag=date(2026, 10, 13),   # 5. Woche → 2,3,4,5 offen
        cfg=_schuljahr(),
    )

    assert zuteilung.gebuchte_wochen == 4
    assert zuteilung.bis_woche == 5


@pytest.mark.asyncio
async def test_neues_schuljahr_traegt_weder_grenze_noch_verbrauch_mit():
    """Der einzige Reset im ganzen Modell — und er muss vollständig sein.

    Ginge die Vorjahresgrenze in die Rechnung ein, hielte die Schutzregel „nie kürzen" sie
    das ganze neue Jahr über fest: Nicht Verbrauchtes wanderte ins nächste Schuljahr,
    entgegen der Zusage in der Admin-Oberfläche. Und der alte Verbrauch zählte gegen das
    neue Budget.
    """
    from app.budget.accrual import plane
    from app.db.models import BudgetAccrual

    alt = BudgetAccrual(pseudonym="p", schuljahr="2025/26", letzte_woche=38)
    zuteilung = await plane(
        _FakeDb(alt), "p",
        wochenbetrag_usd=1.0,
        aktuelle_grenze_usd=40.0,   # Vorjahresgrenze
        verbrauch_usd=39.0,         # Vorjahresverbrauch
        stichtag=date(2026, 9, 15),
        cfg=_schuljahr(),
    )

    assert zuteilung.jahreswechsel is True
    assert zuteilung.neue_grenze_usd == 1.0, "genau ein Wochenbetrag, nicht 40 + 1"
    assert zuteilung.gebuchte_wochen == 1
    assert zuteilung.bis_woche == 1


@pytest.mark.asyncio
async def test_erstzuteilung_ist_kein_jahreswechsel():
    """Ohne Merkposten wird der Verbrauch NICHT genullt.

    Wer hier landet, kann aus der Umstellung vom Monatsmodell kommen und einen echten
    Verbrauch tragen — den stillschweigend zu löschen wäre Datenverlust.
    """
    from app.budget.accrual import plane

    zuteilung = await plane(
        _FakeDb(), "neu",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=None, verbrauch_usd=2.0,
        stichtag=date(2026, 9, 15), cfg=_schuljahr(),
    )

    assert zuteilung.jahreswechsel is False


@pytest.mark.asyncio
async def test_gleiches_schuljahr_loest_keinen_reset_aus():
    """Gegenprobe: Im laufenden Jahr darf nie zurückgesetzt werden."""
    from app.budget.accrual import plane
    from app.db.models import BudgetAccrual

    stand = BudgetAccrual(pseudonym="p", schuljahr="2026/27", letzte_woche=1)
    zuteilung = await plane(
        _FakeDb(stand), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, verbrauch_usd=4.0,
        stichtag=date(2026, 9, 22),   # 2. Woche, die 1. ist gebucht
        cfg=_schuljahr(),
    )

    assert zuteilung.jahreswechsel is False
    assert zuteilung.neue_grenze_usd == 6.0, "aufgestockt, nicht zurückgesetzt"


@pytest.mark.asyncio
async def test_ohne_wochenbetrag_passiert_nichts():
    from app.budget.accrual import plane

    zuteilung = await plane(
        _FakeDb(), "p",
        wochenbetrag_usd=None, aktuelle_grenze_usd=5.0, verbrauch_usd=0.0,
        stichtag=date(2026, 9, 15), cfg=_schuljahr(),
    )

    assert not zuteilung.zu_tun


# ── Der Lauf selbst ─────────────────────────────────────────────────────────────────


def _mock_session(users):
    """`async with AsyncSessionLocal() as db` für den Skript-Lauf."""
    from unittest.mock import AsyncMock, MagicMock

    scalars = MagicMock()
    scalars.all = MagicMock(return_value=users)
    ergebnis = MagicMock()
    ergebnis.scalars = MagicMock(return_value=scalars)

    db = AsyncMock()
    db.execute = AsyncMock(return_value=ergebnis)
    db.get = AsyncMock(return_value=None)   # niemand hat einen Merkposten
    db.add = MagicMock()
    db.commit = AsyncMock()

    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=db)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm, db


def _nutzer(pseudonym, grade=7):
    from unittest.mock import MagicMock

    u = MagicMock()
    u.pseudonym, u.role, u.grade, u.roles = pseudonym, "student", grade, ["student"]
    return u


@pytest.mark.asyncio
async def test_fehler_bei_einer_nutzerin_stoppt_den_lauf_nicht():
    """825 Nutzer, ~40 Läufe: Ein Ausfall darf die übrigen nicht mitreißen.

    Und wichtiger: Für die gescheiterte Nutzerin darf der Merkposten **nicht**
    fortgeschrieben werden — sonst gilt die Woche als gebucht, obwohl die Grenze
    unverändert blieb, und niemand holt sie je nach.
    """
    from unittest.mock import AsyncMock, patch

    from scripts.weekly_budget_accrual import run

    cm, db = _mock_session([_nutzer("p1"), _nutzer("p2")])
    client = AsyncMock()
    client.close = AsyncMock()
    client.get_user = AsyncMock(return_value={"max_budget": 1.0, "spend": 0.5})
    client.update_user_budget = AsyncMock(
        side_effect=[RuntimeError("Proxy weg"), None]
    )

    with patch("scripts.weekly_budget_accrual.AsyncSessionLocal", return_value=cm), \
         patch("scripts.weekly_budget_accrual.get_current_rate", new=AsyncMock(return_value=1.1)), \
         patch("scripts.weekly_budget_accrual.get_budget_for", return_value=0.05), \
         patch("scripts.weekly_budget_accrual.laufendes_schuljahr", return_value=_schuljahr()), \
         patch("scripts.weekly_budget_accrual.LiteLLMClient", return_value=client):
        await run(dry_run=False, stichtag=date(2026, 9, 15), pseudonym_filter=None)

    assert client.update_user_budget.await_count == 2, "p2 wurde trotz Fehler bei p1 bedient"
    assert len(db.add.call_args_list) == 1, "nur für die erfolgreiche Nutzerin gemerkt"
    assert db.add.call_args_list[0].args[0].pseudonym == "p2"
    client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_dry_run_schreibt_nichts():
    from unittest.mock import AsyncMock, patch

    from scripts.weekly_budget_accrual import run

    cm, db = _mock_session([_nutzer("p1")])
    client = AsyncMock()
    client.close = AsyncMock()
    client.get_user = AsyncMock(return_value={"max_budget": 1.0, "spend": 0.5})
    client.update_user_budget = AsyncMock()

    with patch("scripts.weekly_budget_accrual.AsyncSessionLocal", return_value=cm), \
         patch("scripts.weekly_budget_accrual.get_current_rate", new=AsyncMock(return_value=1.1)), \
         patch("scripts.weekly_budget_accrual.get_budget_for", return_value=0.05), \
         patch("scripts.weekly_budget_accrual.laufendes_schuljahr", return_value=_schuljahr()), \
         patch("scripts.weekly_budget_accrual.LiteLLMClient", return_value=client):
        await run(dry_run=True, stichtag=date(2026, 9, 15), pseudonym_filter=None)

    client.update_user_budget.assert_not_awaited()
    db.commit.assert_not_awaited()
    assert not db.add.call_args_list


# ── Neuaufbau nach der Umstellung ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_neuaufbau_verwirft_die_alte_monatsgrenze():
    """Der einzige Fall, in dem gekürzt werden darf.

    Nach der Umstellung trägt `max_budget` einen Monatsbetrag. Die Schutzregel „nie
    kürzen" ließe ihn monatelang stehen — das Wochenmodell wirkte dann gar nicht.
    """
    from app.budget.accrual import plane

    zuteilung = await plane(
        _FakeDb(), "p",
        wochenbetrag_usd=1.0,
        aktuelle_grenze_usd=30.0,     # alter Monatsbetrag
        verbrauch_usd=0.0,
        stichtag=date(2026, 9, 15),
        cfg=_schuljahr(),
        neuaufbau=True,
    )

    assert zuteilung.neue_grenze_usd == 1.0, "aus dem Wochenbetrag neu aufgebaut"


@pytest.mark.asyncio
async def test_regellauf_kuerzt_dieselbe_grenze_nicht():
    """Gegenprobe — ohne das Flag bleibt die Zusicherung bestehen."""
    from app.budget.accrual import plane

    zuteilung = await plane(
        _FakeDb(), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=30.0, verbrauch_usd=0.0,
        stichtag=date(2026, 9, 15), cfg=_schuljahr(),
    )

    assert zuteilung.neue_grenze_usd == 30.0


@pytest.mark.asyncio
async def test_neuaufbau_sperrt_niemanden_aus():
    """Wer schon verbraucht hat, darf durch den Neuaufbau nicht sofort gesperrt werden.

    Bei null anzufangen ergäbe eine Grenze **unter** dem Verbrauch — und bei einem
    Wochenbetrag von wenigen Cent bliebe das für den Rest des Schuljahres so.
    """
    from app.budget.accrual import plane

    zuteilung = await plane(
        _FakeDb(), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=30.0, verbrauch_usd=2.0,
        stichtag=date(2026, 9, 15), cfg=_schuljahr(), neuaufbau=True,
    )

    assert zuteilung.neue_grenze_usd == 3.0, "Verbrauch + eine Woche"
    assert zuteilung.neue_grenze_usd > 2.0, "nutzbar, nicht gesperrt"


@pytest.mark.asyncio
async def test_lauf_nullt_den_verbrauch_nur_beim_jahreswechsel():
    """Die Schnittstelle zum Proxy: `spend=0` darf nur einmal im Jahr mitgehen.

    Sonst wäre die Kostenrechnung manipulierbar, ohne dass es irgendwo auffiele.
    """
    from unittest.mock import AsyncMock, patch

    from app.budget.accrual import Zuteilung
    from scripts.weekly_budget_accrual import run

    cm, _ = _mock_session([_nutzer("p1")])
    client = AsyncMock()
    client.close = AsyncMock()
    client.get_user = AsyncMock(return_value={"max_budget": 40.0, "spend": 39.0})
    client.update_user_budget = AsyncMock()

    def lauf(zuteilung):
        return patch.multiple(
            "scripts.weekly_budget_accrual",
            AsyncSessionLocal=lambda: cm,
            get_current_rate=AsyncMock(return_value=1.0),
            get_budget_for=lambda *a, **k: 1.0,
            laufendes_schuljahr=lambda *_: _schuljahr(),
            LiteLLMClient=lambda: client,
            plane=AsyncMock(return_value=zuteilung),
        )

    with lauf(Zuteilung(1.0, 1, 1, jahreswechsel=True)):
        await run(dry_run=False, stichtag=date(2026, 9, 15), pseudonym_filter=None)
    assert client.update_user_budget.await_args.kwargs["spend"] == 0.0

    client.update_user_budget.reset_mock()
    with lauf(Zuteilung(6.0, 1, 2, jahreswechsel=False)):
        await run(dry_run=False, stichtag=date(2026, 9, 22), pseudonym_filter=None)
    assert client.update_user_budget.await_args.kwargs["spend"] is None


# ─────────────────────────────────────────────────────────────────────────────
# Zuschläge von Hand (0.12, Paket 2, AP1)
#
# Gemessen am 29.09.2026 mit dieser Funktion: Ein am Proxy erhöhtes Limit liegt über dem
# Deckel `verbrauch + vorsprung × wochenbetrag` und friert die Aufstockung ein — sieben
# Wochen ohne Zuwachs. Der Zuschlag war eine Vorauszahlung, keine Zugabe.
# ─────────────────────────────────────────────────────────────────────────────


def _vier_wochen(zusatz):
    """Grenze 3,00 + 5,00 Zuschlag, Verbrauch 0,50 und +0,50 je Woche; vier Läufe."""
    grenze, verbrauch, zuwachs = 3.0 + 5.0, 0.5, []
    for _ in range(4):
        neu = berechne(
            wochenbetrag_usd=1.0, aktuelle_grenze_usd=grenze, verbrauch_usd=verbrauch,
            fehlende_wochen=1, vorsprung=3, zusatz_usd=zusatz,
        )
        zuwachs.append(round(neu - grenze, 4))
        grenze, verbrauch = neu, verbrauch + 0.5
    return zuwachs


def test_ohne_zuschlag_im_deckel_steht_die_aufstockung_still():
    """Der Befund selbst, als Prüfung festgehalten: So verhielt es sich vor 0.12."""
    assert _vier_wochen(zusatz=0.0) == [0.0, 0.0, 0.0, 0.0]


def test_zuschlag_ueberlebt_vier_aufstockungen():
    """Mit dem Zuschlag im Deckel läuft die Aufstockung weiter.

    +0,50 statt +1,00 je Woche ist richtig: Der Deckel bindet wie bei jedem sparsamen
    Konto (Verbrauch +0,50/Woche). Entscheidend ist, dass überhaupt etwas dazukommt.
    """
    assert _vier_wochen(zusatz=5.0) == [0.5, 0.5, 0.5, 0.5]


def test_zuschlag_null_aendert_nichts():
    """Vorgabe 0,0 — bitweise dasselbe Ergebnis wie ohne den Parameter."""
    for grenze, verbrauch in [(5.0, 4.5), (None, 0.0), (3.0, 0.0), (20.0, 18.0)]:
        ohne = berechne(wochenbetrag_usd=1.0, aktuelle_grenze_usd=grenze,
                        verbrauch_usd=verbrauch, fehlende_wochen=1, vorsprung=3)
        mit = berechne(wochenbetrag_usd=1.0, aktuelle_grenze_usd=grenze,
                       verbrauch_usd=verbrauch, fehlende_wochen=1, vorsprung=3,
                       zusatz_usd=0.0)
        assert ohne == mit


@pytest.mark.asyncio
async def test_plane_holt_den_zuschlag_selbst():
    """Aus der Datenbank, nicht als Parameter — ein vergessener Parameter mit Vorgabe
    0,0 sähe genau aus wie „kein Zuschlag"."""
    from app.budget.accrual import plane
    from app.db.models import BudgetAccrual

    from unittest.mock import patch

    stand = BudgetAccrual(pseudonym="p", schuljahr="2026/27", letzte_woche=1)
    # Vorsprung fest auf 3 — mit dem Vorgabewert 5 läge der Deckel auch ohne Zuschlag
    # über der gewachsenen Grenze, und der Test prüfte nichts mehr.
    with patch("app.budget.accrual.vorsprung_wochen", return_value=3):
        zuteilung = await plane(
            _FakeDb(stand, zuschlag=5.0), "p",
            wochenbetrag_usd=1.0, aktuelle_grenze_usd=8.0, verbrauch_usd=0.5,
            stichtag=date(2026, 9, 22), cfg=_schuljahr(),
        )
    assert zuteilung.neue_grenze_usd == 8.5, "ohne Zuschlag im Deckel bliebe es bei 8,0"


@pytest.mark.asyncio
async def test_jahreswechsel_behaelt_den_zuschlag_des_neuen_jahres():
    """⚠️ Wird im September aufgebucht, **bevor** der erste Lauf des Jahres stattfand,
    steht der Betrag schon am Proxy. Der Jahreswechsel setzte die Grenze auf genau einen
    Wochenbetrag zurück — der Zuschlag wäre still verschwunden."""
    from app.budget.accrual import plane
    from app.db.models import BudgetAccrual

    alt = BudgetAccrual(pseudonym="p", schuljahr="2025/26", letzte_woche=38)
    zuteilung = await plane(
        _FakeDb(alt, zuschlag=2.0), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=42.0, verbrauch_usd=39.0,
        stichtag=date(2026, 9, 15), cfg=_schuljahr(),
    )
    assert zuteilung.jahreswechsel is True
    assert zuteilung.neue_grenze_usd == 3.0, "ein Wochenbetrag plus Zuschlag"


@pytest.mark.asyncio
async def test_neuaufbau_verwirft_den_zuschlag_nicht():
    from app.budget.accrual import plane

    zuteilung = await plane(
        _FakeDb(None, zuschlag=5.0), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=100.0, verbrauch_usd=2.0,
        stichtag=date(2026, 9, 15), cfg=_schuljahr(), neuaufbau=True,
    )
    # Auf Verbrauch + Zuschlag aufgesetzt, plus ein Wochenbetrag.
    assert zuteilung.neue_grenze_usd == 8.0


# ── Verfall in den Schultopf (Päckchen AI, Schritt 3) ─────────────────────────


def test_verfall_ist_was_die_kappung_abschneidet():
    from app.budget.accrual import berechne, verfall

    # Grenze 5, Verbrauch 0, Wochenbetrag 1, Vorsprung 5: gewachsen 6, Deckel 5 → 1 verfällt
    neu = berechne(wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, verbrauch_usd=0.0,
                   fehlende_wochen=1, vorsprung=5)
    assert neu == 5.0
    assert verfall(wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, fehlende_wochen=1,
                   neue_grenze_usd=neu) == 1.0


def test_ohne_kappung_verfaellt_nichts():
    from app.budget.accrual import berechne, verfall

    neu = berechne(wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, verbrauch_usd=3.0,
                   fehlende_wochen=1, vorsprung=5)
    assert neu == 6.0
    assert verfall(wochenbetrag_usd=1.0, aktuelle_grenze_usd=5.0, fehlende_wochen=1,
                   neue_grenze_usd=neu) == 0.0


def test_ueber_dem_deckel_verfaellt_der_ganze_zuwachs():
    """Die Grenze sinkt nie; liegt sie schon über dem Deckel, bekommt die Person diese
    Woche nichts — der Wochenbetrag gehört in den Topf."""
    from app.budget.accrual import berechne, verfall

    neu = berechne(wochenbetrag_usd=1.0, aktuelle_grenze_usd=9.0, verbrauch_usd=0.0,
                   fehlende_wochen=2, vorsprung=5)
    assert neu == 9.0
    assert verfall(wochenbetrag_usd=1.0, aktuelle_grenze_usd=9.0, fehlende_wochen=2,
                   neue_grenze_usd=neu) == 2.0


@pytest.mark.asyncio
async def test_plane_liefert_den_verfall():
    from unittest.mock import patch

    from app.budget.accrual import plane
    from app.db.models import BudgetAccrual

    stand = BudgetAccrual(pseudonym="p", schuljahr="2026/27", letzte_woche=1)
    with patch("app.budget.accrual.vorsprung_wochen", return_value=3):
        zuteilung = await plane(
            _FakeDb(stand), "p",
            wochenbetrag_usd=1.0, aktuelle_grenze_usd=3.0, verbrauch_usd=0.0,
            stichtag=date(2026, 9, 22), cfg=_schuljahr(),
        )
    assert zuteilung.neue_grenze_usd == 3.0
    assert zuteilung.verfall_usd == 1.0


@pytest.mark.asyncio
async def test_jahreswechsel_ohne_verfall():
    from app.budget.accrual import plane
    from app.db.models import BudgetAccrual

    alt = BudgetAccrual(pseudonym="p", schuljahr="2025/26", letzte_woche=38)
    zuteilung = await plane(
        _FakeDb(alt), "p",
        wochenbetrag_usd=1.0, aktuelle_grenze_usd=40.0, verbrauch_usd=0.0,
        stichtag=date(2026, 9, 22), cfg=_schuljahr(),
    )
    assert zuteilung.jahreswechsel
    assert zuteilung.verfall_usd == 0.0


# ─────────────────────────────────────────────────────────────────────────────
# Später Jahreswechsel (Q, F3/F4, Jan 22.12.2026)
#
# Bis Q: Grenze = ein Wochenbetrag + Zuschlag, Verbrauch = 0 — kam der erste Lauf des
# Schuljahrs erst in Woche 3, verfiel der Verbrauch seit Schulbeginn, und ein schon
# verbrauchter Zuschlag galt wieder als frei. Jetzt gleicht ein später Wechsel einem
# pünktlichen.
# ─────────────────────────────────────────────────────────────────────────────


async def _wechsel(stichtag, *, startwert, zuschlag=0.0, vorsprung=3):
    from unittest.mock import patch

    from app.budget.accrual import plane
    from app.db.models import BudgetAccrual

    alt = BudgetAccrual(pseudonym="p", schuljahr="2025/26", letzte_woche=38)
    with patch("app.budget.accrual.vorsprung_wochen", lambda: vorsprung):
        return await plane(
            _FakeDb(alt, zuschlag=zuschlag), "p",
            wochenbetrag_usd=1.0, aktuelle_grenze_usd=40.0, verbrauch_usd=39.0,
            stichtag=stichtag, cfg=_schuljahr(), startwert_usd=startwert,
        )


async def test_spaeter_wechsel_bucht_die_versaeumten_wochen():
    z = await _wechsel(date(2026, 9, 28), startwert=1.5)   # Woche 3

    assert z.jahreswechsel and z.gebuchte_wochen == 3 and z.bis_woche == 3
    assert z.neue_grenze_usd == 3.0
    assert z.verbrauch_neu_usd == 1.5, "der Verbrauch seit Schulbeginn verfällt nicht"


async def test_spaeter_wechsel_ist_gedeckelt_wie_der_regellauf():
    """Woche 5, nichts verbraucht, Vorsprung 3: drei Wochenbeträge, zwei verfallen in den Topf."""
    z = await _wechsel(date(2026, 10, 12), startwert=0.0)

    assert z.gebuchte_wochen == 5
    assert z.neue_grenze_usd == 3.0
    assert z.verfall_usd == 2.0


async def test_verbrauchter_zuschlag_gilt_nicht_wieder_als_frei():
    """Zuschlag 2,00 im September, davon schon 2,50 verbraucht (mit einem Wochenbetrag)."""
    z = await _wechsel(date(2026, 9, 15), startwert=2.5, zuschlag=2.0)

    assert z.neue_grenze_usd == 3.0          # Wochenbetrag + Zuschlag
    assert z.verbrauch_neu_usd == 2.5        # frei: 0,50 — bis Q wären es 3,00 gewesen


async def test_puenktlicher_wechsel_wie_bisher():
    z = await _wechsel(date(2026, 9, 15), startwert=None)

    assert z.neue_grenze_usd == 1.0 and z.gebuchte_wochen == 1
    assert z.verbrauch_neu_usd == 0.0 and z.verfall_usd == 0.0


@pytest.mark.asyncio
async def test_lauf_setzt_den_verbrauch_auf_den_startwert():
    """Beim Jahreswechsel geht der Startwert an den Proxy, nicht 0 — und der Trockenlauf holt ihn
    nur, wenn noch Konten auf dem alten Schuljahr stehen."""
    from unittest.mock import AsyncMock, patch

    from app.budget.accrual import Zuteilung
    from app.budget.startwert import Startwerte
    from scripts.weekly_budget_accrual import run

    cm, _ = _mock_session([_nutzer("p1")])
    client = AsyncMock()
    client.close = AsyncMock()
    client.get_user = AsyncMock(return_value={"max_budget": 40.0, "spend": 39.0})
    client.update_user_budget = AsyncMock()
    plane = AsyncMock(return_value=Zuteilung(3.0, 3, 3, jahreswechsel=True, verbrauch_neu_usd=1.5))
    werte = AsyncMock(return_value=Startwerte({"p1": 1.5}, "litellm"))

    with patch.multiple(
        "scripts.weekly_budget_accrual",
        AsyncSessionLocal=lambda: cm,
        get_current_rate=AsyncMock(return_value=1.0),
        get_budget_for=lambda *a, **k: 1.0,
        laufendes_schuljahr=lambda *_: _schuljahr(),
        LiteLLMClient=lambda: client,
        plane=plane,
        zurueckgestellte=AsyncMock(return_value=["p1"]),
        startwerte=werte,
    ):
        await run(dry_run=False, stichtag=date(2026, 9, 28), pseudonym_filter=None)

    assert werte.await_count == 1
    assert plane.await_args.kwargs["startwert_usd"] == 1.5
    assert client.update_user_budget.await_args.kwargs["spend"] == 1.5
