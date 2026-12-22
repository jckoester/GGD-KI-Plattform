"""Betriebswerte gegen die Anforderungen des Sicherheits-Audits prüfen.

Der Audit (`Sicherheits-Audit-Plan.md`, #1–#18) ist **im Code** vollständig abgearbeitet.
Was danach offen bleibt, sind Werte, die nur auf der Produktion gesetzt werden können —
und ein Teil davon fällt **still** aus, wenn er fehlt: `ALLOWED_HOSTS` steht auf `*` und
der Host-Schutz ist einfach aus, `TRUSTED_PROXIES` passt nicht zum Netz und die Audit-IP
zeigt auf den Reverse-Proxy statt auf die Nutzer:in. Kein Fehler, keine Meldung.

Diese Prüfung macht daraus eine Ausgabe. Sie ist bewusst **rein lokal**: kein Netz, keine
Datenbank, kein laufender Proxy. Damit läuft sie vor dem ersten Start, im Container und in
der CI gleichermaßen — und was sie nicht beantworten kann, sagt sie (siehe
``NICHT_PRUEFBAR``).

Die Modell- und Preisseite prüft `check_litellm_config.py`; beides zusammen ergibt die
Inbetriebnahme-Prüfung.
"""
from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Optional
from urllib.parse import urlparse, urlsplit

ERROR = "error"
WARNING = "warning"
INFO = "info"


@dataclass(frozen=True)
class Befund:
    level: str
    message: str


# Was diese Prüfung grundsätzlich nicht sehen kann — gehört in die Ausgabe, damit ein
# grüner Lauf nicht mit „alles erledigt" verwechselt wird.
NICHT_PRUEFBAR = (
    "Ob die `review`-Rolle tatsächlich vergeben ist (Krisenteam) — die Zuordnung "
    "steht in der Datenbank: /settings/users, Rollenfilter `review`.",
    "Ob der Reverse-Proxy TLS erzwingt und die Security-Header setzt (Audit #5) — das "
    "steht in der nginx-/Caddy-Konfiguration, nicht hier.",
    "Ob die Secrets nicht doch irgendwo veröffentlicht wurden.",
)


def _ist_platzhalter(wert: str, platzhalter: set[str], mindestlaenge: int) -> bool:
    return len(wert or "") < mindestlaenge or (wert or "").lower() in platzhalter


