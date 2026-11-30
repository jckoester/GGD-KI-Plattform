"""Wächter: Wer die Kompetenzen eines Curriculum-Eintrags liest, kennt auch die ganzen Bereiche
(0.74, Päckchen BR, Schritt 5).

Seit 0.74 kann ein Eintrag statt einzelner Kompetenzen einen ganzen Bereich nennen
(`eintraege[].bereiche`, Kanten zu `leitidee` bzw. `pk_gruppe`). Ein neuer Leser, der nur `ik`
und `pk` kennt, übergeht sie still — die Anzeige fehlte, die Abdeckung wäre falsch, ein Speichern
löschte die Kanten. Deshalb:

1. Jede Datei, die aus den Einträgen `ik` liest, nennt auch `bereiche` — oder steht mit Grund in
   `OHNE_BEREICHE`.
2. Jede Datei, die Kompetenzen einer Lernsequenz über die Kanten liest (`lernsequenz` und
   `ik_kompetenz`), nennt auch `leitidee` — oder steht mit Grund in `OHNE_LEITIDEE`.

Nur ein grober Anhalt (das Wort muss vorkommen), aber er zwingt zur Entscheidung.
"""
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"

LIEST_IK = re.compile(r"""get\(\s*["']ik["']\s*\)|\bentry\.ik\b|\(\s*["']ik["']\s*,\s*["']pk["']""")
KENNT_BEREICHE = re.compile(r"bereiche|bereich_refs|quellen_des_eintrags|ueber_bereiche")

#: Datei → warum sie die Bereiche nicht kennen muss.
OHNE_BEREICHE: dict[str, str] = {}

#: Datei → warum sie die Bereichskanten nicht lesen muss.
OHNE_LEITIDEE = {
    "context/curriculum_abdeckung.py": "zählt aus den Einträgen (`bereiche_der_eintraege`); die Kanten nur für "
                                       "`anderswo`, und das gilt einzelnen Kompetenzen",
    "context/taxonomy.py": "nur Typnamen",
    "db/models.py": "nur Kommentare",
}


def _dateien():
    for p in sorted(APP.rglob("*.py")):
        yield p.relative_to(APP).as_posix(), p.read_text(encoding="utf-8")


def test_leser_der_eintraege_kennen_bereiche():
    offen = [name for name, text in _dateien()
             if "eintraege" in text and LIEST_IK.search(text) and not KENNT_BEREICHE.search(text)
             and name not in OHNE_BEREICHE]
    assert not offen, ("Liest `ik` aus Curriculum-Einträgen, kennt aber `bereiche` nicht (0.74, BR). "
                       "Bereiche mitlesen oder mit Grund in OHNE_BEREICHE eintragen: " + ", ".join(offen))


def test_leser_der_kanten_kennen_bereichsknoten():
    offen = [name for name, text in _dateien()
             if re.search(r"""["']lernsequenz["']""", text) and "ik_kompetenz" in text and "leitidee" not in text
             and name not in OHNE_LEITIDEE]
    assert not offen, ("Liest Kompetenzen einer Lernsequenz über die Kanten, kennt aber `leitidee` nicht "
                       "(ganze Bereiche, 0.74). Mitlesen oder mit Grund in OHNE_LEITIDEE: " + ", ".join(offen))


def test_ausnahmen_gibt_es_noch():
    namen = {name for name, _ in _dateien()}
    assert not (set(OHNE_BEREICHE) | set(OHNE_LEITIDEE)) - namen
