import logging
import logging.config
from contextlib import asynccontextmanager

logging.config.dictConfig({
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {"format": "%(levelname)s:     %(name)s - %(message)s"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "default",
            "stream": "ext://sys.stderr",
        },
    },
    "root": {"level": "INFO", "handlers": ["console"]},
    "loggers": {"app": {"level": "DEBUG", "propagate": True}},
})

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import settings
from app.auth.router import router as auth_router
from app.db.session import AsyncSessionLocal
from app.db.models import ExchangeRate
from app.preferences.router import router as preferences_router
from app.budget.router import router as budget_router
from app.chat.router import router as chat_router
from app.api.admin.router import router as admin_router
from app.api.assistants import router as assistants_router
from app.api.archiv import router as archiv_router
from app.context.verlaufsplan_router import router as verlaufsplan_router
from app.context.vernetzung_router import router as vernetzung_router
from app.api.groups import router as groups_router
from app.api.subjects import router as subjects_router
from app.site_texts.router import router as site_texts_router
from app.einrichtung.router import router as einrichtung_router
from app.datenschutz.router import router as datenschutz_router
from app.upload.router import router as upload_router
from app.context.router import router as context_router
from app.planning.router import router as planning_router
from app.planning.verlaufsplan_gruppe_router import router as verlaufsplan_gruppe_router
from app.api.review import faelle_router as krisenfaelle_router
from app.api.review import router as review_router
from app.api.tokens import router as tokens_router
from app.api.oauth import router as oauth_router
from app.api.pedagogy import router as pedagogy_router
from app.api.image_kinds import router as image_kinds_router
from app.api.pii import router as pii_router
from app.render.router import router as render_router
from app.artifacts.router import router as artifacts_router
from app.calendar.router import router as calendar_router
from app.feedback.router import router as feedback_router
from app.feedback.bewertung import router as bewertung_router
from app.groups.router import router as group_join_router
from app.ui.router import router as ui_router
from app.neuigkeiten.router import router as neuigkeiten_router

logger = logging.getLogger(__name__)


async def check_embedding_dimension() -> bool:
    """Prüft, ob `EMBEDDING_DIMENSIONS` zur Spalte `context_nodes.embedding` passt.

    Ohne diesen Check bleibt eine Fehlkonfiguration (Modell gewechselt, Migration vergessen)
    lange unentdeckt: Die Embedding-Generierung ist bewusst kein kritischer Pfad, Fehler
    landen nur pro Knoten in `metadata.embedding_error`. Nach außen sieht es dann nur so aus,
    als fände die semantische Suche nichts.

    **Kein Hard-Fail.** Ein Detail des Kontextspeichers darf nicht die gesamte Plattform am
    Start hindern — Chat, Assistenten und Unterrichtsplanung funktionieren ohne Embeddings
    weiter. Auch ein nicht ermittelbarer Wert (frische DB vor `alembic upgrade`, Tabelle noch
    nicht da) ist kein Fehler, sondern wird nur vermerkt.

    Gibt True zurück, wenn Konfiguration und Spalte übereinstimmen.
    """
    from app.db.embedding_column import current_dimension_async

    expected = settings.embedding_dimensions
    try:
        async with AsyncSessionLocal() as db:
            actual = await current_dimension_async(db)
    except Exception:
        logger.warning(
            "Vektorbreite von context_nodes.embedding nicht prüfbar (Tabelle/DB noch nicht "
            "bereit?). EMBEDDING_DIMENSIONS=%d wird ungeprüft verwendet.", expected,
        )
        return False

    if actual is None:
        logger.warning(
            "Vektorbreite von context_nodes.embedding nicht ermittelbar — Migrationen "
            "eingespielt? (`alembic upgrade head`)"
        )
        return False
    if actual != expected:
        logger.error(
            "KONFIGURATIONSFEHLER: context_nodes.embedding ist vector(%d), "
            "EMBEDDING_DIMENSIONS=%d. Alle Embedding-Aufrufe werden fehlschlagen und die "
            "semantische Suche bleibt ohne Treffer. Entweder EMBEDDING_DIMENSIONS auf %d "
            "korrigieren, oder Schema und Vektoren angleichen: "
            "python scripts/resize_embedding_column.py && "
            "python scripts/embedding_backfill.py (siehe docs/runbooks/modellwechsel.md).",
            actual, expected, actual,
        )
        return False
    logger.info(
        "Embedding-Konfiguration konsistent: %s @ vector(%d)",
        settings.embedding_model, expected,
    )
    return True


