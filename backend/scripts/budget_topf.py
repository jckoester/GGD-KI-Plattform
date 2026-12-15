#!/usr/bin/env python3
"""
Schultopf ansehen und füllen (Päckchen AI, Teil A).

Seit 0.86 bucht die Verwaltung Reserve und Korrekturen auf /budget (Abschnitt „Schultopf“,
mit Eintrag im Audit-Log). Dieses Skript bleibt für den Betrieb ohne Oberfläche; es schreibt
**kein** Audit-Log. Beträge in **Euro**; gebucht wird in der Währung des Proxys (Umrechnung mit dem
aktuellen Kurs wie überall im Budget).

Die Reserve ist ein fester Betrag je Topf (E25). Orientierung nach der Formel aus dem Plan:
`reserve_wochen` (Vorgabe 3) × Summe der Wochenbeträge aller Personen des Topfs` — `stand` zeigt diesen
Wert für die heute angemeldeten Konten.

Verwendung:
    python scripts/budget_topf.py stand
    python scripts/budget_topf.py reserve --topf schueler --betrag-eur 120 --grund "Haushalt 2027"
    python scripts/budget_topf.py korrektur --topf lehrkraefte --betrag-eur -5 --grund "Fehlbuchung"
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

from app.budget import topf
from app.budget.exchange import get_current_rate
from app.budget.tiers import get_budget_for, reserve_wochen
from app.core.betreiber_konfiguration import beim_start
from app.db.models import PseudonymAudit
from app.db.session import AsyncSessionLocal
from app.planning.calendar import load_school_year



async def stand() -> None:
    schuljahr = load_school_year().schuljahr
    async with AsyncSessionLocal() as db:
        kurs = await get_current_rate(db)
        personen = (await db.execute(select(PseudonymAudit))).scalars().all()
        wochensumme = {t: 0.0 for t in topf.TOEPFE}
        anzahl = {t: 0 for t in topf.TOEPFE}
        for p in personen:
            betrag = get_budget_for(p.roles or [p.role], p.grade) or 0.0
            wochensumme[topf.topf_von(p.role)] += betrag
            anzahl[topf.topf_von(p.role)] += 1
        print(f"Schuljahr {schuljahr} · Kurs {kurs:.4f}")
        reserve_n = reserve_wochen()  # E6, Orientierung — gebucht wird ein fester Betrag (E25)
        for t in topf.TOEPFE:
            s = await topf.stand(db, schuljahr, t)
            print(
                f"  {t:12s} Stand {s / kurs:9.2f} € · {anzahl[t]} Konten · "
                f"Wochensumme {wochensumme[t]:.2f} € · Reserve nach Formel "
                f"{reserve_n} × {wochensumme[t]:.2f} = {reserve_n * wochensumme[t]:.2f} €"
            )


async def buchen(art: str, topf_name: str, betrag_eur: float, grund: str) -> None:
    schuljahr = load_school_year().schuljahr
    async with AsyncSessionLocal() as db:
        kurs = await get_current_rate(db)
        topf.buchen(
            db, schuljahr=schuljahr, topf=topf_name, art=art,
            betrag_usd=round(betrag_eur * kurs, 6), grund=grund,
        )
        await db.commit()
        neu = await topf.stand(db, schuljahr, topf_name)
    print(f"{art} {betrag_eur:.2f} € in {topf_name} gebucht · Stand jetzt {neu / kurs:.2f} €")


async def mit_konfiguration(lauf):
    """Budget-Stufen aus der Datenbank holen (Schritt 4), dann den Befehl ausführen."""
    await beim_start(AsyncSessionLocal)
    return await lauf


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="befehl", required=True)
    sub.add_parser("stand", help="Topfstände und Reserve nach Formel zeigen")
    for art in ("reserve", "korrektur"):
        s = sub.add_parser(art)
        s.add_argument("--topf", choices=topf.TOEPFE, required=True)
        s.add_argument("--betrag-eur", type=float, required=True)
        s.add_argument("--grund", required=True)
    args = p.parse_args()
    if args.befehl == "stand":
        asyncio.run(mit_konfiguration(stand()))
    else:
        try:
            asyncio.run(mit_konfiguration(buchen(args.befehl, args.topf, args.betrag_eur, args.grund)))
        except ValueError as e:
            raise SystemExit(str(e))


if __name__ == "__main__":
    main()
