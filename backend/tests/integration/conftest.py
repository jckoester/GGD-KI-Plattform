"""Fixtures für Integrationstests.

Erwartet eine laufende PostgreSQL-Instanz mit pgvector.
Verbindungs-URL aus TEST_DATABASE_URL (Umgebungsvariable oder .env).

Beispiel:
  TEST_DATABASE_URL=postgresql+asyncpg://postgres:password@localhost:5432/ggd_ki_test
"""

import os
from collections.abc import AsyncIterator

import psycopg2
import psycopg2.extensions
import pytest
import pytest_asyncio
from sqlalchemy import text as sa_text
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

load_dotenv()

# Inline-Embeddings in Tests global deaktivieren: In der Testumgebung läuft kein
# LiteLLM-Proxy; der Embedding-Aufruf würde fehlschlagen und 'embedding_error' in
# die Knoten-Metadaten schreiben (verfälscht Tests, z. B. Metadaten-Vergleiche).
# Früh genug (Modulimport der conftest), bevor App-Module/Seeds Knoten anlegen.
# Der Batch-Service backfill_embeddings bleibt unberührt (Tests mocken dort gezielt).
from app.config import settings as _settings
_settings.embeddings_enabled = False
# Ebenso die Begriffsvorschläge (0.18): Nach jedem `update_lesson_phases` liefe sonst ein
# echter Modellaufruf im Hintergrund. Tests, die ihn brauchen, setzen das Modell selbst.
_settings.begriffe_model = ""
# Ebenso der Hilfe-Abgleich beim Start (0.69): Er legte sonst rund 230 Knoten in jede Test-DB,
# deren Zählungen Tests nicht erwarten. `test_hilfe_abgleich.py` ruft ihn ausdrücklich.
_settings.hilfe_abgleich = False

# OID des PostgreSQL-Typs `uuid`. psycopg2 liefert solche Spalten standardmäßig als
# `str`; erst ein registrierter Typadapter macht `uuid.UUID` daraus.
_UUID_OID = 2950


@pytest.fixture(autouse=True)
def _drossel_frisch():
    """Jeder Test startet mit leerem Drosselzähler (BX Teil 1: Schülerlimit ist 10/min).

    Der Zähler ist prozessweit; ohne Reset summieren sich Anfragen derselben Testperson über
    mehrere Tests, und ein Test scheitert mit 429, der für sich allein gar nicht drosselt.
    """
    from app.ratelimit import store

    store.reset()
    yield
    store.reset()


@pytest.fixture(autouse=True)
def _cron_status_im_tmp(monkeypatch, tmp_path_factory):
    """Statusdateien der Läufe (0.76) und der Stand des Budget-Wächters (0.86) landen je Test
    in einem eigenen Verzeichnis, nie in `data/cron_status/`. Sonst schriebe jeder Test, der
    den Montagslauf ausführt, `_budget_invariante.json` des Entwicklungsrechners — und der
    System-Status zeigte danach Testwerte."""
    from app.config import settings

    monkeypatch.setattr(settings, "cron_status_dir", str(tmp_path_factory.mktemp("cron_status")))


@pytest.fixture(autouse=True)
def _loeschprotokoll_im_tmp(monkeypatch, tmp_path_factory):
    """Das Löschprotokoll (0.73) schreibt in ein Verzeichnis je Test, nie nach `data/`.

    Sonst legten Tests, die Chats, Produkte oder Zugänge löschen, Dateien mit Test-Pseudonymen
    im Löschprotokoll des Entwicklungsrechners ab."""
    from app.config import settings

    monkeypatch.setattr(settings, "loeschprotokoll_dir", str(tmp_path_factory.mktemp("loeschprotokoll")))