def pruefe_produktion(
    settings: Any,
    auth_config: Any = None,
    schuljahr: Any = None,
    heute: Optional[date] = None,
    umgebung: Optional[Mapping[str, str]] = None,
    stichtag: str = "08-01",
) -> list[Befund]:
    """Gleicht die Betriebswerte ab. ``auth_config``/``schuljahr`` optional (dann übersprungen).

    ``umgebung``: die Umgebungsvariablen (Vorgabe ``os.environ``) — für die ``PUBLIC_…``-Werte des
    Frontends, die nicht in ``settings`` stehen. ``stichtag``: MM-TT von der Ferienseite (Q) — er
    trennt den Sommer zwischen zwei Jahren von einem fehlenden neuen Jahr."""
    from app.config import _MIN_SECRET_LEN, _PLACEHOLDER_MASTER_KEYS, _PLACEHOLDER_SECRETS

    befunde: list[Befund] = []
    ist_produktion = str(getattr(settings, "environment", "")).lower() == "production"

    # ── Betriebsmodus ────────────────────────────────────────────────────────
    if not ist_produktion:
        befunde.append(Befund(
            ERROR,
            f"ENVIRONMENT={getattr(settings, 'environment', '')!r}. In Produktion muss "
            f"'production' stehen: Nur dann werden schwache Secrets beim Start abgelehnt "
            f"und Cookies mit `secure` gesetzt.",
        ))

    # ── Secrets (Audit #7, #9) ───────────────────────────────────────────────
    for name, attr, platzhalter, mindest in (
        ("SCHOOL_SECRET", "school_secret", _PLACEHOLDER_SECRETS, _MIN_SECRET_LEN),
        ("JWT_SECRET", "jwt_secret", _PLACEHOLDER_SECRETS, _MIN_SECRET_LEN),
        ("LITELLM_MASTER_KEY", "litellm_master_key", _PLACEHOLDER_MASTER_KEYS, 20),
    ):
        if _ist_platzhalter(getattr(settings, attr, "") or "", platzhalter, mindest):
            befunde.append(Befund(
                ERROR,
                f"{name} fehlt, ist ein bekannter Platzhalter oder kürzer als {mindest} "
                f"Zeichen. Mit ENVIRONMENT=production startet die Anwendung damit nicht.",
            ))

    if not (getattr(settings, "litellm_system_key", "") or ""):
        befunde.append(Befund(
            WARNING,
            "LITELLM_SYSTEM_KEY ist nicht gesetzt — Einbettungen für Suche und Import "
            "laufen über den Master-Key. Kein Fehler, aber jede Suche trägt dann den "
            "Schlüssel, der alles darf. Anlegen: docs/admin/installation.md, "
            "Abschnitt „Systemschlüssel“.",
        ))

    # ── Host-Header (Audit #18) ──────────────────────────────────────────────
    hosts = list(getattr(settings, "allowed_hosts", []) or [])
    if not hosts or hosts == ["*"]:
        befunde.append(Befund(
            WARNING,
            "ALLOWED_HOSTS steht auf '*' — der Host-Header-Schutz ist AUS. Kein Fehler, "
            "aber auch keine zweite Verteidigungslinie neben dem Reverse-Proxy. In "
            "Produktion die echten Hostnamen setzen, z. B. [\"ki.beispielschule.de\"].",
        ))
    else:
        origin = str(getattr(settings, "frontend_origin", "") or "")
        host = urlparse(origin).hostname
        if host and host not in hosts:
            befunde.append(Befund(
                ERROR,
                f"FRONTEND_ORIGIN zeigt auf '{host}', ALLOWED_HOSTS kennt diesen Namen "
                f"nicht ({hosts}). Anfragen an die eigene Adresse werden mit 400 "
                f"abgewiesen — die Plattform ist dann nicht erreichbar.",
            ))

    # ── Audit-IP hinter dem Proxy (Audit #13) ────────────────────────────────
    proxies = list(getattr(settings, "trusted_proxies", []) or [])
    if ist_produktion and all(_ist_loopback(p) for p in proxies):
        befunde.append(Befund(
            WARNING,
            f"TRUSTED_PROXIES enthält nur Loopback-Adressen ({proxies}). Im Compose-Betrieb "
            f"ist der direkte Peer aber der nginx-CONTAINER mit einer Adresse aus dem "
            f"Docker-Netz — `X-Forwarded-For` wird dann verworfen, und im Audit-Log steht "
            f"für JEDE Anfrage die Adresse des Proxys statt der Nutzer:in. Das Netz "
            f"eintragen (z. B. [\"172.16.0.0/12\"]) oder die konkrete Container-Adresse.",
        ))

    # ── Anmeldung ────────────────────────────────────────────────────────────
    if getattr(settings, "auth_debug_userinfo", False):
        befunde.append(Befund(
            ERROR,
            "AUTH_DEBUG_USERINFO=true — bei jedem Login werden die vollständigen "
            "SSO-Claims samt Klarnamen ins Log geschrieben (Audit #15). Nur zur "
            "Fehlersuche, nie im Dauerbetrieb.",
        ))

    if auth_config is not None:
        befunde += _pruefe_auth(auth_config, ist_produktion)

    # ── Proxy-Adresse ────────────────────────────────────────────────────────
    proxy_url = str(getattr(settings, "litellm_proxy_url", "") or "")
    if ist_produktion and urlparse(proxy_url).hostname in {"localhost", "127.0.0.1", "::1"}:
        befunde.append(Befund(
            ERROR,
            f"LITELLM_PROXY_URL zeigt auf {proxy_url!r}. Im Container ist das die "
            f"Anwendung selbst — jeder Chat scheitert mit „Connection refused\", während "
            f"alles andere normal aussieht. Im Compose-Betrieb: http://litellm:4000",
        ))

    # ── Schuljahr ────────────────────────────────────────────────────────────
    if schuljahr is not None:
        from app.planning.calendar import in_den_sommerferien

        tag = heute or date.today()
        if (tag < schuljahr.beginn or tag > schuljahr.ende) and in_den_sommerferien(
            schuljahr, tag, stichtag
        ):
            # Sommer zwischen zwei Schuljahren (Q): Normalbetrieb, nur ein Hinweis.
            befunde.append(Befund(
                INFO,
                f"Sommerferien: Heute ({tag}) liegt außerhalb des Schuljahres "
                f"{schuljahr.schuljahr} ({schuljahr.beginn} – {schuljahr.ende}). Bis zum "
                f"ersten Schultag teilt der wöchentliche Zuteilungslauf nichts zu.",
            ))
        elif tag < schuljahr.beginn or tag > schuljahr.ende:
            befunde.append(Befund(
                ERROR,
                f"Heute ({tag}) liegt außerhalb des konfigurierten Schuljahres "
                f"{schuljahr.schuljahr} ({schuljahr.beginn} – {schuljahr.ende}). Der "
                f"wöchentliche Zuteilungslauf findet nie eine Unterrichtswoche: Budgets "
                f"wachsen nicht, der Jahreswechsel-Reset löst nicht aus. Das neue Schuljahr "
                f"auf der Ferienseite (/settings/holidays) eintragen. "
                f"→ docs/runbooks/schuljahreswechsel.md",
            ))

    # ── Knotentyp-Taxonomie (ADR-018) ────────────────────────────────────────
    # Nur der datenbankfreie Teil — die Prüfung gegen den Bestand braucht eine
    # Verbindung und läuft deshalb beim Start des Backends (`taxonomy_check.py`),
    # nicht hier. Was hier auffällt, verhindert dort ohnehin den Start; diese Ausgabe
    # nimmt den Befund nur vor.
    from app.context.taxonomy_check import pruefe_altlast, pruefe_taxonomie

    for satz in pruefe_taxonomie():
        befunde.append(Befund(
            ERROR,
            f"Taxonomie (app/context/taxonomy.yaml ist Systemdatei, ADR-018): {satz}",
        ))

    altlast = pruefe_altlast()
    if altlast:
        befunde.append(Befund(WARNING, altlast))

    # ── Krisen-Benachrichtigung ──────────────────────────────────────────────
    #
    # Ohne diese Werte verschwindet jede Benachrichtigung zu einem Krisenfall still
    # im Log. Das ist genau die Sorte Ausfall, die niemand bemerkt, bis sie zählt —
    # deshalb steht sie hier und nicht nur in der Doku.
    smtp_host = getattr(settings, "smtp_host", "")
    smtp_from = getattr(settings, "smtp_from", "")
    # Seit 0.85 (BV): Fälle ans Krisenteam, Aufträge zur Identifizierung an die Admins.
    team = getattr(settings, "crisis_review_notify_to", []) or []
    admins = getattr(settings, "crisis_notify_to", []) or []

    if not smtp_host or not smtp_from:
        befunde.append(Befund(
            ERROR,
            "SMTP ist nicht vollständig konfiguriert (SMTP_HOST/SMTP_FROM). "
            "Benachrichtigungen zu Krisenfällen werden dann nur ins Log geschrieben "
            "— gesehen hat sie damit niemand.",
        ))
    elif not team:
        befunde.append(Befund(
            ERROR,
            "CRISIS_REVIEW_NOTIFY_TO ist leer. Das Krisenteam erfährt von neuen Fällen "
            "dann nur über den Zähler in der Plattform — den sieht, wer sich anmeldet.",
        ))
    elif len(team) == 1:
        befunde.append(Befund(
            WARNING,
            "CRISIS_REVIEW_NOTIFY_TO nennt nur eine Adresse. Ein einzelnes Postfach "
            "erreicht in den Ferien oder bei Krankheit niemanden.",
        ))

    # ── Aufträge zur Identifizierung: eigene Empfänger, eigener Befund ───────
    #
    # Ein offener Auftrag blockiert den Abschluss eines Krisenfalls. Ohne diesen Wert
    # erfahren die Admins davon nur über den Zähler in der Oberfläche.
    if smtp_host and smtp_from and not admins:
        befunde.append(Befund(
            ERROR,
            "CRISIS_NOTIFY_TO ist leer. Aufträge des Krisenteams zur Identifizierung lösen "
            "dann keine Mail an die Admins aus; ein Auftrag kann unbemerkt liegen bleiben "
            "und blockiert solange den Fall.",
        ))
    elif admins and set(admins) == set(team):
        # Kein Fehler — es kann eine bewusste Entscheidung sein. Aber die Admins sehen seit
        # 0.85 keine Meldungen (F3); ein gemeinsames Postfach brächte sie trotzdem dorthin.
        befunde.append(Befund(
            WARNING,
            "CRISIS_REVIEW_NOTIFY_TO und CRISIS_NOTIFY_TO nennen dieselben Adressen. "
            "Meldungen für das Krisenteam und Aufträge an die Admins landen damit im "
            "selben Postfach — technisch erlaubt, aber die Trennung der Rollen lebt davon.",
        ))

    # ── Logo von einem anderen Server (Hilfe-Durchsicht D, Schritt 11) ───────
    befunde += _pruefe_logo(settings, os.environ if umgebung is None else umgebung)

    # ── Betrieb (0.76): Mail bei gescheiterten Läufen und knappem Speicher ───
    if smtp_host and smtp_from and not (getattr(settings, "ops_notify_to", []) or []):
        befunde.append(Befund(
            WARNING,
            "OPS_NOTIFY_TO ist leer. Gescheiterte oder überfällige automatische Läufe und "
            "knapper Speicherplatz stehen dann nur unter Betrieb → System-Status — eine Mail "
            "geht nicht hinaus.",
        ))

    return befunde


