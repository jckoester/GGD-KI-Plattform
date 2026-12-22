"""Betriebsprüfung — die Werte, die nur auf Produktion gesetzt werden können.

Der Sicherheits-Audit ist im Code abgearbeitet (#1–#18). Was offen bleibt, sind
Einstellungen, deren Fehlen **nichts auslöst**: `ALLOWED_HOSTS` auf `*` heißt Host-Schutz
aus, ein Loopback-`TRUSTED_PROXIES` hinter einem Container-Proxy heißt falsche IP in jeder
Audit-Zeile. Genau diese Stillen prüft `pruefe_produktion`.

Jeder Test beschreibt, **was ohne den Befund passiert wäre** — sonst ist in einem Jahr
nicht mehr erkennbar, warum eine Warnung Warnung ist und ein Fehler Fehler.
"""
from datetime import date
from types import SimpleNamespace

import pytest

from app.core.production_check import ERROR, INFO, WARNING, pruefe_betrieb, pruefe_produktion


@pytest.fixture(autouse=True)
def _ohne_logo_aus_der_umgebung(monkeypatch):
    """Die Logo-Prüfung liest `os.environ` — eine fremde Logo-Adresse in der Shell soll die übrigen
    Tests („meldet nichts“) nicht rot färben."""
    for name in ("PUBLIC_SCHOOL_LOGO_URL", "PUBLIC_SCHOOL_LOGO_URL_LIGHT", "PUBLIC_SCHOOL_LOGO_URL_DARK"):
        monkeypatch.delenv(name, raising=False)


def _settings(**over):
    """Eine tadellose Produktionskonfiguration — jeder Test bricht genau eine Sache."""
    basis = dict(
        environment="production",
        school_secret="x" * 40,
        jwt_secret="y" * 40,
        litellm_master_key="sk-" + "z" * 30,
        litellm_system_key="sk-" + "s" * 30,
        allowed_hosts=["ki.beispielschule.de"],
        frontend_origin="https://ki.beispielschule.de",
        trusted_proxies=["172.16.0.0/12"],
        auth_debug_userinfo=False,
        litellm_proxy_url="http://litellm:4000",
        # Zu einer tadellosen Produktionskonfiguration gehört seit 09/2026 der
        # Mailversand: Ohne ihn verschwindet jede Krisen-Benachrichtigung im Log.
        smtp_host="mail.beispielschule.de",
        smtp_from="ki@beispielschule.de",
        # Seit 0.85 (BV): Aufträge zur Identifizierung an die Admins …
        crisis_notify_to=["it-leitung@beispielschule.de"],
        # … neue und offene Fälle an das Krisenteam, getrennt davon und mit mehr als
        # einer Adresse (Ferien, Krankheit).
        crisis_review_notify_to=["sozialarbeit@beispielschule.de", "beratung@beispielschule.de"],
        # Betrieb (0.76): Mail bei gescheiterten Läufen und knappem Speicher.
        ops_notify_to=["it@beispielschule.de"],
    )
    basis.update(over)
    return SimpleNamespace(**basis)


def _auth(**over):
    basis = dict(
        adapter="oauth",
        oauth={"jwks_url": "https://schule.example/idp/jwks"},
        group_role_map_dict={"admins": "admin", "kollegium": "teacher", "sozial": "review"},
        sso=SimpleNamespace(objection_groups=["keine_ki"]),
    )
    basis.update(over)
    return SimpleNamespace(**basis)


def _schuljahr(beginn=date(2026, 9, 14), ende=date(2027, 7, 28)):
    return SimpleNamespace(schuljahr="2026/27", beginn=beginn, ende=ende)


def _texte(befunde, level=None):
    return " | ".join(b.message for b in befunde if level is None or b.level == level)


def test_saubere_konfiguration_meldet_nichts():
    """Die Gegenprobe zu allem Folgenden — sonst prüfte die Suite nur ihre eigenen Fehler."""
    befunde = pruefe_produktion(
        _settings(), _auth(), _schuljahr(), heute=date(2026, 9, 20), umgebung={}
    )
    assert befunde == [], _texte(befunde)


# ── Betriebsmodus und Secrets (Audit #7, #9) ─────────────────────────────────