def _pruefe_zeitzone() -> None:
    """Protokolliert, in welchem Kalender der Prozess rechnet.

    Das Container-Image läuft ohne `TZ` in **UTC**. Zwischen Mitternacht und 02:00 MESZ
    ist `date.today()` dann der Vortag — an zwei Dutzend Stellen im Anwendungscode. Beim
    Stundenplan wächst sich der eine Tag zu einer ganzen Woche aus: `_unterrichtswochen`
    nimmt den Montag der Bezugswoche, und mit dem Vortag ist das ab Montag früh die
    Vorwoche. Für 14-tägige Muster kippt damit die A-/B-Phase.

    Geprüft wird, was **tatsächlich** gilt, nicht was gesetzt wurde: Fehlt `tzdata` im
    Image, bleibt `TZ=Europe/Berlin` wirkungslos und der Prozess still bei UTC. Genau
    diese Kombination — gesetzt, aber unwirksam — wäre sonst von außen nicht zu erkennen.
    """
    import os
    from datetime import datetime

    # `jetzt.tzname()`, nicht `time.tzname[0]`: Letzteres nennt immer die Normalzeit und
    # meldete im Sommer „CET (+0200)" — Name und Versatz widersprächen einander.
    jetzt = datetime.now().astimezone()
    name = jetzt.tzname() or "?"
    gewuenscht = os.environ.get("TZ")
    ist_utc = jetzt.utcoffset().total_seconds() == 0 and name in ("UTC", "GMT")
    # Wer UTC ausdrücklich verlangt, bekommt UTC — und keine Fehlermeldung darüber.
    utc_gewollt = (gewuenscht or "").upper() in {
        "UTC", "GMT", "ETC/UTC", "ETC/GMT", "UNIVERSAL", "ZULU",
    }

    if gewuenscht and ist_utc and not utc_gewollt:
        logger.error(
            "KONFIGURATIONSFEHLER: TZ=%s ist gesetzt, der Prozess rechnet aber in UTC. "
            "Sehr wahrscheinlich fehlt `tzdata` im Image. Folge: `date.today()` liefert "
            "nachts den Vortag — beim Stundenplan-Abruf eine ganze Woche daneben. "
            "Abhilfe: `tzdata` in backend/Dockerfile ergänzen und Image neu bauen.",
            gewuenscht,
        )
    elif ist_utc and not utc_gewollt:
        logger.warning(
            "Keine Zeitzone gesetzt — der Prozess rechnet in UTC. Für Schulen außerhalb "
            "von UTC ist „heute“ damit zwischen Mitternacht und Ortszeit-Morgen der "
            "Vortag. Abhilfe: TZ in docker-compose.yml setzen (Vorgabe Europe/Berlin)."
        )
    else:
        logger.info("Zeitzone: %s (%s)", name, jetzt.strftime("%z"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Adapter vorab instanziieren — Konfigurationsfehler früh sichtbar
    from app.auth.dependencies import get_auth_adapter
    get_auth_adapter()

    _pruefe_zeitzone()

    # Startup-Check: Wechselkurs prüfen
    from sqlalchemy import select, func
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(func.count()).select_from(ExchangeRate))
        count = result.scalar()
        if not count:
            logger.warning(
                "Kein Wechselkurs in exchange_rates gefunden. "
                "Fallback %.2f wird verwendet. "
                "Initialkurs mit scripts/seed_exchange_rate.py eintragen.",
                settings.exchange_rate_fallback,
            )

    # Startup-Check: Migrationsstand. Zuerst, weil jede folgende Prüfung ein Schema
    # voraussetzt — und weil eine Datenbank hinter dem Code sich sonst erst beim
    # Anklicken zeigt, als fehlende *Tabelle* statt als fehlende *Migration*
    # (aufgetreten 09.09.2026 mit `node_aliases`).
    from app.db.schema_check import pruefe_beim_start as pruefe_migrationsstand
    await pruefe_migrationsstand(AsyncSessionLocal)

    # Startup-Check: Vektorbreite gegen EMBEDDING_DIMENSIONS
    await check_embedding_dimension()

    # Startup-Check: Knotentyp-Taxonomie. Bewusst **hart** — anders als die
    # Vektorbreite darüber. `taxonomy.yaml` ist Systemdatei (ADR-018): Passt sie nicht
    # zum Bestand, sind Knoten ohne Zuständigkeit in der Datenbank, und das äußert sich
    # nur in fehlenden Treffern und leeren Filtern. Ein Start mit dieser Abweichung
    # verbirgt sie; der Abbruch nennt sie beim Namen.
    from app.context.taxonomy_check import pruefe_beim_start
    await pruefe_beim_start(AsyncSessionLocal)

    # Betreiber-Konfiguration (BY, Stufe B): Dateien einmal übernehmen, Zeilen in den Prozess laden.
    from app.core.betreiber_konfiguration import beim_start as konfiguration_beim_start
    await konfiguration_beim_start(AsyncSessionLocal)
    from app.betrieb.konfiguration import altlasten_melden
    altlasten_melden()

    # Startup-Check: Bildarten. Bewusst früh und hart — eine fehlerhafte
    # image_models.yaml würde sonst erst beim ersten Bildwunsch auffallen, und ein still
    # falsch aufgelöstes Bildmodell kostet Geld und umgeht die Freigabematrix.
    # Fehlt die Datei ganz, ist das kein Fehler: Dann greift die Synthese aus den
    # abgelösten IMAGE_*-Variablen (Verhalten wie vor der Einführung).
    from app.chat.image_models import load_image_models
    load_image_models()

    # Startup-Check: Hinweise auf Neuerungen. Hart wie die Bildarten — die Datei kommt mit
    # dem Release, ein Fehler darin (doppelte id, unbekannte Rolle) gehört vor den Start,
    # nicht in die Startseite.
    from app.neuigkeiten.quelle import alle as neuigkeiten
    neuigkeiten()

    # Startup-Check: Mailversand. Bewusst **weich** — Mail ist nicht der Zweck dieser
    # Anwendung, und ein Tippfehler in der Absenderadresse soll den Chat nicht
    # abschalten. Eine halbe Konfiguration meldet sich trotzdem, statt erst bei der
    # ersten Krise aufzufallen.
    from app.mail import pruefe_beim_start as pruefe_mail
    pruefe_mail()

    # Startup-Check: eigener Schlüssel für Systemaufrufe? Weich — der Rückfall auf den
    # Master-Key funktioniert, er soll nur nicht unbemerkt bleiben.
    from app.litellm.systemkonto import pruefe_beim_start as pruefe_systemkonto
    pruefe_systemkonto()

    # Startup-Check: schreibbare Verzeichnisse (`config/`, Ablagen unter `data/`). Weich —
    # ein schreibgeschütztes `config/` ist zulässig; die betroffenen Seiten sagen es selbst.
    from app.core.schreibbar import pruefe_beim_start as pruefe_schreibbar
    pruefe_schreibbar()

    # Startup-Check: Standard-Chatmodell gesetzt?
    if not settings.chat_default_model:
        logger.error(
            "CHAT_DEFAULT_MODEL ist nicht gesetzt. Chats ohne ausdrückliche Modellwahl "
            "(und Assistenten ohne eigenes Modell) schlagen fehl, weil ein leerer "
            "Modellname an LiteLLM geht. Den `model_name` aus der LiteLLM-Config eintragen "
            "(z. B. CHAT_DEFAULT_MODEL=chat-standard)."
        )

    # Hilfe als Kontext für den Chat (0.69, BI): Abschnitte aus `docs/user` übernehmen. Im
    # Hintergrund — der erste Lauf bettet rund 230 Abschnitte ein, das soll den Start nicht
    # aufhalten. Schlägt er fehl, kennt der Chat den vorigen Stand; der Start geht weiter.
    from app.context.hilfe_abgleich import beim_start as hilfe_abgleich
    from app.core.hintergrund import im_hintergrund
    im_hintergrund(hilfe_abgleich, was="Hilfe-Abgleich")

    # Schnittstelle für KI-Abos (0.54): Der Session-Manager des MCP-SDK läuft mit der App.
    from app.mcp.server import lebenszyklus

    async with lebenszyklus(getattr(app.state, "mcp_server", None)):
        yield

    # ── Herunterfahren ────────────────────────────────────────────────────────
    # Laufende Hintergrundaufgaben zu Ende bringen lassen: Kosten-Nachträge und
    # Krisen-Benachrichtigungen. Ohne das verlöre jeder Neustart die Beträge der
    # gerade laufenden Züge — still — und eine Benachrichtigung ginge nie raus.
    from app.core.hintergrund import warte_auf_abschluss
    await warte_auf_abschluss()


def configure_host_guard(app: FastAPI) -> bool:
    """Host-Header-Schutz als Defense-in-Depth (Audit #18).

    Standard `["*"]` (deaktiviert, wie zuvor); in Produktion `ALLOWED_HOSTS` in .env auf die
    echten Hostnamen setzen. Der Reverse-Proxy bleibt die primäre Absicherung; diese Middleware
    fängt Fehlkonfigurationen/Direkt-Exposition ab. Gibt True zurück, wenn die Middleware greift.
    """
    if settings.allowed_hosts and settings.allowed_hosts != ["*"]:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
        return True
    if settings.environment != "development":
        logger.warning(
            "ALLOWED_HOSTS ist nicht gesetzt (Default '*') — Host-Header-Schutz inaktiv (Audit #18). "
            "In Produktion die echten Hostnamen setzen."
        )
    return False


app = FastAPI(title="GGD-KI-Plattform", lifespan=lifespan)

configure_host_guard(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Conversation-Id"],
)

@app.get("/health", tags=["meta"])
async def health():
    # Seit 0.13 mit Version (`app/version.py`): Clients wie das Obsidian-Plugin prüfen
    # daran, ob die Plattform eine Fähigkeit schon hat. Ohne Anmeldung erreichbar.
    from app.version import plattformversion

    return {"status": "ok", "version": plattformversion()}


app.include_router(auth_router, prefix="/auth", tags=["auth"])
app.include_router(admin_router)
app.include_router(assistants_router)
app.include_router(budget_router)
app.include_router(preferences_router)
app.include_router(chat_router)
app.include_router(site_texts_router)
app.include_router(upload_router)
app.include_router(subjects_router)
app.include_router(groups_router)
app.include_router(archiv_router)
# Vor dem allgemeinen Kontext-Router: eigener Präfix /context/verlaufsplaene (BD)
app.include_router(verlaufsplan_router)
# Vernetzung der Fächer (BE): eigener Präfix /context/vernetzung
app.include_router(vernetzung_router)
app.include_router(context_router)
app.include_router(planning_router)
app.include_router(verlaufsplan_gruppe_router)
app.include_router(review_router)
app.include_router(krisenfaelle_router)
app.include_router(tokens_router)
app.include_router(oauth_router)
app.include_router(pedagogy_router)
app.include_router(image_kinds_router)
app.include_router(pii_router)
app.include_router(render_router)
app.include_router(artifacts_router)
app.include_router(calendar_router)
app.include_router(ui_router)
app.include_router(neuigkeiten_router)
app.include_router(feedback_router)
app.include_router(bewertung_router)
app.include_router(group_join_router)
app.include_router(einrichtung_router)
app.include_router(datenschutz_router)

# Schnittstelle für KI-Abos (MCP, 0.54, Päckchen AW): nur mit MCP_AKTIV (F4), dann unter /mcp.
from app.mcp.server import einhaengen as _mcp_einhaengen  # noqa: E402

app.state.mcp_server = _mcp_einhaengen(
    app, aktiv=settings.mcp_aktiv, oeffentliche_url=settings.mcp_oeffentliche_url)