_LOGO_VARIABLEN = ("PUBLIC_SCHOOL_LOGO_URL", "PUBLIC_SCHOOL_LOGO_URL_LIGHT", "PUBLIC_SCHOOL_LOGO_URL_DARK")


def _pruefe_logo(settings: Any, umgebung: Mapping[str, str]) -> list[Befund]:
    """Ein Logo auf einem anderen Server zeigt die Plattform nicht an: Die CSP in nginx lässt Bilder
    nur von der eigenen Adresse zu (`img-src 'self' data: blob:`). Ohne diesen Befund fiele das erst
    am fehlenden Logo nach einem Update auf. Eigene Adresse = Herkunft von ``frontend_origin``."""
    eigene = urlsplit(str(getattr(settings, "frontend_origin", "") or ""))
    befunde = []
    for name in _LOGO_VARIABLEN:
        wert = (umgebung.get(name) or "").strip()
        if not re.match(r"^(?:[a-z][a-z0-9+.-]*:)?//", wert, re.I):
            continue  # leer oder ein Pfad wie /static/logo.png
        ziel = urlsplit(wert if "://" in wert else f"https:{wert}")
        if eigene.netloc and ziel.netloc.lower() == eigene.netloc.lower():
            continue
        befunde.append(Befund(
            WARNING,
            f"{name} zeigt auf einen anderen Server ({ziel.netloc}). Die Content-Security-Policy "
            "lässt Bilder nur von der eigenen Adresse zu — das Logo erscheint nicht. Datei nach "
            "`static/` legen und `/static/…` eintragen, dann das Frontend neu bauen.",
        ))
    return befunde