def test_ohne_systemschluessel_eine_warnung_kein_fehler():
    """Der Rückfall auf den Master-Key funktioniert — er soll nur auffallen (0.12, AP3)."""
    befunde = pruefe_produktion(
        _settings(litellm_system_key=""), _auth(), _schuljahr(), heute=date(2026, 9, 20)
    )
    assert "LITELLM_SYSTEM_KEY" in _texte(befunde, WARNING)
    assert "LITELLM_SYSTEM_KEY" not in _texte(befunde, ERROR)


def test_entwicklungsmodus_ist_ein_fehler():
    """`development` schaltet die Secret-Prüfung ab und Cookies ohne `secure`."""
    befunde = pruefe_produktion(_settings(environment="development"))
    assert "ENVIRONMENT" in _texte(befunde, ERROR)


@pytest.mark.parametrize(
    "feld,wert",
    [
        ("school_secret", "changeme"),
        ("jwt_secret", "kurz"),
        ("litellm_master_key", "sk-1234"),
    ],
)
def test_platzhalter_und_kurze_secrets(feld, wert):
    befunde = pruefe_produktion(_settings(**{feld: wert}))
    assert feld.upper() in _texte(befunde, ERROR)


# ── Host-Header (Audit #18) ──────────────────────────────────────────────────


def test_offener_host_header_ist_eine_warnung():
    """Kein Fehler — der Reverse-Proxy bleibt die primäre Absicherung."""
    befunde = pruefe_produktion(_settings(allowed_hosts=["*"]))
    assert "ALLOWED_HOSTS" in _texte(befunde, WARNING)


def test_eigener_hostname_fehlt_in_der_allowlist():
    """Der teure Fall: Die Plattform weist ihre eigene Adresse mit 400 ab.

    Deshalb Fehler und nicht Warnung — hier ist nicht der Schutz aus, sondern die
    Anwendung unerreichbar.
    """
    befunde = pruefe_produktion(
        _settings(allowed_hosts=["alt.beispielschule.de"],
                  frontend_origin="https://ki.beispielschule.de")
    )
    assert "ki.beispielschule.de" in _texte(befunde, ERROR)


# ── Audit-IP hinter dem Proxy (Audit #13) ────────────────────────────────────


def test_loopback_proxies_im_containerbetrieb():
    """Der Peer ist der nginx-Container, nicht 127.0.0.1.

    Mit Loopback-Vorgabe wird `X-Forwarded-For` verworfen — und im Audit-Log steht für
    **jede** Anfrage die Adresse des Proxys. Forensisch wertlos, ohne dass etwas
    fehlschlägt.
    """
    befunde = pruefe_produktion(_settings(trusted_proxies=["127.0.0.1", "::1"]))
    assert "TRUSTED_PROXIES" in _texte(befunde, WARNING)


def test_echtes_proxynetz_ist_in_ordnung():
    assert pruefe_produktion(_settings(trusted_proxies=["172.16.0.0/12"])) == []


def test_im_entwicklungsmodus_keine_proxy_warnung():
    """Lokal ist Loopback richtig — die Warnung gälte dort immer und würde stumpf."""
    befunde = pruefe_produktion(_settings(environment="development",
                                          trusted_proxies=["127.0.0.1"]))
    assert "TRUSTED_PROXIES" not in _texte(befunde)


# ── Anmeldung ────────────────────────────────────────────────────────────────


def test_pii_debugflag(monkeypatch):
    """Audit #15: schreibt bei jedem Login Klarnamen ins Log."""
    befunde = pruefe_produktion(_settings(auth_debug_userinfo=True))
    assert "AUTH_DEBUG_USERINFO" in _texte(befunde, ERROR)


def test_testadapter_in_produktion():
    befunde = pruefe_produktion(_settings(), _auth(adapter="yaml_test", oauth={}))
    assert "yaml_test" in _texte(befunde, ERROR)


def test_fehlende_jwks_url():
    """Audit #6 — ohne sie bleibt die ID-Token-Signatur ungeprüft."""
    befunde = pruefe_produktion(_settings(), _auth(oauth={}))
    assert "jwks_url" in _texte(befunde, ERROR)


