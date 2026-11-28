"""Zeitmarken eines Chat-Zugs (Päckchen BG, Schritt 1)."""
from app.chat.zeiten import Zeitmarken, denkt


def test_marken_zaehlen_nur_beim_ersten_mal_und_in_fester_reihenfolge():
    t = iter([100.0, 100.4, 101.9, 102.0, 105.25, 106.0])
    z = Zeitmarken(uhr=lambda: next(t))
    z.setze("vorarbeit")
    z.setze("litellm_kopf")
    z.setze("strom")
    z.setze("erstes_wort")
    z.setze("erstes_wort")          # zweites Wort: zählt nicht und fragt die Uhr nicht
    z.setze("ende")
    z.runden = 2
    assert z.marken == {"vorarbeit": 0.4, "litellm_kopf": 1.9, "strom": 2.0, "erstes_wort": 5.25, "ende": 6.0}
    assert z.zeile(modell="chat-komplex", assistent=None, test=None) == (
        "Chat-Zeiten: vorarbeit=0.40 litellm_kopf=1.90 strom=2.00 erstes_wort=5.25 ende=6.00 runden=2 modell=chat-komplex")


def test_denken_erkannt():
    assert denkt({"reasoning_content": "…"}) and denkt({"reasoning": "x"})
    assert not denkt({"content": "Hallo"}) and not denkt({"reasoning_content": ""})
