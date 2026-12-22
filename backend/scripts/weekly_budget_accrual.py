#!/usr/bin/env python3
"""
Wöchentliche Aufstockung der Budget-Obergrenzen (Wochenmodell, 08/2026).

Hebt für jede Nutzerin ``max_budget`` am LiteLLM-User um den konfigurierten Wochenbetrag
an — gedeckelt auf ``vorsprung_wochen`` Wochenbeträge über dem tatsächlichen Verbrauch.
Der Verbrauch wird **nicht** zurückgesetzt; er läuft das Schuljahr durch.

Der Lauf ist **idempotent**: Zweimal in derselben Unterrichtswoche ausgeführt bucht er
einmal. Fällt er aus, holt der nächste Lauf die fehlenden Wochen nach — begrenzt durch
denselben Vorsprung, ein ausgefallener Cron ist also kein Freibrief.

In Ferienwochen teilt er nichts zu.

Danach schließt er die Wochenstatistik der letzten Wochen ab (Verbrauch je Woche und Stufe,
ohne Pseudonym; `app/budget/wochenstatistik.py`) — auch in den Ferien.

Zuletzt prüft er als **Wächter** die Budget-Invariante (seit 0.86, `app/budget/invariante.py`):
Verbrauch + offene Guthaben + künftige Sockel + Topfstand ≤ Haushaltsansatz, je Topf. Die offenen
Guthaben summiert er aus den Grenzen und Verbräuchen, die er ohnehin von jeder Person liest. Ist
sie verletzt, meldet er es (Betrieb, Mail an OPS_NOTIFY_TO, /budget) — ändern tut er nichts.

**Zum Schuljahreswechsel** beginnt die Zählung von vorn: Beim ersten Lauf eines neuen
Schuljahres (erkannt am `schuljahr`-Feld des Merkpostens) werden Obergrenze **und
Verbrauch** neu gesetzt. Reste wandern also nicht ins nächste Schuljahr — das ist die
Zusage, die auch in der Admin-Oberfläche steht. Es ist der einzige Reset im ganzen Modell
und braucht keinen eigenen Lauf. Seit Q (22.12.2026) gleicht ein später erster Lauf einem
pünktlichen: Der Verbrauch steht danach auf dem Verbrauch seit Schuljahresbeginn
(`app/budget/startwert.py`), und alle Unterrichtswochen bis zum Stichtag sind gebucht. Der
Trockenlauf zeigt beides je Konto.

Verwendung:
    python scripts/weekly_budget_accrual.py
    python scripts/weekly_budget_accrual.py --dry-run
    python scripts/weekly_budget_accrual.py --stichtag 2026-11-10
    python scripts/weekly_budget_accrual.py --pseudonym <pseudonym>
    python scripts/weekly_budget_accrual.py --neuaufbau   # einmalig nach der Umstellung
"""
import argparse
import asyncio
import logging
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

