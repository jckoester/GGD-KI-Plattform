"""Lebenszeichen im Chat-Strom: ein SSE-Kommentar, solange der Strom still steht.

⚠️ **Warum:** Zwischen Browser und Backend stehen Proxys — der mitgelieferte nginx, oft ein
weiterer davor, eine Firewall. Jeder kann eine Verbindung schließen, über die eine Weile kein
Byte geht; ein nginx tut das von sich aus nach 60 s (`proxy_read_timeout`). Still steht der
Chat-Strom, während das Modell die Argumente eines Funktionsaufrufs schreibt (die kommen in
einem Stück), während ein Werkzeug läuft oder ein Bild entsteht. Am 10.12.2026 brach ein
äußerer nginx so zwei Antworten von `chat-komplex` nach je 98 s ab; der Browser zeigte nur
„network error“.

Ein Kommentar (Zeile mit `:`) gehört zum SSE-Format und wird von jedem Leser übergangen —
auch von `streamChat` in `frontend/src/lib/api.js`, der nur `event:`- und `data:`-Zeilen liest.

**Aufbau:** Der eigentliche Strom läuft in einer eigenen Aufgabe und reicht seine Teile über
eine Warteschlange weiter; der Leser wartet höchstens `LEBENSZEICHEN_S` und schickt sonst ein
Lebenszeichen. Den Strom stattdessen Schritt für Schritt in wechselnden Aufgaben
weiterzuschalten, ginge auch — aber dann sähe jeder Schritt andere Kontextvariablen.

**Abbruch:** Schließt der Browser (Stopp, Tab zu, Netz weg), wird der Leser abgebrochen und
bricht seinerseits die Aufgabe des Stroms ab. Dort kommt das wie bisher als `CancelledError`
an, und `generate()` sichert Frage und Teilantwort (`_abbruch_sichern`).
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

logger = logging.getLogger(__name__)

#: Sekunden Stille, nach denen ein Lebenszeichen geht — weit unter den 60 s eines nginx.
LEBENSZEICHEN_S = 15.0

#: Der Kommentar selbst, samt Leerzeile (Ende eines SSE-Ereignisses).
LEBENSZEICHEN = ": lebenszeichen\n\n"

_ENDE = object()


class _Fehler:
    def __init__(self, exc: BaseException):
        self.exc = exc


async def mit_lebenszeichen(
    strom: AsyncIterator[str], *, intervall: float = LEBENSZEICHEN_S
) -> AsyncIterator[str]:
    """Reicht `strom` durch und schiebt nach `intervall` Sekunden Stille ein Lebenszeichen ein."""
    schlange: asyncio.Queue = asyncio.Queue(maxsize=1)

    async def erzeugen() -> None:
        try:
            async for teil in strom:
                await schlange.put(teil)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 — wird beim Leser erneut geworfen
            await schlange.put(_Fehler(exc))
            return
        await schlange.put(_ENDE)

    aufgabe = asyncio.create_task(erzeugen())
    # Endet die Aufgabe nach dem Abbruch mit einem Fehler, soll er im Log stehen — nicht als
    # „Task exception was never retrieved“ verloren gehen.
    aufgabe.add_done_callback(_fehler_protokollieren)
    try:
        while True:
            try:
                teil = await asyncio.wait_for(schlange.get(), timeout=intervall)
            except asyncio.TimeoutError:
                yield LEBENSZEICHEN
                continue
            if teil is _ENDE:
                return
            if isinstance(teil, _Fehler):
                raise teil.exc
            yield teil
    finally:
        # Normales Ende: die Aufgabe ist fertig, `cancel` tut nichts. Abbruch des Lesers: Der
        # Strom bekommt sein `CancelledError`. Nicht darauf warten — unter einem Abbruch würde
        # jedes `await` hier sofort wieder abgebrochen.
        aufgabe.cancel()


def _fehler_protokollieren(aufgabe: asyncio.Task) -> None:
    if aufgabe.cancelled():
        return
    exc = aufgabe.exception()
    if exc is not None:
        logger.error("Chat-Strom endete mit einem Fehler", exc_info=exc)