def test_ohne_review_zuordnung_fehlt_das_krisenteam():
    befunde = pruefe_produktion(
        _settings(), _auth(group_role_map_dict={"admins": "admin"})
    )
    assert "review" in _texte(befunde, WARNING)


# ── Proxy-Adresse und Schuljahr ──────────────────────────────────────────────


def test_proxy_auf_localhost():
    """Im Container ist das die Anwendung selbst — jeder Chat scheitert."""
    befunde = pruefe_produktion(_settings(litellm_proxy_url="http://localhost:4000"))
    assert "LITELLM_PROXY_URL" in _texte(befunde, ERROR)


def test_schuljahr_abgelaufen():
    """Der Produktivfall vom 30.08.2026: Config führt noch 2025/26.

    Folge: Der Zuteilungslauf findet nie eine Unterrichtswoche, Budgets wachsen nicht,
    der Jahreswechsel-Reset löst nicht aus.
    """
    befunde = pruefe_produktion(
        _settings(), _auth(),
        _schuljahr(beginn=date(2025, 9, 15), ende=date(2026, 7, 29)),
        heute=date(2026, 8, 31),
    )
    assert "außerhalb des konfigurierten Schuljahres" in _texte(befunde, ERROR)


def test_sommerferien_sind_nur_ein_hinweis():
    """Q: Vor dem ersten Schultag und nach dem letzten bis zum Stichtag — Normalbetrieb."""
    for heute in (date(2026, 8, 20), date(2027, 7, 30)):
        befunde = pruefe_produktion(_settings(), _auth(), _schuljahr(), heute=heute)
        assert _texte(befunde, ERROR) == "", _texte(befunde)
        assert _texte(befunde, INFO).startswith("Sommerferien"), _texte(befunde)


def test_ferien_im_laufenden_schuljahr_sind_kein_befund():
    """Nur außerhalb des Schuljahres ist ein Fehler — Ferien sind Normalbetrieb."""
    befunde = pruefe_produktion(
        _settings(), _auth(), _schuljahr(), heute=date(2026, 12, 24)
    )
    assert befunde == [], _texte(befunde)


def test_ohne_optionale_quellen_laeuft_die_pruefung_durch():
    """auth.yaml oder school_year.yaml unlesbar: Die übrigen Prüfungen sollen greifen."""
    assert pruefe_produktion(_settings(), None, None) == []


# ── Krisen-Benachrichtigung ──────────────────────────────────────────────────
#
# Ohne SMTP verschwindet jede Benachrichtigung zu einem Krisenfall still im Log.
# Das ist die Sorte Ausfall, die niemand bemerkt, bis sie zählt.

def _mail_befunde(**over):
    befunde = pruefe_produktion(_settings(**over), _auth(), _schuljahr(),
                                heute=date(2026, 9, 20))
    # `CRISIS_NOTIFY_TO` ist **kein** Teilstring von `CRISIS_REVIEW_NOTIFY_TO`; beide
    # müssen deshalb einzeln genannt werden, sonst rutschen die Befunde durch
    # und die Prüfungen unten wären grün, ohne etwas zu sehen.
    schluessel = ("SMTP", "CRISIS_NOTIFY_TO", "CRISIS_REVIEW_NOTIFY_TO")
    return [b for b in befunde if any(s in b.message for s in schluessel)]


def test_fehlendes_smtp_ist_ein_fehler():
    befunde = _mail_befunde(smtp_host="", smtp_from="", crisis_review_notify_to=[])
    assert [b.level for b in befunde] == ["error"]


def test_ohne_krisenteam_ist_ein_fehler():
    """Eingerichtet, aber niemand im Krisenteam, an den neue Fälle gingen."""
    befunde = _mail_befunde(crisis_review_notify_to=[])
    assert [b.level for b in befunde] == ["error"]
    assert "CRISIS_REVIEW_NOTIFY_TO" in befunde[0].message


def test_ein_einzelnes_postfach_im_krisenteam_ist_eine_warnung():
    # Ein einzelnes Postfach erreicht in den Ferien oder bei Krankheit niemanden.
    befunde = _mail_befunde(crisis_review_notify_to=["a@beispielschule.de"])
    assert [b.level for b in befunde] == ["warning"]