def pruefe_betrieb(zustand: Any) -> list[Befund]:
    """Befunde aus dem Zustand des Betriebs (`app.betrieb.zustand.aktuell`), 0.76.

    Liest nur Dateien und das Dateisystem — passt damit zu dieser Prüfung. ``None`` heißt: Der
    Zustand ließ sich nicht ermitteln; das ist selbst ein Befund.
    """
    if zustand is None:
        return [Befund(WARNING, "Zustand der automatischen Läufe nicht ermittelbar (CRON_STATUS_DIR).")]
    befunde: list[Befund] = []
    s = zustand.speicher
    if s is not None and s.knapp:
        befunde.append(Befund(
            ERROR,
            f"Speicherplatz knapp: {s.frei / 10**9:.1f}".replace(".", ",") + f" GB von {s.gesamt / 10**9:.0f} GB frei "
            f"({s.frei_prozent:.0f} %) unter {s.pfad}. Läuft die Platte voll, startet die "
            "Datenbank nicht mehr. Alte Images entfernen: `docker image prune`.",
        ))
    g = getattr(zustand, "guardrail", None)
    if g is not None and g.zustand == "veraltet":
        befunde.append(Befund(WARNING, "Jugendschutz-Filter: Zustandsbericht veraltet — "
                                       f"{g.hinweis or 'prüft der KI-Proxy noch?'}"))
    elif g is not None and g.zustand == "gestoert":
        befunde.append(Befund(WARNING, "Jugendschutz-Filter gestört: "
                                       f"{g.failure_rate * 100:.1f} % der geprüften Antworten ohne Urteil."))
    elif g is not None and g.zustand == "kein_bericht":
        befunde.append(Befund(INFO, f"Jugendschutz-Filter: {g.hinweis}"))
    v = getattr(zustand, "buchungen", None)
    if v is not None and v.problem:
        befunde.append(Befund(
            WARNING,
            f"Systemkosten: {v.anzahl} Buchung(en) seit {v.erster.astimezone():%d.%m.%Y} verloren, zusammen "
            + f"{v.betrag_usd:.4f}".replace(".", ",") + " USD. Meist war die Datenbank überlastet "
            "(Log des Backends: „Systemkosten nicht verbucht“).",
        ))
    if zustand.verzeichnis_fehlt:
        befunde.append(Befund(
            INFO,
            "Noch keine Statusdateien der automatischen Läufe — vor dem ersten nächtlichen "
            "Lauf normal. Bleibt es so, ist ./data/cron_status nicht eingehängt.",
        ))
        return befunde
    for lauf in zustand.probleme:
        if lauf.zustand == "ueberfaellig":
            wann = f"zuletzt {lauf.beginn:%d.%m.%Y %H:%M} UTC" if lauf.beginn else "noch nie gelaufen"
            text = f"Lauf `{lauf.name}` ist überfällig ({wann})."
        else:
            letzte = f" Letzte Zeile: {lauf.ausgabe[-1]}" if lauf.ausgabe else ""
            text = f"Lauf `{lauf.name}` ist gescheitert (Exit-Code {lauf.exit_code}).{letzte}"
        befunde.append(Befund(WARNING, text + " Details unter Betrieb → System-Status."))
    return befunde


