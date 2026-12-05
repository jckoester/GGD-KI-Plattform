"""Die Benachrichtigung über Krisenfälle (AP2).

Zwei Zusagen: Sie sagt **dass** etwas zu tun ist, nicht **was** passiert ist — und
sie überschwemmt niemanden.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.config import settings
from app.crisis import benachrichtigung as b
from app.mail.sender import Versandergebnis

JETZT = datetime(2026, 9, 10, 12, 0, tzinfo=timezone.utc)


class TestText:

    def test_nennt_zahl_und_weg(self):
        text = b.text(offen=3, aelteste_tage=5)
        assert "3" in text
        assert "5 Tagen" in text
        assert "/review" in text  # seit 0.85 das Krisenteam

    def test_kann_gar_nichts_verraten(self):
        """Die stärkere Zusage: Der Text **bekommt** nichts Verräterisches.

        Eine Wortsuche im Ergebnis wäre die schwächere Prüfung — und sie stolperte
        prompt über den eigenen Erklärsatz („weder Person noch Kategorie noch
        Inhalt"). Was zählt, ist die Signatur: zwei Zahlen, sonst nichts. Wer hier
        Kategorie oder Pseudonym ergänzt, bricht diesen Test.
        """
        import inspect
        parameter = list(inspect.signature(b.text).parameters)
        assert parameter == ["offen", "aelteste_tage"]

    def test_keine_kategorie_aus_der_konfiguration_taucht_auf(self):
        """Gegenprobe am echten Bestand — die Signatur allein prüft nur die Absicht."""
        from app.crisis.config import load_crisis_triggers

        text = b.text(offen=1, aelteste_tage=0).lower()
        for regel in load_crisis_triggers().triggers:
            assert regel.category.lower() not in text, regel.category

    def test_sagt_ausdruecklich_was_fehlt(self):
        # Sonst liest sich die Kargheit wie ein Versehen.
        text = b.text(offen=1, aelteste_tage=None)
        assert "weder Person noch Kategorie noch Inhalt" in text

    def test_heute_eingegangen_statt_null_tage(self):
        assert "heute eingegangen" in b.text(offen=1, aelteste_tage=0)

    def test_ohne_offenen_fall_kein_altersangabe(self):
        text = b.text(offen=0, aelteste_tage=None)
        assert "Ältester" not in text


class _Sitzung:
    def __init__(self, werte):
        self._werte = list(werte)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def scalar(self, *a, **kw):
        return self._werte.pop(0)


def _factory(im_fenster, offen, aeltestes):
    return lambda: _Sitzung([im_fenster, offen, aeltestes])


class TestDaempfung:

    @pytest.mark.asyncio
    async def test_das_erste_flag_im_fenster_verschickt(self, monkeypatch):
        monkeypatch.setattr(settings, "crisis_review_notify_to", ["a@example.org"])
        versendet = []

        async def sender(betreff, text, empfaenger):
            versendet.append(betreff)
            return Versandergebnis(True)

        ok = await b.benachrichtige(
            _factory(1, 1, JETZT), sender=sender, jetzt=JETZT
        )
        assert ok is True and len(versendet) == 1

    @pytest.mark.asyncio
    async def test_weitere_flags_im_fenster_schweigen(self, monkeypatch):
        """Eine Klasse, die dasselbe Wort ausprobiert, löst zwanzig Flags aus —
        die einundzwanzigste Mail liest niemand mehr."""
        monkeypatch.setattr(settings, "crisis_review_notify_to", ["a@example.org"])
        versendet = []

        async def sender(betreff, text, empfaenger):
            versendet.append(betreff)
            return Versandergebnis(True)

        ok = await b.benachrichtige(
            _factory(7, 7, JETZT), sender=sender, jetzt=JETZT
        )
        assert ok is False and versendet == []

    @pytest.mark.asyncio
    async def test_die_daempfung_braucht_keinen_gemerkten_zustand(self):
        """Sie zählt die Flags im Fenster — neustartfest und über Prozesse hinweg.

        Ein gemerkter „letzter Versand" läge im Arbeitsspeicher: weg beim Neustart,
        je Arbeitsprozess ein eigener.
        """
        import inspect
        quelle = inspect.getsource(b)
        assert "global " not in quelle


class TestInhaltDerLage:

    @pytest.mark.asyncio
    async def test_alter_des_aeltesten_faelle_wird_berechnet(self, monkeypatch):
        monkeypatch.setattr(settings, "crisis_review_notify_to", ["a@example.org"])
        gesendet = {}

        async def sender(betreff, text, empfaenger):
            gesendet["text"] = text
            return Versandergebnis(True)

        await b.benachrichtige(
            _factory(1, 4, JETZT - timedelta(days=12)), sender=sender, jetzt=JETZT
        )
        assert "12 Tagen" in gesendet["text"]
        assert "4" in gesendet["text"]

    @pytest.mark.asyncio
    async def test_zeitzonenlose_zeitstempel_kippen_die_rechnung_nicht(self, monkeypatch):
        """Postgres kann `timestamp without time zone` liefern — dann scheitert die
        Subtraktion, und die Benachrichtigung ginge gar nicht raus."""
        monkeypatch.setattr(settings, "crisis_review_notify_to", ["a@example.org"])
        gesendet = {}

        async def sender(betreff, text, empfaenger):
            gesendet["text"] = text
            return Versandergebnis(True)

        naiv = (JETZT - timedelta(days=3)).replace(tzinfo=None)
        await b.benachrichtige(_factory(1, 1, naiv), sender=sender, jetzt=JETZT)
        assert "3 Tagen" in gesendet["text"]


# ── Einsicht-Anträge ────────────────────────────────────────────────────────────


class TestEmpfaengerDerMeldung:

    @pytest.mark.asyncio
    async def test_neue_meldung_geht_ans_krisenteam_nicht_an_die_admins(self, monkeypatch):
        """Seit 0.85 (BV, F3/F7): Die Admins sehen keine Meldungen."""
        monkeypatch.setattr(settings, "crisis_notify_to", ["admins@example.org"])
        monkeypatch.setattr(settings, "crisis_review_notify_to", ["team@example.org"])
        gesehen = {}

        async def sender(betreff, text, empfaenger):
            gesehen["empfaenger"] = empfaenger
            return Versandergebnis(True)

        await b.benachrichtige(_factory(1, 1, JETZT), sender=sender, jetzt=JETZT)
        assert gesehen["empfaenger"] == ["team@example.org"]


def _auftrags_factory(offen):
    return lambda: _Sitzung([offen])


class TestAuftragstext:

    def test_nennt_zahl_und_weg(self):
        text = b.auftragstext(offen=2)
        assert "2" in text
        assert "/flags" in text

    def test_kann_gar_nichts_verraten(self):
        """Geprüft wird die **Signatur**: eine Zahl, keine Fall-Nummer, kein Pseudonym.

        Mit Fall-Nummer und Mail allein ließe sich sonst schon zuordnen.
        """
        import inspect
        assert list(inspect.signature(b.auftragstext).parameters) == ["offen"]

    def test_keine_kategorie_aus_der_konfiguration_taucht_auf(self):
        from app.crisis.config import load_crisis_triggers

        text = b.auftragstext(offen=1).lower()
        for regel in load_crisis_triggers().triggers:
            assert regel.category.lower() not in text, regel.category

    def test_sagt_ausdruecklich_was_fehlt(self):
        assert "weder Fall noch Person" in b.auftragstext(1)


class TestAuftragsbenachrichtigung:

    @pytest.mark.asyncio
    async def test_geht_an_die_admins_nicht_ans_krisenteam(self, monkeypatch):
        monkeypatch.setattr(settings, "crisis_notify_to", ["admins@example.org"])
        monkeypatch.setattr(settings, "crisis_review_notify_to", ["team@example.org"])
        gesehen = {}

        async def sender(betreff, text, empfaenger):
            gesehen["empfaenger"] = empfaenger
            return Versandergebnis(True)

        ok = await b.benachrichtige_auftrag(_auftrags_factory(1), sender=sender)
        assert ok is True
        assert gesehen["empfaenger"] == ["admins@example.org"]

    @pytest.mark.asyncio
    async def test_leere_admin_liste_faellt_nicht_aufs_krisenteam_zurueck(self, monkeypatch):
        monkeypatch.setattr(settings, "crisis_notify_to", [])
        monkeypatch.setattr(settings, "crisis_review_notify_to", ["team@example.org"])
        gesehen = {}

        async def sender(betreff, text, empfaenger):
            gesehen["empfaenger"] = empfaenger
            return Versandergebnis(False, "keine Empfänger")

        await b.benachrichtige_auftrag(_auftrags_factory(1), sender=sender)
        assert gesehen["empfaenger"] == []

    @pytest.mark.asyncio
    async def test_jeder_auftrag_verschickt_keine_daempfung(self, monkeypatch):
        """Aufträge erteilt nur das Krisenteam, je Einsicht einer — eine Flut gibt es nicht."""
        monkeypatch.setattr(settings, "crisis_notify_to", ["a@example.org"])
        versendet = []

        async def sender(betreff, text, empfaenger):
            versendet.append(betreff)
            return Versandergebnis(True)

        for offen in (1, 2, 3):
            await b.benachrichtige_auftrag(_auftrags_factory(offen), sender=sender)
        assert len(versendet) == 3
