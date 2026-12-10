"""Wächter: Der Chat hält keine Datenbank-Verbindung, während er auf das Modell wartet (Plan
Chat-DB-Verbindungen, Schritt 4).

Lastprobe 10.12.2026: Jeder Chat hielt seine Verbindung vom ersten Lesen bis zum Ende des
Streams. Ab dem 16. gleichzeitigen Chat war der Pool erschöpft — HTTP 500, verlorene Buchungen.
Seitdem gibt der Chat die Verbindung vor jedem Warten ab (`app.db.session.freigeben`).

Geprüft wird an der echten Sitzung der Anfrage, **während** das nachgebaute Modell streamt:
Sie darf dann in keiner Transaktion stecken (eine offene Transaktion hält eine Verbindung).
Einmal im ersten Strom einer neuen und einer bestehenden Konversation, einmal im Strom nach einer
Funktionsrunde, deren Werkzeug vorher gelesen hat. Wer später wieder liest und dann wartet, ohne
freizugeben, macht diesen Test rot.

Dazu das Warten auf die Einbettung der Frage im echten `kontext_fuer_frage` (Befund E,
Nachmessung 10.12.2026): Die Anfragen hielten dort ihre Verbindung, und die Buchung der Einbettung
wartete auf eine zweite — 30 s je Chat. Erfordert TEST_DATABASE_URL.
"""
import json
import uuid
from contextlib import nullcontext
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chat.tools import ChatTool
from app.context.bausteine import Kontext
from app.db.models import Conversation, Message, PseudonymAudit

pytestmark = pytest.mark.asyncio

ICH = f"verbindung-{uuid.uuid4().hex[:8]}"


@pytest_asyncio.fixture
async def fabrik(async_engine):
    f = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with f() as db:
        db.add(PseudonymAudit(pseudonym=ICH, role="teacher", roles=["teacher"], litellm_key="sk-test"))
        await db.commit()
    yield f
    async with f() as db:
        for k in (await db.execute(select(Conversation).where(Conversation.pseudonym == ICH))).scalars():
            await db.delete(k)
        await db.delete(await db.get(PseudonymAudit, ICH))
        await db.commit()


@pytest.fixture
def sitzungen(fabrik):
    """Die Sitzungen der Anfragen — dieselbe Fabrik wie `test_client`, aber festgehalten."""
    from app.db.session import get_db
    from app.main import app

    gesehen: list[AsyncSession] = []

    async def _get_db():
        async with fabrik() as s:
            gesehen.append(s)
            yield s

    vorher = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _get_db
    yield gesehen
    app.dependency_overrides[get_db] = vorher


def _zeile(delta: dict, finish: str | None = None) -> str:
    return "data: " + json.dumps({"id": "req-1", "choices": [{"delta": delta, "finish_reason": finish}]})


class _Strom:
    """Ein Strom des Modells. Beim ersten Abschnitt hält er fest, ob die Sitzung der Anfrage
    gerade eine Transaktion offen hat — also eine Verbindung hält."""

    status_code = 200
    headers: dict = {}

    def __init__(self, zeilen, beobachtung: list, sitzungen: list):
        self._zeilen, self._beobachtung, self._sitzungen = zeilen, beobachtung, sitzungen

    async def aiter_lines(self):
        self._beobachtung.append([s.in_transaction() for s in self._sitzungen])
        for z in self._zeilen:
            yield z
        yield "data: [DONE]"

    async def aclose(self):
        return None

    async def aread(self):
        return b""


class _Modell:
    """Hält beim Absenden jeder Anfrage fest, ob eine Sitzung eine Transaktion offen hat — ab
    hier wartet der Chat aufs erste Wort, oft Sekunden."""

    def __init__(self, antworten, sitzungen: list):
        self._antworten, self._sitzungen = antworten, sitzungen
        self.n = 0
        self.beim_senden: list = []

    def build_request(self, method, url, headers=None, json=None):
        return json

    async def send(self, request, stream=False):
        self.n += 1
        self.beim_senden.append([s.in_transaction() for s in self._sitzungen])
        return self._antworten(self.n)

    async def aclose(self):
        return None


async def _chat(test_client, jwt_service, modell, werkzeuge=(), kontext=None, **json_):
    """``kontext``: Ersatz für `kontext_fuer_frage`; ``"echt"`` lässt den echten laufen."""
    token, _ = jwt_service.issue(pseudonym=ICH, roles=["teacher"], grade=None)
    if kontext is None:
        kontext = AsyncMock(return_value=Kontext(text="", angebot=[]))
    kontext_patch = (nullcontext() if kontext == "echt"
                     else patch("app.chat.router.kontext_fuer_frage", new=kontext))
    with patch("app.chat.router.httpx.AsyncClient", return_value=modell), \
         patch("app.chat.router.tools_for", return_value=list(werkzeuge)), \
         patch("app.chat.router._get_model_info", new=AsyncMock(return_value={})), \
         kontext_patch, \
         patch("app.chat.router.kontext_der_nachrichten", new=AsyncMock(return_value={})), \
         patch("app.chat.router.anbietermodell", new=AsyncMock(return_value=None)), \
         patch("app.chat.router._generate_title", new=AsyncMock(return_value=None)), \
         patch("app.chat.router.kosten_nachtrag.nachtragen"):
        r = await test_client.post("/chat", headers={"Cookie": f"session={token}"}, json=json_)
        text_ = r.text   # den Strom bis zum Ende lesen — erst dann ist der Zug gelaufen
    assert r.status_code == 200, text_
    assert "data: [DONE]" in text_
    return text_