def _ist_loopback(eintrag: str) -> bool:
    try:
        return ipaddress.ip_network((eintrag or "").strip(), strict=False).is_loopback
    except ValueError:
        return False


def _pruefe_auth(auth_config: Any, ist_produktion: bool) -> list[Befund]:
    befunde: list[Befund] = []
    adapter = getattr(auth_config, "adapter", None)

    if ist_produktion and adapter == "yaml_test":
        befunde.append(Befund(
            ERROR,
            "Der Auth-Adapter ist `yaml_test` — Anmeldung mit Testkonten aus einer "
            "YAML-Datei, ohne SSO. In Produktion gehört dort `oauth` hin.",
        ))

    if adapter == "oauth" and not (auth_config.oauth or {}).get("jwks_url"):
        befunde.append(Befund(
            ERROR,
            "`oauth.jwks_url` fehlt in auth.yaml — ohne die Adresse kann die Signatur des "
            "ID-Tokens nicht geprüft werden (Audit #6).",
        ))

    rollen = set((getattr(auth_config, "group_role_map_dict", None) or {}).values())
    for rolle, satz in (
        ("admin", "Ohne Zuordnung kommt niemand in die Verwaltung."),
        ("review", "Ohne sie gibt es kein Krisenteam: Niemand sieht die Krisen-Meldungen "
                   "und niemand kann einen Fall öffnen (Audit #3)."),
    ):
        if rolle not in rollen:
            befunde.append(Befund(
                WARNING,
                f"Keine Gruppe in `group_role_map` bildet auf die Rolle `{rolle}` ab. {satz}",
            ))

    sso = getattr(auth_config, "sso", None)
    befunde += _pruefe_sso_schluessel(sso)

    # Widerspruch (0.72, Päckchen BP, F4): ein Hinweis, kein Fehler — leer heißt aus.
    if not (getattr(sso, "objection_groups", None) or []):
        befunde.append(Befund(
            INFO,
            "`sso.objection_groups` ist leer — ein Widerspruch nach Art. 21 DSGVO lässt sich "
            "nicht über das Schulkonto umsetzen (Gruppe anlegen und hier eintragen).",
        ))

    return befunde


def _unbekannt(modell: Any) -> list[str]:
    return sorted((getattr(modell, "model_extra", None) or {}).keys())


def _pruefe_sso_schluessel(sso: Any) -> list[Befund]:
    """Unbekannte Schlüssel unter `sso` und `sso.groups` (0.72).

    Die Konfiguration verwirft sie nicht mehr still, sondern hebt sie auf (`extra="allow"`).
    Ein unbekannter Schlüssel ist eine **Warnung**: Er wirkt nicht, schadet aber nicht.
    `objection_groups` unter `sso.groups` ist ein **Fehler**: Die Schule hält den Widerspruch
    für eingerichtet, und er greift nicht (so geschehen auf Dev am 29.11.2026, eine Ebene zu tief
    eingerückt).
    """
    if sso is None:
        return []
    befunde: list[Befund] = []
    gruppen = getattr(sso, "groups", None)
    for ort, modell in (("sso", sso), ("sso.groups", gruppen)):
        for schluessel in _unbekannt(modell):
            if ort == "sso.groups" and schluessel == "objection_groups":
                befunde.append(Befund(
                    ERROR,
                    "`objection_groups` steht in auth.yaml unter `sso.groups` und wirkt dort nicht "
                    "— der Widerspruch ist aus. Die Zeile gehört eine Ebene höher, direkt unter "
                    "`sso:` (zwei Leerzeichen Einrückung).",
                ))
            else:
                befunde.append(Befund(
                    WARNING,
                    f"Unbekannter Schlüssel `{ort}.{schluessel}` in auth.yaml — er wirkt nicht. "
                    "Tippfehler oder falsche Einrückung?",
                ))
    return befunde
