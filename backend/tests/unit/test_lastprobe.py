"""Lastprobe (Plan „Lastmessung“): Auswertung, Stream-Erkennung, Attrappe, Konten."""
import importlib.util
import json
import sys
from pathlib import Path

_PFAD = Path(__file__).resolve().parents[2] / "scripts" / "lastprobe.py"


def _modul():
    spec = importlib.util.spec_from_file_location("lastprobe", _PFAD)
    m = importlib.util.module_from_spec(spec)
    sys.modules["lastprobe"] = m      # Dataclasses brauchen ihr Modul
    spec.loader.exec_module(m)
    return m


lp = _modul()


def _abschnitt(text):
    return "data: " + json.dumps({"choices": [{"delta": {"content": text}}]})


def test_erstes_wort_nur_aus_textabschnitten():
    assert lp.erstes_wort(_abschnitt("Hallo")) == "Hallo"
    assert lp.erstes_wort(_abschnitt("")) is None
    assert lp.erstes_wort("data: [DONE]") is None
    assert lp.erstes_wort('event: kontext') is None
    assert lp.erstes_wort('data: {"bausteine": []}') is None
    assert lp.erstes_wort("data: {kaputt") is None


def test_perzentil_naechster_rang():
    werte = [float(i) for i in range(1, 21)]
    assert lp.perzentil(werte, 50) == 10
    assert lp.perzentil(werte, 95) == 19
    assert lp.perzentil([3.0], 95) == 3
    assert lp.perzentil([], 50) is None


def test_auswertung_zaehlt_fehler_und_zeiten_getrennt():
    eintraege = [
        {"art": "lauf", "szenario": "klasse"},
        {"art": "chat", "status": 200, "erstes_wort": 1.0, "dauer": 5.0, "fehler": None},
        {"art": "chat", "status": 200, "erstes_wort": 3.0, "dauer": 9.0, "fehler": None},
        {"art": "chat", "status": 429, "erstes_wort": None, "dauer": 0.1, "fehler": "Budget"},
        {"art": "chat", "status": None, "erstes_wort": None, "dauer": 300, "fehler": "ReadTimeout: x"},
        {"art": "db", "t": 1, "active": 4, "idle": 10},
        {"art": "db", "t": 2, "active": 15, "idle in transaction": 3},
    ]
    b = lp.auswerten(eintraege)
    assert b.anfragen == 4
    assert b.fehler == {"HTTP 429": 1, "ReadTimeout": 1}
    assert b.erstes_wort["n"] == 2 and b.erstes_wort["median"] == 1.0
    assert b.dauer["n"] == 2 and b.dauer["max"] == 9.0        # Fehler zählen nicht zur Dauer
    assert b.db_hoechst == {"active": 15, "idle": 10, "idle in transaction": 3, "gesamt": 18}
    assert "davon fehlerhaft: 2" in lp.bericht_text(b)


def test_attrappe_ersetzt_nur_chat_und_systemmodelle():
    config = {"general_settings": {"master_key": "x"}, "guardrails": [{"guardrail_name": "jugendschutz"}],
              "model_list": [
        {"model_name": "chat-standard", "litellm_params": {"model": "mistral/x", "api_key": "geheim"}},
        {"model_name": "system-vorschlag", "litellm_params": {"model": "mistral/y"}},
        {"model_name": "embedding-standard", "litellm_params": {"model": "mistral/e"}},
        {"model_name": "bild-standard", "litellm_params": {"model": "b"}},
    ]}
    neu = lp.attrappe(config, 4, 1)
    namen = {m["model_name"]: m["litellm_params"] for m in neu["model_list"]}
    assert namen["chat-standard"]["mock_delay"] == 4 and "geheim" not in str(namen["chat-standard"])
    assert namen["system-vorschlag"]["mock_delay"] == 1      # Systemmodelle sind schneller
    assert namen["embedding-standard"] == {"model": "mistral/e"}
    assert namen["bild-standard"] == {"model": "b"}
    assert neu["general_settings"] == config["general_settings"]
    assert "guardrails" not in neu and "guardrails" in config     # fragt sonst den Anbieter
    assert config["model_list"][0]["litellm_params"]["model"] == "mistral/x"   # Vorlage bleibt


def test_konten_sind_fest_benannt_und_entfernen_findet_alle():
    assert lp.externe_ids("student", 2) == ["lasttest-s01", "lasttest-s02"]
    assert lp.externe_ids("teacher", 1) == ["lasttest-l01"]
    # `entfernen` rechnet bis HOECHSTZAHL nach — mehr darf `konten` nicht anlegen
    assert lp.SZENARIEN["curricula"][1] <= lp.HOECHSTZAHL
    assert len(set(lp.externe_ids("student", lp.HOECHSTZAHL))) == lp.HOECHSTZAHL


def test_spitze_im_gleitenden_fenster():
    assert lp.spitze([0.0, 0.1, 0.2, 5.0], 1) == 3
    assert lp.spitze([0.0, 0.1, 0.2, 5.0], 10) == 0.4
    assert lp.spitze([0.0, 1.0, 2.0], 1) == 1      # Fenster [t, t+1): genau 1 s Abstand zählt getrennt
    assert lp.spitze([], 1) == 0


def test_anbieterlast_ordnet_zu_und_schaetzt_den_jugendschutz():
    eintraege = [{"art": "proxy", "modell": "chat-standard", "t": 0.0, "t_ende": 4.0},
                 {"art": "proxy", "modell": "chat-standard", "t": 0.5, "t_ende": 4.2},
                 {"art": "proxy", "modell": "embedding-standard", "t": 0.1, "t_ende": 0.2},
                 {"art": "proxy", "modell": "system-titel", "t": 3.0, "t_ende": 3.5},
                 {"art": "chat", "status": 200}]
    last = lp.anbieterlast(eintraege)
    assert last["modelle"]["system-moderation (geschätzt)"] == 2
    a = last["anbieter"]
    assert a["Mistral Small 2603"]["anfragen"] == 2 and a["Mistral Small 2603"]["1s"] == 2
    assert a["IONOS"]["anfragen"] == 3              # Einbettung + zweimal Jugendschutz am Ende
    assert a["IONOS"]["1s"] == 2                    # 4.0 und 4.2
    assert a["nicht zugeordnet"]["grenze"] is None
    text = lp.bericht_text(lp.auswerten(eintraege))
    assert "Mistral Small 2603: 2 Anfragen" in text and "über der Grenze" in text   # 2/s > 1,67/s