@pytest_asyncio.fixture(autouse=True)
async def _app_engine_je_test():
    """Die Engine der App (`app.db.session.engine`) lebt für den ganzen Lauf, jeder Test hat aber
    eine eigene Event-Loop. Verbindungen, die ein Test im Pool zurücklässt, gehören danach zu einer
    beendeten Loop; der Ping vor der Benutzung (`pool_pre_ping`, seit 10.12.2026) traf sie und
    hinterließ „coroutine 'Connection._cancel' was never awaited“. Nach jedem Test leeren — auch
    den Buchungspool."""
    yield
    from app.db.session import buchung_engine, engine
    await engine.dispose()
    await buchung_engine.dispose()


@pytest.fixture(autouse=True)
def _frische_haushaltsbremse():
    """Die Bremslage (0.86) liegt zehn Minuten im Speicher — jeder Test rechnet neu."""
    from app.budget import haushalt
    haushalt.zwischenspeicher_leeren()
    yield
    haushalt.zwischenspeicher_leeren()


@pytest.fixture(autouse=True)
def _frischer_namensindex():
    """Der Namensindex der Begriffsnennung (0.16) liegt 60 s im Speicher. Ohne Verwerfen
    sähe ein Test die Knoten des vorigen — und seine eigenen, eben angelegten, nicht."""
    from app.context import nennung
    nennung.verwerfen()
    yield
    nennung.verwerfen()


@pytest.fixture(autouse=True)
def _kein_globaler_uuid_adapter():
    """Wacht darüber, dass niemand den UUID-Adapter prozessweit registriert.

    `psycopg2.extras.register_uuid(conn)` sieht aus wie „für diese eine Verbindung", ist
    es aber nicht: Die Signatur lautet `register_uuid(oids=None, conn_or_curs=None)` — die
    Verbindung landet im **ersten** Parameter, und registriert wird **global**. Danach
    liefern `uuid`-Spalten in *allen* folgenden Tests `uuid.UUID` statt `str`.

    Das ist eine Kopplung zwischen Testdateien, und sie zeigt sich als „läuft allein grün,
    im Gesamtlauf rot" (gemessen am 22.09.2026 an `test_slot_neuaufbau.py`) — also als
    Fehler dort, wo er **nicht** verursacht wurde. Der Wächter prüft **nach** jedem Test:
    Wer registriert, fällt selbst auf.
    """
    yield
    assert _UUID_OID not in psycopg2.extensions.string_types, (
        "Der UUID-Typadapter wurde prozessweit registriert. Vermutlich "
        "`psycopg2.extras.register_uuid(conn)` — das Argument gehört nach "
        "`conn_or_curs=conn`, sonst gilt die Registrierung global und alle folgenden "
        "Tests bekommen `uuid.UUID` statt `str`."
    )


# Pseudonyme der Test-Nutzer
TEACHER1_PSEUDO = "teacher1-pseudo"
TEACHER2_PSEUDO = "teacher2-pseudo"
STUDENT_PSEUDO = "student1-pseudo"


def _get_test_db_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        raise RuntimeError(
            "TEST_DATABASE_URL ist nicht gesetzt. "
            "Bitte in .env oder als Umgebungsvariable setzen:\n"
            "  TEST_DATABASE_URL=postgresql+asyncpg://postgres:pw@localhost:5432/ggd_ki_test"
        )
    return url


@pytest.fixture(scope="session")
def db_url() -> str:
    """Asyncpg-URL der Test-Datenbank (aus TEST_DATABASE_URL)."""
    return _get_test_db_url()


