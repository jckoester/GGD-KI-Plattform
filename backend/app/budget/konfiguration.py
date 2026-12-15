"""Budget-Stufen in der Datenbank (BY, Stufe B, Schritt 4).

Der Bereich `budget_tiers` lag bisher in `config/budget_tiers.yaml`. Jetzt liegt er als Zeile in
`betreiber_konfiguration` (Schritt 3); `/budget` schreibt die Zeile. Dieses Modul hält das
Modell mit den Vorgaben und die Registrierung. Die Lesefunktionen in `tiers.py` bleiben
dict-basiert und holen sich den Wert von hier.

Die Vorgaben sind die Werte aus `config/budget_tiers.example.yaml` (Entscheidung zu Stufe B).
Eine Frische Installation ohne Zeile und ohne Datei rechnet damit. Der Test
`test_budget_konfiguration.py` prüft, dass beide übereinstimmen.
"""

from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.core.betreiber_konfiguration import Bereich, registriere, wert
from app.core.paths import aufloesen

BEREICH_NAME = "budget_tiers"

#: Wochenbeträge der Jahrgänge in der Vorgabe (Euro je Unterrichtswoche).
VORGABE_JAHRGAENGE: dict[int, float] = {
    5: 0.04, 6: 0.04, 7: 0.04, 8: 0.06, 9: 0.06, 10: 0.08, 11: 0.14, 12: 0.14,
}
VORGABE_LEHRKRAEFTE: float = 0.31


class Stufe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wochenbudget_eur: float = Field(ge=0)


class Nachschlag(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kontingent_je_halbjahr: int = Field(default=5, ge=0)
    schwelle_anteil: float = Field(default=0.15, gt=0, le=1)


class BudgetTiers(BaseModel):
    model_config = ConfigDict(extra="forbid")

    einheiten_je_euro: int = Field(default=10_000, ge=1)
    vorsprung_wochen: int = Field(default=5, ge=1)
    nachschlag: Nachschlag = Field(default_factory=Nachschlag)
    system_anteil: float = Field(default=0.15, ge=0, le=1)
    reserve_wochen: int = Field(default=3, ge=0)
    grades: dict[int, Stufe] = Field(default_factory=lambda: {
        jahrgang: Stufe(wochenbudget_eur=betrag) for jahrgang, betrag in VORGABE_JAHRGAENGE.items()
    })
    roles: dict[str, Stufe] = Field(default_factory=lambda: {
        "teacher": Stufe(wochenbudget_eur=VORGABE_LEHRKRAEFTE),
    })


BEREICH = Bereich(
    name=BEREICH_NAME,
    modell=BudgetTiers,
    datei=lambda: aufloesen(settings.budget_tiers_path),
)
registriere(BEREICH)


def aktuell() -> BudgetTiers:
    """Die Budget-Stufen des Prozesses; ohne Zeile die Vorgaben."""
    geladen = wert(BEREICH_NAME)
    return geladen if geladen is not None else BudgetTiers()