async def test_neue_konversation_streamt_ohne_verbindung(test_client, jwt_service, fabrik, sitzungen):
    beobachtung: list = []
    modell = _Modell(lambda n: _Strom([_zeile({"content": "Hallo"}, "stop")], beobachtung, sitzungen), sitzungen)
    await _chat(test_client, jwt_service, modell, messages=[{"role": "user", "content": "Hallo"}])
    assert beobachtung and sitzungen
    assert modell.beim_senden[0] == [False] * len(sitzungen), "Transaktion offen beim Warten aufs erste Wort"
    assert beobachtung[0] == [False] * len(beobachtung[0]), "Transaktion offen, während das Modell streamt"


async def test_bestehende_konversation_streamt_ohne_verbindung(test_client, jwt_service, fabrik, sitzungen):
    async with fabrik() as db:
        k = Conversation(pseudonym=ICH, model_used="chat-standard", title="schon da")
        db.add(k)
        await db.flush()
        db.add(Message(conversation_id=k.id, role="user", content="vorher"))
        await db.commit()
    beobachtung: list = []
    modell = _Modell(lambda n: _Strom([_zeile({"content": "Weiter"}, "stop")], beobachtung, sitzungen), sitzungen)
    await _chat(test_client, jwt_service, modell, conversation_id=str(k.id), messages=[
        {"role": "user", "content": "vorher"}, {"role": "assistant", "content": "a"},
        {"role": "user", "content": "weiter"}])
    assert modell.beim_senden[0] == [False] * len(sitzungen), "Transaktion offen beim Warten aufs erste Wort"
    assert beobachtung[0] == [False] * len(beobachtung[0])


async def test_nach_einer_funktionsrunde_ohne_verbindung(test_client, jwt_service, fabrik, sitzungen):
    gelesen: list = []

    async def _liest(args, ctx):
        gelesen.append(await ctx.db.scalar(text("SELECT 1")))   # öffnet eine Transaktion
        return {"ok": True}

    werkzeug = ChatTool(name="liest", groups=frozenset({"planning"}), handler=_liest, definition={
        "type": "function", "function": {"name": "liest", "parameters": {"type": "object", "properties": {}}}})
    beobachtung: list = []
    aufruf = [_zeile({"tool_calls": [{"id": "call-1", "function": {"name": "liest", "arguments": "{}"}}]},
                     "tool_calls")]
    modell = _Modell(lambda n: _Strom(aufruf if n == 1 else [_zeile({"content": "Fertig."}, "stop")],
                                      beobachtung, sitzungen), sitzungen)
    await _chat(test_client, jwt_service, modell, werkzeuge=[werkzeug],
                messages=[{"role": "user", "content": "Lies nach"}])
    assert gelesen == [1], "Das Werkzeug lief nicht — der Test prüfte sonst nichts"
    assert len(beobachtung) == 2
    assert modell.beim_senden[1] == [False] * len(sitzungen), "Transaktion des Werkzeugs offen bei der Folgeanfrage"
    assert beobachtung[1] == [False] * len(beobachtung[1]), "Transaktion des Werkzeugs offen im nächsten Strom"


async def test_auf_die_einbettung_ohne_verbindung(test_client, jwt_service, fabrik, sitzungen):
    """Der echte Kontextpfad liest (Anker, Pins, angehängte Produkte) und wartet dann auf die
    Einbettung der Frage — ein Anbieteraufruf. Währenddessen darf keine Transaktion offen sein."""
    async with fabrik() as db:   # bestehende Konversation: Der Kontext liest Pins und Produkte
        k = Conversation(pseudonym=ICH, model_used="chat-standard", title="schon da")
        db.add(k)
        await db.flush()
        db.add(Message(conversation_id=k.id, role="user", content="vorher"))
        await db.commit()
    beim_einbetten: list = []

    async def _einbettung(frage):
        beim_einbetten.append([s.in_transaction() for s in sitzungen])
        return None   # ohne Vektor: Rückfall auf die Textsuche

    beobachtung: list = []
    modell = _Modell(lambda n: _Strom([_zeile({"content": "Gut"}, "stop")], beobachtung, sitzungen), sitzungen)
    with patch("app.context.service.vektor_oder_none", new=_einbettung):
        await _chat(test_client, jwt_service, modell, kontext="echt", conversation_id=str(k.id), messages=[
            {"role": "user", "content": "vorher"}, {"role": "assistant", "content": "a"},
            {"role": "user", "content": "Was ist Photosynthese?"}])
    assert beim_einbetten, "Die Einbettung wurde nicht angefragt — der Test prüfte sonst nichts"
    assert beim_einbetten[0] == [False] * len(sitzungen), "Transaktion offen beim Warten auf die Einbettung"