def test_vollstaendige_konfiguration_meldet_nichts():
    assert _mail_befunde() == []


# ── Aufträge zur Identifizierung: eigenes Postfach (seit 0.85) ───────────────
#
# Ein offener Auftrag blockiert den Abschluss eines Krisenfalls. Ohne eigene Empfänger
# erfahren die Admins davon nur über den Zähler in der Oberfläche.

def test_fehlende_admin_empfaenger_sind_ein_fehler():
    befunde = _mail_befunde(crisis_notify_to=[])
    assert [b.level for b in befunde] == ["error"]
    assert "CRISIS_NOTIFY_TO" in befunde[0].message


def test_ohne_smtp_wird_die_admin_liste_nicht_zusaetzlich_gemeldet():
    """Ein Befund je Ursache. Wer gar kein SMTP hat, braucht nicht zwei Zeilen."""
    befunde = _mail_befunde(smtp_host="", smtp_from="",
                            crisis_notify_to=[], crisis_review_notify_to=[])
    assert len(befunde) == 1
    assert "SMTP" in befunde[0].message


def test_identische_listen_sind_eine_warnung():
    """Erlaubt, aber eine Entscheidung, die man getroffen haben sollte.

    Die Admins sehen seit 0.85 keine Meldungen; ein gemeinsames Postfach brächte sie trotzdem
    dorthin — deshalb Warnung statt Schweigen, aber kein Fehler.
    """
    gleiche = ["a@beispielschule.de", "b@beispielschule.de"]
    befunde = _mail_befunde(crisis_notify_to=gleiche, crisis_review_notify_to=gleiche)
    stufen = [b.level for b in befunde]
    assert "warning" in stufen
    assert "error" not in stufen
    assert any("selben Postfach" in b.message for b in befunde)


def test_verschiedene_listen_melden_nichts():
    assert _mail_befunde(
        crisis_notify_to=["a@beispielschule.de"],
        crisis_review_notify_to=["b@beispielschule.de", "c@beispielschule.de"],
    ) == []


def test_leere_widerspruchsgruppen_sind_ein_hinweis():
    """0.72, Päckchen BP (F4): leer heißt aus — Hinweis, kein Fehler."""
    from app.core.production_check import _pruefe_auth

    befunde = _pruefe_auth(_auth(sso=SimpleNamespace(objection_groups=[])), True)
    treffer = [b for b in befunde if "objection_groups" in b.message]
    assert len(treffer) == 1 and treffer[0].level == INFO
    assert not [b for b in _pruefe_auth(_auth(), True) if "objection_groups" in b.message]


def _sso(roh: dict):
    from app.auth.config import SsoConfig

    return SsoConfig.model_validate(roh)


def test_objection_groups_zu_tief_eingerueckt_ist_ein_fehler():
    """Dev, 29.11.2026: Die Zeile stand unter `sso.groups` — die Liste war leer, ohne Meldung."""
    from app.core.production_check import _pruefe_auth

    sso = _sso({"groups": {"school_class": "^Klasse\\.(.+)$", "objection_groups": ["keine_ki"]}})
    assert sso.objection_groups == []
    befunde = _pruefe_auth(_auth(sso=sso), True)
    assert any("objection_groups" in b.message and b.level == ERROR for b in befunde)


def test_unbekannter_schluessel_ist_eine_warnung():
    from app.core.production_check import _pruefe_auth

    sso = _sso({"objection_group": ["keine_ki"], "groups": {"klasse": "x"}, "objection_groups": ["k"]})
    texte = [b.message for b in _pruefe_auth(_auth(sso=sso), True) if b.level == WARNING]
    assert any("`sso.objection_group`" in t for t in texte)
    assert any("`sso.groups.klasse`" in t for t in texte)


def test_saubere_sso_ohne_meldung_zu_schluesseln():
    from app.core.production_check import _pruefe_auth

    sso = _sso({"groups": {"school_class": "^Klasse\\.(.+)$"}, "objection_groups": ["keine_ki"]})
    assert not [b for b in _pruefe_auth(_auth(sso=sso), True) if "Schlüssel" in b.message
                or "objection_groups" in b.message]


# ── Betrieb (0.76) ───────────────────────────────────────────────────────────