from app.budget import haushalt, invariante, topf, wochenstatistik
from app.budget.accrual import merke, plane, zurueckgestellte
from app.budget.startwert import startwerte
from app.budget.sperre import sperre
from app.budget.exchange import get_current_rate
from app.budget.tiers import get_budget_for, vorsprung_wochen
from app.core.betreiber_konfiguration import mit_konfiguration
from app.db.models import BudgetAccrual, PseudonymAudit
from app.db.session import AsyncSessionLocal
from app.litellm.client import LiteLLMClient
from app.planning.calendar import (
    in_den_sommerferien,
    laufendes_schuljahr,
    load_school_year,
    stichtag_einstellung,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


async def run(*, dry_run: bool, stichtag: date, pseudonym_filter: str | None,
              neuaufbau: bool = False) -> None:
    # Das Schuljahr des Stichtags, nicht das von heute (Q, Schritt 7): Ein Probelauf mit
    # `--stichtag` im kommenden Jahr rechnete sonst mit dem laufenden Kalender und meldete
    # „außerhalb“, obwohl das neue Jahr eingetragen ist. Ohne `--stichtag` dasselbe wie bisher.
    cfg = laufendes_schuljahr(stichtag)
    counters: dict[str, int] = defaultdict(int)
    # Offene Guthaben je Topf (Grenze − Verbrauch nach diesem Lauf) für den Wächter.
    offen_usd: dict[str, float] = defaultdict(float)

    def guthaben(user, grenze, verbrauch) -> None:
        if grenze is not None:  # ohne Grenze: unbegrenzt, gehört in keinen Ansatz
            offen_usd[topf.topf_von(user.role)] += max(0.0, grenze - (verbrauch or 0.0))

    async with AsyncSessionLocal() as db:
        eur_usd = await get_current_rate(db)
        stmt = select(PseudonymAudit)
        if pseudonym_filter:
            stmt = stmt.where(PseudonymAudit.pseudonym == pseudonym_filter)
        users = (await db.execute(stmt)).scalars().all()

        logger.info(
            "Schuljahr %s · Stichtag %s · Kurs %.4f · Vorsprung %d Wochen · %d Nutzer",
            cfg.schuljahr, stichtag, eur_usd, vorsprung_wochen(), len(users),
        )

        # Einmal je Lauf, nicht je Nutzer:in: Bei sieben Konten wären es sieben gleiche
        # Zeilen, und die Warnung ginge in der eigenen Wiederholung unter.
        if (stichtag < cfg.beginn or stichtag > cfg.ende) and in_den_sommerferien(
            cfg, stichtag, stichtag_einstellung()
        ):
            # Sommer zwischen zwei Schuljahren (Q): Normalbetrieb, nur ein Hinweis.
            logger.info(
                "Sommerferien: Der Stichtag %s liegt außerhalb des Schuljahres %s (%s – %s). "
                "Bis zum ersten Schultag wird nichts zugeteilt; die Konten behalten ihre "
                "Grenzen.",
                stichtag, cfg.schuljahr, cfg.beginn, cfg.ende,
            )
        elif stichtag < cfg.beginn or stichtag > cfg.ende:
            logger.warning(
                "Der Stichtag %s liegt AUSSERHALB des konfigurierten Schuljahres %s "
                "(%s – %s). Es wird nichts zugeteilt — und zwar bei jedem Lauf, bis "
                "die Ferienseite das laufende Schuljahr führt. Die Konten "
                "behalten so lange ihre bisherigen Obergrenzen, und der "
                "Jahreswechsel-Reset löst nicht aus (er hängt am Wechsel des "
                "Schuljahres). Vorgehen: docs/runbooks/schuljahreswechsel.md",
                stichtag, cfg.schuljahr, cfg.beginn, cfg.ende,
            )

        montag = wochenstatistik.montag_von(stichtag)
        client = LiteLLMClient()
        try:
            # Startwerte für den Jahreswechsel (Q, F3): einmal je Lauf, und nur, wenn noch Konten
            # auf einem früheren Schuljahr stehen. Ein Aufruf bei LiteLLM für alle Konten.
            werte = None
            if cfg.beginn <= stichtag <= cfg.ende and await zurueckgestellte(db, cfg.schuljahr):
                werte = await startwerte(db, client, cfg.beginn, stichtag)
                logger.info(
                    "Jahreswechsel: Verbrauch seit %s aus %s (%d Konten mit Verbrauch)",
                    cfg.beginn, werte.quelle, len(werte.je_konto),
                )
            for user in users:
                counters["total"] += 1
                roles = user.roles or [user.role]
                betrag_eur = get_budget_for(roles, user.grade)
                if not betrag_eur:
                    counters["ohne_budget"] += 1
                    continue
                betrag_usd = betrag_eur * eur_usd

                # Sperre je Person (E24): Ein Nachschlag oder Zuschlag zwischen Lesen und
                # Setzen der Grenze ginge sonst verloren. Sie fällt mit dem Commit am Ende
                # dieser Person — deshalb wird je Person committet, nicht erst am Ende des
                # Laufs; ein Klick auf „Nachschlag“ wartete sonst Minuten.
                if not dry_run:
                    await sperre(db, user.pseudonym)
                try:
                    try:
                        # Der Ist-Stand kommt vom Proxy, nicht aus unserer DB: Er ist die
                        # Quelle für Verbrauch UND Grenze, und beide können sich zwischen
                        # zwei Läufen geändert haben (Admin-Eingriff, Bild-Aufrufe).
                        info = await client.get_user(user.pseudonym) or {}
                        zuteilung = await plane(
                            db,
                            user.pseudonym,
                            wochenbetrag_usd=betrag_usd,
                            aktuelle_grenze_usd=info.get("max_budget"),
                            verbrauch_usd=info.get("spend") or 0.0,
                            stichtag=stichtag,
                            cfg=cfg,
                            neuaufbau=neuaufbau,
                            startwert_usd=werte.von(user.pseudonym) if werte else None,
                        )
                    except Exception:
                        logger.exception("Zuteilung nicht planbar pseudonym=%s", user.pseudonym)
                        counters["fehler"] += 1
                        continue

                    if not zuteilung.zu_tun:
                        counters[zuteilung.grund or "nichts zu tun"] += 1
                        guthaben(user, info.get("max_budget"), info.get("spend"))
                        continue

                    # Nach dem Lauf: neue Grenze; beim Jahreswechsel steht der Verbrauch auf dem
                    # Startwert, dem Verbrauch seit Schuljahresbeginn (Q).
                    verbrauch_danach = (
                        zuteilung.verbrauch_neu_usd if zuteilung.jahreswechsel else info.get("spend")
                    )

                    if dry_run:
                        logger.info(
                            "[dry-run] %s: %.4f → %.4f (%d Woche(n), bis KW-Index %s, Verfall %.4f)%s",
                            user.pseudonym, info.get("max_budget") or 0.0,
                            zuteilung.neue_grenze_usd, zuteilung.gebuchte_wochen,
                            zuteilung.bis_woche, zuteilung.verfall_usd,
                            f"  ⟲ Schuljahreswechsel, Verbrauch {info.get('spend') or 0.0:.4f} → "
                            f"{zuteilung.verbrauch_neu_usd:.4f}"
                            if zuteilung.jahreswechsel else "",
                        )
                        counters["gebucht"] += 1
                        if zuteilung.jahreswechsel:
                            counters["jahreswechsel"] += 1
                        guthaben(user, zuteilung.neue_grenze_usd, verbrauch_danach)
                        continue

                    try:
                        await client.update_user_budget(
                            user.pseudonym, zuteilung.neue_grenze_usd,
                            # Der einzige Anlass, den Verbrauchszähler anzufassen.
                            spend=zuteilung.verbrauch_neu_usd if zuteilung.jahreswechsel else None,
                        )
                    except Exception:
                        # Merkposten NICHT fortschreiben — sonst gilt die Woche als gebucht,
                        # obwohl die Grenze unverändert ist, und niemand holt sie nach.
                        logger.exception("Aufstockung fehlgeschlagen pseudonym=%s", user.pseudonym)
                        counters["fehler"] += 1
                        guthaben(user, info.get("max_budget"), info.get("spend"))
                        continue

                    await merke(
                        db, user.pseudonym,
                        bis_woche=zuteilung.bis_woche, schuljahr=cfg.schuljahr,
                    )
                    # Verfall in den Schultopf und die Wochenstatistik — in derselben
                    # Transaktion wie der Merkposten: kein Verlust bei Abbruch, kein
                    # doppelter Verfall bei Wiederholung („diese Woche bereits gebucht“).
                    if zuteilung.verfall_usd > 0:
                        await topf.verfall_buchen(
                            db, schuljahr=cfg.schuljahr, topf=topf.topf_von(user.role),
                            montag=montag, betrag_usd=zuteilung.verfall_usd,
                        )
                        await wochenstatistik.verfall_addieren(
                            db, montag, wochenstatistik.gruppe_von(user.role, user.grade),
                            zuteilung.verfall_usd,
                        )
                        counters["verfall_cent"] += round(zuteilung.verfall_usd * 100)
                    counters["gebucht"] += 1
                    if zuteilung.jahreswechsel:
                        counters["jahreswechsel"] += 1
                    guthaben(user, zuteilung.neue_grenze_usd, verbrauch_danach)
                finally:
                    if not dry_run:
                        await db.commit()
        finally:
            await client.close()

        if not dry_run:
            await db.commit()

        # Wochenstatistik (Päckchen AI): unabhängig davon, ob in dieser Woche zugeteilt
        # wurde — auch in den Ferien wird verbraucht. Nur im vollen Lauf; ein Lauf für
        # eine einzelne Person ist ein Eingriff, kein Abschluss.
        if not dry_run and not pseudonym_filter:
            try:
                zeilen = await wochenstatistik.abschliessen(
                    db,
                    stichtag - timedelta(weeks=wochenstatistik.NACHLAUF_WOCHEN),
                    stichtag,
                )
                await db.commit()
                counters["wochenstatistik_zeilen"] = zeilen
            except Exception:
                await db.rollback()
                logger.exception("Wochenstatistik nicht abgeschlossen")
                counters["fehler"] += 1

        # Wächter (E36): nur im vollen Lauf — ein Lauf für eine Person kennt nicht alle Guthaben.
        if not pseudonym_filter:
            try:
                await _waechter(db, stichtag, eur_usd, cfg.schuljahr, offen_usd,
                                unvollstaendig=counters["fehler"], dry_run=dry_run)
            except Exception:
                await db.rollback()
                logger.exception("Budget-Invariante nicht geprüft")
                counters["fehler"] += 1

    logger.info(
        "weekly_budget_accrual done total=%d gebucht=%d ohne_budget=%d fehler=%d %s",
        counters["total"], counters["gebucht"], counters["ohne_budget"],
        counters["fehler"],
        " ".join(
            f"{k}={v}" for k, v in sorted(counters.items())
            if k not in {"total", "gebucht", "ohne_budget", "fehler"}
        ),
    )


async def _waechter(db, stichtag: date, eur_usd: float, schuljahr: str,
                    offen_usd: dict[str, float], *, unvollstaendig: int, dry_run: bool) -> None:
    """Prüft die Invariante, schreibt den Stand für Betrieb und /budget, meldet eine Verletzung."""
    from datetime import datetime, timezone

    from app.betrieb.laeufe import status_verzeichnis
    from app.betrieb.meldung import melde_budget

    lagen = await haushalt.bremslagen(db, stichtag, eur_usd, frisch=True)
    topf_eur = {t: await topf.stand(db, schuljahr, t) / eur_usd for t in topf.TOEPFE}
    pruefung = invariante.rechnen(
        lagen=lagen, offen_eur={t: v / eur_usd for t, v in offen_usd.items()}, topf_eur=topf_eur,
        geprueft_am=datetime.now(timezone.utc), haushaltsjahr=haushalt.haushaltsjahr(stichtag),
        unvollstaendig=unvollstaendig,
    )
    if not pruefung.eingetragen:
        logger.info("Budget-Invariante: kein Haushaltsansatz %d — nicht geprüft", pruefung.haushaltsjahr)
    for t in pruefung.toepfe:
        (logger.warning if t.verletzt else logger.info)(
            "Budget-Invariante %s: zugesagt %.2f € (Verbrauch %.2f, offen %.2f, künftig %.2f, "
            "Topf %.2f) gegen Posten %.2f € → %s",
            t.topf, t.zusagen_eur, t.verbraucht_eur, t.offen_eur, t.ausstehend_eur, t.topf_eur,
            t.posten_eur, "VERLETZT" if t.verletzt else "eingehalten",
        )
    if dry_run:
        return
    verzeichnis = status_verzeichnis()
    invariante.schreibe(verzeichnis, pruefung)
    if pruefung.problem:
        await melde_budget(verzeichnis, pruefung)


async def _umstellung_bereits_gelaufen() -> bool:
    """Gibt es für das laufende Schuljahr schon Merkposten?

    `merke()` schreibt je Nutzerin einen `budget_accrual`-Eintrag mit Schuljahr, sobald
    der Proxy eine Zuteilung bestätigt hat. Existiert davon einer für das aktuelle
    Schuljahr, hat die Umstellung stattgefunden — dann ist `--neuaufbau` nicht mehr der
    einmalige Sonderfall, für den er gedacht ist.

    Bewusst „irgendeiner", nicht „alle": Nach einem abgebrochenen Lauf wäre eine
    Vollständigkeitsprüfung die falsche Frage. Wer nachziehen will, nimmt den Regellauf —
    der holt fehlende Wochen von selbst nach.
    """
    async with AsyncSessionLocal() as db:
        schuljahr = load_school_year().schuljahr
        treffer = await db.scalar(
            select(BudgetAccrual.pseudonym)
            .where(BudgetAccrual.schuljahr == schuljahr)
            .limit(1)
        )
    return treffer is not None


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dry-run", action="store_true", help="nur zeigen, nichts schreiben")
    p.add_argument("--stichtag", type=date.fromisoformat, default=None,
                   help="Datum der Zuteilung (Default: heute)")
    p.add_argument("--pseudonym", default=None, help="nur diese Nutzerin")
    p.add_argument(
        "--neuaufbau", action="store_true",
        help="Obergrenzen aus den Wochenbeträgen NEU setzen statt aufzustocken. "
             "Einmalig nach der Umstellung vom Monatsmodell — verwirft dabei die alte "
             "Grenze, die sonst als schützenswert gälte.",
    )
    p.add_argument(
        "--trotzdem", action="store_true",
        help="--neuaufbau auch dann ausführen, wenn die Umstellung bereits gelaufen ist.",
    )
    args = p.parse_args()

    if args.neuaufbau:
        if asyncio.run(_umstellung_bereits_gelaufen()) and not args.trotzdem:
            logger.error(
                "Die Umstellung ist für dieses Schuljahr bereits gelaufen — "
                "--neuaufbau wird NICHT wiederholt.\n"
                "\n"
                "Ein zweiter Lauf setzt die Grenze auf `Verbrauch + 1 Wochenbetrag` und "
                "verwirft dabei den angesparten Vorsprung. Der Verbrauch wächst, die "
                "Grenze zieht nach — es sieht aus, als erhöhe sich das Budget von selbst.\n"
                "\n"
                "Im Regelbetrieb genügt der wöchentliche Lauf OHNE Schalter; er stockt auf "
                "und kürzt nie. Wer es wirklich braucht: --neuaufbau --trotzdem."
            )
            raise SystemExit(1)

        logger.warning(
            "NEUAUFBAU: bestehende Obergrenzen werden verworfen und aus den "
            "Wochenbeträgen neu gesetzt. Nur nach der Umstellung vom Monatsmodell."
        )

    asyncio.run(mit_konfiguration(run(
        dry_run=args.dry_run,
        stichtag=args.stichtag or date.today(),
        pseudonym_filter=args.pseudonym,
        neuaufbau=args.neuaufbau,
    )))


if __name__ == "__main__":
    main()
