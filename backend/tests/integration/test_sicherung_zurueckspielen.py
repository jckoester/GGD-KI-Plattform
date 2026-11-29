"""Auszug → Zurückspielen → Löschungen nachholen (0.73, Päckchen BQ, F7 b).

Die echte Kette mit `pg_dump -Fc` und `pg_restore`, in eine eigene Probedatenbank neben der
Testdatenbank (`<test>_probe`, danach gelöscht). Geprüft wird nicht der Dienst `backup`, sondern
dass ein Auszug sich zurückspielen lässt und das Nachholen danach alles wieder löscht, was seit
dem Auszug auf Wunsch gelöscht wurde — und nichts davor.
"""
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import psycopg2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.datenschutz import loeschprotokoll, nachholen

pytestmark = pytest.mark.skipif(
    not (shutil.which("pg_dump") and shutil.which("pg_restore")), reason="pg_dump/pg_restore fehlen",
)

A, B, C = "bq-a", "bq-b", "bq-c"     # A löscht einzeln, B löscht alle Inhalte, C widerspricht


def _sync(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://")


def _mit_db(url: str, name: str) -> str:
    teile = urlsplit(url)
    return urlunsplit(teile._replace(path=f"/{name}"))


@pytest.fixture
def bestand(db_url, run_migrations):
    conn = psycopg2.connect(_sync(db_url))
    jetzt = datetime.now(timezone.utc)
    ids = {}
    with conn.cursor() as cur:
        for p in (A, B, C):
            cur.execute("INSERT INTO pseudonym_audit (pseudonym, role) VALUES (%s, 'student') "
                        "ON CONFLICT (pseudonym) DO NOTHING", (p,))
        for name, p in (("frei", A), ("flag", A), ("vorher", A), ("b", B), ("c", C)):
            cur.execute("INSERT INTO conversations (pseudonym, model_used, title) VALUES (%s, 'chat-standard', %s) "
                        "RETURNING id", (p, name))
            ids[name] = str(cur.fetchone()[0])
        cur.execute("INSERT INTO conversation_flags (conversation_id, flag_source, flag_category, severity, status) "
                    "VALUES (%s, 'auto_crisis', 'suizidalitaet', 'alert', 'open')", (ids["flag"],))
        cur.execute("INSERT INTO artifacts (owner_pseudonym, kind, mime_type, byte_size, title, expires_at) "
                    "VALUES (%s, 'document', 'text/markdown', 1, 'x', %s) RETURNING id", (A, jetzt + timedelta(days=30)))
        ids["produkt"] = str(cur.fetchone()[0])
        cur.execute("INSERT INTO personal_access_tokens (pseudonym, name, token_hash, scopes, expires_at) "
                    "VALUES (%s, 'Test', %s, ARRAY['mcp'], %s) RETURNING id", (A, f"h-{uuid4()}", jetzt + timedelta(days=30)))
        ids["zugang"] = str(cur.fetchone()[0])
    conn.commit()
    yield ids
    with conn.cursor() as cur:
        cur.execute("DELETE FROM conversations WHERE pseudonym IN (%s, %s, %s)", (A, B, C))
        cur.execute("DELETE FROM artifacts WHERE owner_pseudonym = %s", (A,))
        cur.execute("DELETE FROM personal_access_tokens WHERE pseudonym = %s", (A,))
        cur.execute("DELETE FROM pseudonym_audit WHERE pseudonym IN (%s, %s, %s)", (A, B, C))
    conn.commit()
    conn.close()


@pytest.fixture
def probe(db_url, run_migrations):
    """Leere Probedatenbank neben der Testdatenbank; danach gelöscht."""
    name = urlsplit(db_url).path.lstrip("/") + "_probe"
    verwaltung = psycopg2.connect(_mit_db(_sync(db_url), "postgres"))
    verwaltung.autocommit = True
    with verwaltung.cursor() as cur:
        cur.execute(f'DROP DATABASE IF EXISTS "{name}"')
        cur.execute(f'CREATE DATABASE "{name}"')
    yield _mit_db(db_url, name)
    with verwaltung.cursor() as cur:
        cur.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    verwaltung.close()


class _Proxy:
    def __init__(self):
        self.geloescht = []

    async def delete_user(self, p):
        self.geloescht.append(("user", p))

    async def delete_customer(self, p):
        self.geloescht.append(("customer", p))

    async def delete_key(self, k):
        self.geloescht.append(("key", k))


def _zeile(url, sql, *werte):
    conn = psycopg2.connect(_sync(url))
    try:
        with conn.cursor() as cur:
            cur.execute(sql, werte)
            return cur.fetchone()
    finally:
        conn.close()


async def test_auszug_zurueckspielen_und_nachholen(db_url, bestand, probe, tmp_path):
    ids = bestand
    # 1. Auszug.
    auszug = tmp_path / "ggd_ki.dump"
    subprocess.run(["pg_dump", "-Fc", "--dbname", _sync(db_url), "--file", str(auszug)], check=True)
    seit = datetime.now(timezone.utc)

    # 2. Danach wird gelöscht (das Protokoll genügt — die Testdatenbank selbst ist hier egal).
    loeschprotokoll.vermerke("chat", kennung=ids["vorher"], jetzt=seit - timedelta(hours=1))   # vor dem Auszug
    loeschprotokoll.vermerke("chat", kennung=ids["frei"])
    loeschprotokoll.vermerke("chat", kennung=ids["flag"])
    loeschprotokoll.vermerke("produkt", kennung=ids["produkt"])
    loeschprotokoll.vermerke("zugang", kennung=ids["zugang"])
    loeschprotokoll.vermerke("sitzung", kennung="jti-bq", pseudonym=A, bis=seit + timedelta(days=1))
    loeschprotokoll.vermerke("sitzungen", pseudonym=A, ab=seit)
    loeschprotokoll.vermerke("inhalte", pseudonym=B)
    loeschprotokoll.vermerke("widerspruch", pseudonym=C)

    # 3. Zurückspielen in die leere Probedatenbank.
    subprocess.run(["pg_restore", "--no-owner", "--dbname", _sync(probe), str(auszug)], check=True)
    assert _zeile(probe, "SELECT count(*) FROM conversations WHERE pseudonym IN (%s, %s, %s)", A, B, C)[0] == 5

    # 4. Nachholen — erst trocken, dann richtig, dann noch einmal.
    engine = create_async_engine(probe)
    sitzung = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    proxy = _Proxy()
    try:
        async with sitzung() as db:
            trocken = await nachholen.nachholen(db, seit, trocken=True, client=proxy)
        assert _zeile(probe, "SELECT count(*) FROM conversations WHERE id = %s", ids["frei"])[0] == 1
        async with sitzung() as db:
            echt = await nachholen.nachholen(db, seit, client=proxy)
        async with sitzung() as db:
            nochmal = await nachholen.nachholen(db, seit, client=proxy)
    finally:
        await engine.dispose()

    erwartet = {art: {nachholen.OFFEN: n} for art, n in (
        ("chat", 2), ("produkt", 1), ("zugang", 1), ("sitzung", 1), ("sitzungen", 1),
        ("inhalte", 1), ("widerspruch", 1))}
    assert trocken.zahlen == erwartet
    assert echt.zahlen == erwartet
    assert all(set(z) == {nachholen.NICHTS} for z in nochmal.zahlen.values()), nochmal.zahlen

    # 5. Wirkung in der zurückgespielten Datenbank.
    anzahl = lambda sql, *w: _zeile(probe, sql, *w)[0]  # noqa: E731
    assert anzahl("SELECT count(*) FROM conversations WHERE id = %s", ids["frei"]) == 0
    assert _zeile(probe, "SELECT hidden_by_user FROM conversations WHERE id = %s", ids["flag"]) == (True,)
    assert anzahl("SELECT count(*) FROM conversations WHERE id = %s", ids["vorher"]) == 1   # vor dem Auszug
    assert anzahl("SELECT count(*) FROM artifacts WHERE id = %s", ids["produkt"]) == 0
    assert _zeile(probe, "SELECT revoked_at IS NOT NULL FROM personal_access_tokens WHERE id = %s",
                  ids["zugang"]) == (True,)
    assert anzahl("SELECT count(*) FROM jwt_revocations WHERE jti = 'jti-bq'") == 1
    assert _zeile(probe, "SELECT revoked_all_before IS NOT NULL FROM pseudonym_audit WHERE pseudonym = %s", A) == (True,)
    assert anzahl("SELECT count(*) FROM conversations WHERE pseudonym = %s", B) == 0
    assert anzahl("SELECT count(*) FROM pseudonym_audit WHERE pseudonym = %s", B) == 1       # Konto bleibt
    assert anzahl("SELECT count(*) FROM pseudonym_audit WHERE pseudonym = %s", C) == 0       # Konto weg
    assert ("user", C) in proxy.geloescht