@pytest.fixture(scope="session")
def run_migrations(db_url):
    """Setzt das Schema der Test-DB zurück und spielt alle Migrationen durch.

    Der Schema-Reset (DROP/CREATE) zu Session-Beginn garantiert eine saubere DB pro
    Test-Lauf und verhindert Pollution durch committende, nicht-idempotente Session-
    Seeds (z. B. seed_phase4_data mit festen IDs), die sonst Folgeläufe mit
    Duplicate-Key brechen lassen.
    """
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    sync_url = db_url.replace("postgresql+asyncpg://", "postgresql://")
    # Sicherheitsnetz: niemals eine Nicht-Test-DB zurücksetzen.
    db_name = sync_url.rsplit("/", 1)[-1].split("?", 1)[0].lower()
    if "test" not in db_name:
        raise RuntimeError(
            f"Schema-Reset abgelehnt: TEST_DATABASE_URL zeigt nicht auf eine Test-DB "
            f"('test' im DB-Namen erwartet, gefunden: '{db_name}')."
        )

    # Treiber ausdrücklich: SQLAlchemy 2.1 nimmt für `postgresql://` psycopg 3 statt psycopg2 — das
    # ist nicht installiert (frische Installation ab 2.1, Prod-Image; Dev hatte 2.0).
    engine = create_engine(sync_url.replace("postgresql://", "postgresql+psycopg2://", 1))
    with engine.connect() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
        connection.commit()
    with engine.connect() as connection:
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.attributes["connection"] = connection
        command.upgrade(alembic_cfg, "head")
    engine.dispose()
    return sync_url


# Sequenzen auf den Bestand nachziehen.
#
# ⚠️ **Warum das nötig ist.** Viele Tests fügen mit **expliziten** IDs ein
# (`INSERT INTO subjects (id, …) VALUES (100, …)`, bis hinauf zu 9512). Postgres zieht
# die Sequenz dabei nicht nach. Ein späterer Test, der dieselbe Tabelle **ohne** ID
# befüllt, bekommt irgendwann genau die schon vergebene Nummer — und scheitert mit
# `duplicate key value violates unique constraint`.
#
# Der Fehler trifft dann eine unbeteiligte Datei und hängt an der Reihenfolge der Tests.
# Aufgetreten am 19.09.2026: ein neuer Test legte ein Fach an, woraufhin
# `test_schema.py::test_subject_crud` brach — allein im Gesamtlauf, nie einzeln.
#
# Deshalb je Test, nicht je Sitzung: Der Schaden entsteht *während* des Laufs, nicht
# beim Aufsetzen. Gemessen rund 8 ms.
#
# ⚠️ **Untergrenze 100 000** (02.11.2026). Nachziehen auf `max(id)` hilft nur, wenn die feste
# ID zuerst da ist. Umgekehrt nicht: Rund zehn Testdateien setzen feste IDs zwischen 332 und
# 861 mit `ON CONFLICT DO NOTHING`. Im Gesamtlauf erreichte die Sequenz 720, bevor der
# Token-Test seine Gruppe 720 einsetzen wollte — sie war schon eine fremde Gruppe, mit
# Lehrkraft 1 als Schülerin, und der Test bekam zu Recht 403. Fortlaufende IDs beginnen
# deshalb oberhalb aller festen.
_SEQUENZEN_NACHZIEHEN = """
DO $$
DECLARE r record; s text;
BEGIN
  FOR r IN
    SELECT table_name FROM information_schema.columns
    WHERE table_schema = 'public' AND column_name = 'id'
  LOOP
    s := pg_get_serial_sequence(format('public.%I', r.table_name), 'id');
    IF s IS NOT NULL THEN
      -- Nur vorwärts (0.51): Mit `max(id)` allein fiel die Folge zurück, sobald die Zeile
      -- mit der höchsten ID gelöscht war; der nächste Lauf vergab ihre ID neu, und das
      -- Audit-Log (nur anhängen) trug zu ihr noch die Ereignisse des Vorgängers.
      EXECUTE format(
        'SELECT setval(%L, GREATEST(COALESCE((SELECT max(id) FROM public.%I), 0), 100000, '
        '(SELECT last_value FROM %s)))',
        s, r.table_name, s);
    END IF;
  END LOOP;
END $$;
"""


