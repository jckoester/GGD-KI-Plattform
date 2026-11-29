"""Widerspruch nach Art. 21 DSGVO: Sperre über eine Gruppe im Schulkonto (0.72, Päckchen BP).

**Ablauf.** Der Widerspruch läuft über die Schule, nicht über die Plattform (F1): Die Verwaltung
des Schulkontos nimmt die Person in eine der Gruppen aus `sso.widerspruch_gruppen` auf
(`config/auth.yaml`). Bei der nächsten Anmeldung erkennt die Plattform die Gruppe, **bevor** sie
ein Konto anlegt oder aktualisiert, und

1. löscht den Bestand zum Pseudonym, beim Proxy und lokal. Konversationen mit einem noch
   schützenden Krisen-Flag bleiben bis zum Ende ihrer Frist (F3 b);
2. weist die Anmeldung ab und zeigt die Seite `/access-disabled` (F5).

Alte Sitzungen anderer Geräte enden mit, weil eine Sitzung ohne Kontozeile nicht mehr gilt
(`JwtService.is_revoked`). Niemand muss dafür ein Pseudonym einer Person zuordnen.

**Grenze:** Die Plattform erfährt die Gruppe nur bei einer Anmeldung. Bis dahin läuft eine
bestehende Sitzung weiter (höchstens 30 Tage).

**Audit-Log:** `auth.account_objection`, **ohne** Pseudonym. Sonst bliebe genau das zurück, was
gelöscht werden soll. Es steht nur da, ob ein Konto vorhanden war.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PseudonymAudit

logger = logging.getLogger(__name__)

#: Kennung der Abweisung — Ziel des Callbacks und `detail` beim direkten Login.
ZUGANG_ABGESCHALTET = "zugang_abgeschaltet"
SEITE = "/access-disabled"


def hat_widersprochen(sso_groups: list[str], widerspruch_gruppen: list[str]) -> bool:
    """Ist die Person in einer der Widerspruchsgruppen? Exakt, ohne Groß- und Kleinschreibung."""
    if not widerspruch_gruppen:
        return False
    gesucht = {g.strip().casefold() for g in widerspruch_gruppen if g and g.strip()}
    return any(g.casefold() in gesucht for g in sso_groups or [])


async def widerspruch_vollziehen(
    db: AsyncSession, pseudonym: str, *, jetzt: datetime | None = None, client=None,
) -> bool:
    """Bestand zum Pseudonym löschen, außer geschützten Krisen-Konversationen. → Konto war da?

    Ohne Konto (erster Login nach dem Widerspruch, oder schon gelöscht) passiert nichts außer
    dem Audit-Eintrag. Ein Fehler der lokalen Löschung wird geloggt und **weitergeworfen**: Die
    Anmeldung bleibt dann trotzdem abgewiesen (die aufrufende Stelle fängt ihn).
    """
    from app.chat.image_store import unlink_paths
    from app.core.audit import audit_getrennt
    from app.datenschutz.kontoloeschung import loesche_konto_beim_proxy, loesche_konto_lokal

    jetzt = jetzt or datetime.now(timezone.utc)
    konto = await db.get(PseudonymAudit, pseudonym)
    if konto is not None:
        eigener_client = client is None
        if eigener_client:
            from app.litellm.client import LiteLLMClient

            client = LiteLLMClient()
        try:
            await loesche_konto_beim_proxy(client, pseudonym, konto.litellm_key)
        finally:
            if eigener_client:
                await client.close()
        try:
            pfade = await loesche_konto_lokal(db, pseudonym, krisenschutz_zum=jetzt)
            await db.commit()
        except Exception:
            await db.rollback()
            logger.exception("Widerspruch: lokale Löschung fehlgeschlagen")
            raise
        unlink_paths(pfade)
    await audit_getrennt("auth", "account_objection", daten={"konto_vorhanden": konto is not None})
    return konto is not None