def test_ops_notify_to_leer_ist_eine_warnung():
    befunde = pruefe_produktion(_settings(ops_notify_to=[]))
    assert any(b.level == WARNING and "OPS_NOTIFY_TO" in b.message for b in befunde)


def test_ops_notify_to_ohne_smtp_kein_eigener_befund():
    befunde = pruefe_produktion(_settings(ops_notify_to=[], smtp_host=""))
    assert not any("OPS_NOTIFY_TO" in b.message for b in befunde)


def _betrieb(tmp_path, frei_gb=500, **laeufe):
    from collections import namedtuple
    from datetime import datetime, timedelta, timezone

    from app.betrieb.laeufe import schreibe_status
    from app.betrieb.zustand import GB, ermittle

    jetzt = datetime(2026, 12, 2, 7, 0, tzinfo=timezone.utc)
    for name, (vor_h, code) in laeufe.items():
        schreibe_status(tmp_path, name, beginn=jetzt - timedelta(hours=vor_h), ende=jetzt,
                        exit_code=code, ausgabe=["erste", "Boom"])
    n = namedtuple("N", "total used free")
    return ermittle(tmp_path, jetzt, warn_prozent=10, warn_gb=5,
                    disk_usage=lambda _p: n(1000 * GB, 0, int(frei_gb * GB)))


def test_betrieb_in_ordnung_ohne_befunde(tmp_path):
    assert pruefe_betrieb(_betrieb(tmp_path, cleanup_oauth=(2, 0))) == []


def test_betrieb_gescheitert_und_ueberfaellig_sind_warnungen(tmp_path):
    befunde = pruefe_betrieb(_betrieb(tmp_path, cleanup_oauth=(2, 1), cleanup_feedback=(60, 0)))
    texte = {b.message for b in befunde if b.level == WARNING}
    assert any("`cleanup_oauth` ist gescheitert (Exit-Code 1). Letzte Zeile: Boom" in t for t in texte)
    assert any("`cleanup_feedback` ist überfällig (zuletzt 29.11.2026 19:00 UTC)" in t for t in texte)
    assert any("noch nie gelaufen" in t for t in texte)     # Referenz 60 h alt → tägliche ohne Datei
    assert not any(b.level == ERROR for b in befunde)


def test_knapper_speicher_ist_ein_fehler(tmp_path):
    befunde = pruefe_betrieb(_betrieb(tmp_path, frei_gb=3, cleanup_oauth=(2, 0)))
    assert [b.level for b in befunde] == [ERROR]
    assert "3,0 GB von 1000 GB frei" in befunde[0].message


def test_ohne_statusdateien_nur_info(tmp_path):
    befunde = pruefe_betrieb(_betrieb(tmp_path / "fehlt"))
    assert [b.level for b in befunde] == [INFO]


def test_zustand_nicht_ermittelbar(tmp_path):
    assert [b.level for b in pruefe_betrieb(None)] == [WARNING]


# ── Logo auf einem anderen Server (Hilfe-Durchsicht D, Schritt 11) ───────────────
# Ohne den Befund: Nach dem Update mit der CSP `img-src 'self'` fehlt das Logo, und niemand weiß warum.

def _logo_befunde(**umgebung):
    return [b for b in pruefe_produktion(_settings(), umgebung=umgebung) if "LOGO" in b.message]


def test_logo_auf_anderem_server_warnt():
    befunde = _logo_befunde(PUBLIC_SCHOOL_LOGO_URL_LIGHT="https://www.beispielschule.de/logo.png")
    assert len(befunde) == 1 and befunde[0].level == WARNING
    assert "www.beispielschule.de" in befunde[0].message and "/static/" in befunde[0].message


def test_logo_protokollrelativ_warnt():
    assert _logo_befunde(PUBLIC_SCHOOL_LOGO_URL="//cdn.example/logo.svg")


@pytest.mark.parametrize("wert", ["", "/static/logo.png", "https://ki.beispielschule.de/static/logo.png"])
def test_logo_lokal_oder_eigene_adresse_ist_in_ordnung(wert):
    assert _logo_befunde(PUBLIC_SCHOOL_LOGO_URL=wert) == []