@pytest_asyncio.fixture
async def async_engine(db_url, run_migrations):
    """Async-Engine gegen die migrierte Test-DB — neu pro Test."""
    engine = create_async_engine(db_url, echo=False)
    async with engine.begin() as conn:
        await conn.execute(sa_text(_SEQUENZEN_NACHZIEHEN))
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(async_engine) -> AsyncIterator[AsyncSession]:
    """Transaktionale DB-Session — wird nach jedem Test zurückgerollt."""
    session_factory = async_sessionmaker(
        async_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        async with session.begin():
            yield session
            await session.rollback()


@pytest_asyncio.fixture
async def erklaerplan(db_url, run_migrations):
    """Liefert den EXPLAIN-Plan einer Abfrage — mit abgeschaltetem Seq Scan.

    Gegenstand solcher Prüfungen ist, ob ein Index **benutzbar** ist: ob der Ausdruck der
    Abfrage zeichengenau dem des Index entspricht. Weicht er ab, kann PostgreSQL den Index
    nicht verwenden — still, ohne Fehler, nur langsamer (Migration 0053).

    Ob der Planer ihn dann auch *wählt*, ist eine andere Frage und hängt an der Tabelle:
    Unter rund 40 Zeilen ist der vollständige Durchlauf wirklich billiger, und der Planer
    entscheidet richtig. Genau daran hing dieser Wächter bis 11.09.2026 — er wurde rot,
    wenn Autoanalyze zufällig lief, während wenige Testzeilen in `context_nodes` standen.

    `enable_seqscan = off` trennt beides: Passt der Ausdruck, greift der Index bei jeder
    Tabellengröße. Passt er nicht, bleibt nur der Durchlauf, und die Prüfung wird rot —
    nachgemessen mit `btrim` → `rtrim` bei 0, 5 und 41 Zeilen.
    """
    import sqlalchemy as sa

    engine = create_async_engine(db_url)

    async def plan(abfrage) -> str:
        # `literal_binds`, weil EXPLAIN die Werte braucht: Ein Platzhalter ohne Wert lässt
        # den Planer generisch planen — dann sagt der Plan nichts über den Fall.
        roh = str(abfrage.compile(compile_kwargs={"literal_binds": True}))
        # `begin()`, nicht `connect()`: `SET LOCAL` außerhalb einer Transaktion verpufft
        # mit einer bloßen Warnung — die Prüfung wäre wieder von der Tabellengröße abhängig.
        async with engine.begin() as con:
            await con.execute(sa.text("SET LOCAL enable_seqscan = off"))
            zeilen = (await con.execute(sa.text("EXPLAIN " + roh))).all()
        return "\n".join(r[0] for r in zeilen)

    yield plan
    await engine.dispose()


# ── HTTP-TestClient und Auth-Fixtures ─────────────────────────────────────────

#: Anlagedatum der Testkonten: weit zurück, damit nichts davon abhängt, dass ein Konto „neu“ ist
#: (Neuigkeiten zeigen nur, was nach der Anlage erschien; die Einrichtung gilt für neue Konten).
_KONTO_SEIT = "2020-01-01T00:00:00+00:00"


def konto_anlegen(db_url: str, pseudonym: str, rollen: list[str], jahrgang: str | None) -> None:
    """Kontozeile (`pseudonym_audit`) für eine Testperson, falls noch keine da ist.

    Seit 0.72 (Päckchen BP) gilt eine Sitzung ohne Kontozeile als beendet — im Betrieb legt
    jede Anmeldung die Zeile vorher an. Tests, die ein Token direkt ausstellen, brauchen sie
    deshalb auch. Eigene Verbindung mit Commit: Die Zeile muss jede Sitzung der App sehen.
    """
    rolle = next((r for r in ("admin", "teacher", "student") if r in rollen), rollen[0] if rollen else "student")
    from psycopg2.extras import Json

    sync_url = db_url.replace("postgresql+asyncpg://", "postgresql://")
    conn = psycopg2.connect(sync_url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO pseudonym_audit (pseudonym, role, roles, grade, created_at) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (pseudonym) DO NOTHING",
                (pseudonym, rolle, Json(list(rollen)), jahrgang, _KONTO_SEIT),
            )
        conn.commit()
    finally:
        conn.close()


class _TestJwtService:
    """`JwtService`, der beim Ausstellen auch die Kontozeile anlegt (siehe `konto_anlegen`)."""

    def __init__(self, echt, db_url):
        self._echt = echt
        self._db_url = db_url

    def issue(self, pseudonym, roles, grade, *args, **kwargs):
        konto_anlegen(self._db_url, pseudonym, list(roles or []), grade)
        return self._echt.issue(pseudonym, roles, grade, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._echt, name)


@pytest.fixture(scope="session")
def jwt_service(db_url, run_migrations):
    """JWT-Service mit dem konfigurierten App-Secret (gecacht); legt beim Ausstellen das Konto an."""
    from app.auth.dependencies import get_jwt_service
    return _TestJwtService(get_jwt_service(), db_url)


@pytest.fixture
def auth_headers(jwt_service):
    """HTTP-Cookie-Header für teacher1-pseudo (Eigentümer von Assistent 1)."""
    token, _ = jwt_service.issue(pseudonym=TEACHER1_PSEUDO, roles=["teacher", "admin"], grade=None)
    return {"Cookie": f"session={token}"}


@pytest.fixture
def auth_headers_teacher2(jwt_service):
    """HTTP-Cookie-Header für teacher2-pseudo (fremde Lehrkraft)."""
    token, _ = jwt_service.issue(pseudonym=TEACHER2_PSEUDO, roles=["teacher"], grade=None)
    return {"Cookie": f"session={token}"}


@pytest.fixture
def auth_headers_student(jwt_service):
    """HTTP-Cookie-Header für student1-pseudo (Schüler:in, Klasse 8).

    Seit 09/2026 sind die Lesepfade des Kontextspeichers rollenoffen (ADR-019 F8);
    was sichtbar ist, entscheidet `read_scope_clause`. Dafür braucht es einen Token
    **ohne** Lehrkraft-Rolle — mit `teacher` liefen die Tests an der Regel vorbei.
    """
    # `grade` ist im JWT eine **Zeichenkette** (`JwtPayload`), nicht eine Zahl —
    # eine 8 statt "8" scheitert erst beim Verifizieren, nicht beim Ausstellen.
    token, _ = jwt_service.issue(pseudonym=STUDENT_PSEUDO, roles=["student"], grade="8")
    return {"Cookie": f"session={token}"}


@pytest.fixture(scope="session")
def seed_test_assistant(db_url, run_migrations):
    """Legt Assistent ID=1 (owned by teacher1-pseudo) einmalig in der Test-DB an."""
    sync_url = db_url.replace("postgresql+asyncpg://", "postgresql://")
    conn = psycopg2.connect(sync_url)
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO assistants
              (id, name, system_prompt, model, status, audience, scope,
               created_by, creator_role)
            VALUES
              (1, 'Test-Assistent', 'Du bist ein Testassistent.', 'gpt-4o',
               'active', 'all', 'all', %s, 'teacher')
            ON CONFLICT (id) DO UPDATE SET created_by = EXCLUDED.created_by
        """, (TEACHER1_PSEUDO,))
        # Sequenz nachziehen: Der Seed setzt die ID explizit und laesst die
        # Sequenz sonst auf 1 stehen — ein spaeteres INSERT ohne ID kollidiert
        # dann mit genau diesem Datensatz.
        # ⚠️ Nur vorwärts (0.51): `setval(MAX(id))` setzte die Folge zurück, wenn der
        # Assistent mit der höchsten ID gelöscht worden war. Der nächste Lauf vergab dessen
        # ID neu — und das Audit-Log (nur anhängen) trug zu ihr noch die Ereignisse des
        # Vorgängers (`test_audit_ereignisse_verwaltung`, jeder zweite Lauf rot).
        cur.execute("SELECT pg_get_serial_sequence('assistants', 'id')")
        folge = cur.fetchone()[0]
        cur.execute(f"""
            SELECT setval(%s, GREATEST((SELECT MAX(id) FROM assistants),
                                       (SELECT last_value FROM {folge})))
        """, (folge,))
    conn.commit()
    conn.close()
    return 1


@pytest.fixture(scope="session")
def seed_test_group(db_url, run_migrations):
    """Legt Gruppe ID=1 einmalig in der Test-DB an (für Engagement-Tests)."""
    sync_url = db_url.replace("postgresql+asyncpg://", "postgresql://")
    conn = psycopg2.connect(sync_url)
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO groups (id, name, slug, type)
            VALUES (1, 'Test-Gruppe', 'test-gruppe', 'teaching_group')
            ON CONFLICT (id) DO NOTHING
        """)
        cur.execute("""
            SELECT setval(pg_get_serial_sequence('groups', 'id'),
                          (SELECT MAX(id) FROM groups))
        """)
    conn.commit()
    conn.close()
    return 1


