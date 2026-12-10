import logging
from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

logger = logging.getLogger(__name__)

# Pool: Größe, Überlauf und Wartezeit aus der Konfiguration (Plan Chat-DB-Verbindungen).
# `pool_pre_ping`: Eine Verbindung, die PostgreSQL inzwischen geschlossen hat (Neustart der
# Datenbank), wird vor der Benutzung erkannt und ersetzt — statt dass die Anfrage scheitert.
engine = create_async_engine(
    settings.database_url,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_timeout=settings.db_pool_timeout,
    pool_pre_ping=True,
)

# Create async session factory
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False
)

#: Verbindungen für die Buchung der Systemkosten (`app.litellm.systemkonto.verbuche`).
BUCHUNG_POOL = 2

# ⚠️ **Eigener Pool für Buchungen** (Lastprobe 10.12.2026, Befund E). Eine Anfrage, die schon eine
# Verbindung hält, bucht die Kosten ihrer Einbettung oder ihres Klassifikators in einer zweiten.
# Kommt die aus demselben Pool, wartet unter Last jede Anfrage auf eine Verbindung, die eine andere
# hält — bis zum Zeitlimit, dann ist die Buchung verloren. Aus einem eigenen Pool wartet sie
# höchstens hinter anderen Buchungen (je Millisekunden), nie hinter einer Anfrage.
buchung_engine = create_async_engine(
    settings.database_url,
    pool_size=BUCHUNG_POOL,
    max_overflow=0,
    pool_timeout=settings.db_pool_timeout,
    pool_pre_ping=True,
)
BuchungSessionLocal = async_sessionmaker(buchung_engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """Dependency to get async DB session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def freigeben(db: AsyncSession) -> None:
    """Gibt die Verbindung der Sitzung zurück in den Pool, **bevor gewartet wird**.

    Eine Sitzung hält ihre Verbindung vom ersten Lesen bis `commit`/`rollback`. Wartet der Chat
    danach auf das Modell, ein Werkzeug oder einen Klassifikator, hält er sie die ganze Zeit — unter
    Last war der Pool dann nach 15 gleichzeitigen Chats erschöpft (Lastprobe 10.12.2026: HTTP 500
    ab dem 16., verlorene Buchungen). Danach holt die Sitzung beim nächsten Zugriff eine Verbindung
    von selbst wieder.

    Beendet wird mit `commit`: Was bis hierhin geschrieben ist, gilt dann. Ist die Transaktion
    abgebrochen (ein Fehler in einer Anweisung), geht das nicht — dann `rollback`, und das Log sagt
    es. Ohne offene Transaktion tut die Funktion nichts.
    """
    if not db.in_transaction():
        return
    try:
        await db.commit()
    except Exception:
        logger.exception("Transaktion vor dem Warten nicht abschließbar — zurückgerollt")
        await db.rollback()
