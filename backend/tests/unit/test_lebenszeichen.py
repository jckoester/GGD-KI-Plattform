"""Lebenszeichen im Chat-Strom (0.88.4): ein SSE-Kommentar, solange der Strom still steht.

Am 10.12.2026 schloss ein äußerer nginx zwei Antworten nach je 98 s, weil der Strom stand,
während das Modell einen Funktionsaufruf schrieb. Siehe `app/chat/lebenszeichen.py`.
"""
import asyncio
import inspect

import pytest

from app.chat import router as chat_router
from app.chat.lebenszeichen import LEBENSZEICHEN, LEBENSZEICHEN_S, mit_lebenszeichen


async def _strom(teile, pause=0.0):
    for teil in teile:
        await asyncio.sleep(pause)
        yield teil


async def _alle(strom):
    return [teil async for teil in strom]


@pytest.mark.asyncio
async def test_reicht_unveraendert_durch():
    teile = ["data: a\n\n", "event: titel\ndata: b\n\n", "data: [DONE]\n\n"]
    assert await _alle(mit_lebenszeichen(_strom(teile), intervall=1.0)) == teile


@pytest.mark.asyncio
async def test_lebenszeichen_waehrend_der_stille():
    ergebnis = await _alle(mit_lebenszeichen(_strom(["data: a\n\n"], pause=0.35), intervall=0.1))
    assert ergebnis[-1] == "data: a\n\n"
    assert ergebnis.count(LEBENSZEICHEN) >= 2
    assert set(ergebnis[:-1]) == {LEBENSZEICHEN}


def test_lebenszeichen_ist_ein_sse_kommentar():
    # `streamChat` liest nur `event:`- und `data:`-Zeilen; ein Kommentar beginnt mit `:`.
    assert LEBENSZEICHEN.startswith(":")
    assert LEBENSZEICHEN.endswith("\n\n")
    assert LEBENSZEICHEN.count("\n") == 2
    # Weit unter den 60 s, nach denen ein nginx von sich aus schließt.
    assert LEBENSZEICHEN_S <= 30


@pytest.mark.asyncio
async def test_fehler_im_strom_kommt_beim_leser_an():
    async def kaputt():
        yield "data: a\n\n"
        raise RuntimeError("kaputt")

    gelesen = []
    with pytest.raises(RuntimeError, match="kaputt"):
        async for teil in mit_lebenszeichen(kaputt(), intervall=1.0):
            gelesen.append(teil)
    assert gelesen == ["data: a\n\n"]


@pytest.mark.asyncio
async def test_abbruch_des_lesers_bricht_den_strom_ab():
    # So kommt ein geschlossener Tab an: Der Leser wird abgebrochen. Der Strom muss sein
    # `CancelledError` bekommen — daran hängt `_abbruch_sichern` in `generate()`.
    gesehen = asyncio.Event()

    async def langsam():
        yield "data: a\n\n"
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            gesehen.set()
            raise
        yield "data: nie\n\n"

    async def lesen():
        async for _ in mit_lebenszeichen(langsam(), intervall=1.0):
            pass

    leser = asyncio.create_task(lesen())
    await asyncio.sleep(0.05)
    leser.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leser
    await asyncio.wait_for(gesehen.wait(), timeout=1.0)


@pytest.mark.asyncio
async def test_schliessen_des_lesers_bricht_den_strom_ab():
    # ASGI 2.4 schließt den Strom mit `aclose()` statt ihn abzubrechen.
    gesehen = asyncio.Event()

    async def langsam():
        yield "data: a\n\n"
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            gesehen.set()
            raise

    leser = mit_lebenszeichen(langsam(), intervall=1.0)
    assert await leser.__anext__() == "data: a\n\n"
    await leser.aclose()
    await asyncio.wait_for(gesehen.wait(), timeout=1.0)


def test_chat_strom_hat_lebenszeichen():
    quelle = inspect.getsource(chat_router)
    assert quelle.count("StreamingResponse(") == 1
    assert "mit_lebenszeichen(generate())" in quelle