@pytest_asyncio.fixture
async def test_client(async_engine, seed_test_assistant):
    """Async HTTP-TestClient für die FastAPI-App gegen die Test-DB."""
    from httpx import AsyncClient, ASGITransport
    from app.main import app
    from app.db.session import get_db

    session_factory = async_sessionmaker(
        async_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _modellfreigaben_unbekannt(monkeypatch):
    """Tests laufen so, als wären die Modell-Freigaben je Team nicht zu erfahren (0.27).

    Sonst fragte jede Sichtbarkeitsprüfung und jeder Chat den lokalen LiteLLM-Proxy nach den
    Teams — das Ergebnis hinge davon ab, ob er läuft und was auf diesem Rechner freigeschaltet
    ist. ``None`` heißt „unbekannt": nicht filtern. Tests, die Freigaben brauchen, setzen
    `Zugang.modelle` selbst oder patchen `get_team_info` im Test (das gewinnt).
    """
    from unittest.mock import AsyncMock

    from app.litellm import team_models

    team_models.invalidate_team_models_cache()
    monkeypatch.setattr(team_models._client, "get_team_info", AsyncMock(return_value=None))
    yield
    team_models.invalidate_team_models_cache()


@pytest.fixture(autouse=True)
def _audit_in_die_testdatenbank(async_engine, monkeypatch):
    """`audit_getrennt` öffnet eine eigene Sitzung — hier über die Test-Datenbank, nicht über
    `AsyncSessionLocal` (die Datenbank aus der `.env`)."""
    from app.core import audit

    monkeypatch.setattr(audit, "SITZUNGSFABRIK",
                        async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False))


@pytest.fixture(autouse=True)
def _keine_vorschau():
    """Die Vorschau gilt je Anfrage (`app.auth.vorschau`, ContextVar). Ein Test, der sie
    setzt, soll sie nicht an den nächsten weitergeben."""
    from app.auth import vorschau

    marke = vorschau._AKTIV.set(None)
    yield
    vorschau._AKTIV.reset(marke)


@pytest.fixture(autouse=True)
def _fachvorsitz_nicht_zugeordnet(monkeypatch):
    """Ob der Rolle `fachvorsitz` eine Gruppe zugeordnet ist, liest die Plattform aus
    `auth.yaml` (0.45). Tests hängen nicht von der lokalen Konfiguration ab: ohne Zuordnung,
    wer sie braucht, stellt sie im Test um (`test_curriculum_entwurf.py`, `mit_vorsitz`)."""
    from app.context import curriculum_entwurf, router

    for modul in (curriculum_entwurf, router):
        monkeypatch.setattr(modul, "fachvorsitz_zugeordnet", lambda: False)


@pytest.fixture(autouse=True)
def _schuljahr_im_prozess():
    """Das Schuljahr liegt in der Datenbank (Stufe B, Schritt 5); Tests laden es aus den Jahresdateien."""
    from tests.schuljahr_helfer import schuljahr_in_den_prozess

    schuljahr_in_den_prozess()
    yield
    # Wieder laden statt leeren: Modul-Fixtures, die danach aufgebaut werden, brauchen das Schuljahr.
    schuljahr_in_den_prozess()


# Einige Testmodule lesen das Schuljahr schon beim Import (Modulebene); dafür muss es vor dem
# Sammeln im Prozess liegen.
from tests.schuljahr_helfer import schuljahr_in_den_prozess as _schuljahr_vorab  # noqa: E402

_schuljahr_vorab()
