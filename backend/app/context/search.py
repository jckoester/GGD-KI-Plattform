"""Die Suchschicht des Kontextspeichers (ADR-017).

Eine Stelle für alle Aufrufer: Chat-Werkzeug, Suchknopf, ``@``-Shortcode, später
Suchseite und Anker-Assistenten. Bis 08/2026 lag die Suche in ``app/chat/router.py``
und ein zweiter, ungeprüfter Weg in ``app/context/retrieval.py``; jede Verbesserung war
damit doppelt anzubringen, und einer der beiden blieb regelmäßig zurück.

**Zwei Verfahren, zwei Abschnitte.** Eine Anfrage kann einen Baustein *benennen*
(„Operator nennen") oder ein *Thema* umreißen („Wie berechnet man den Flächeninhalt
eines Kreises?"). Beide Fragen brauchen verschiedene Verfahren, und bis 09/2026 mussten
sie sich eine einzige Trefferliste mit einem einzigen Limit teilen: Wer nach einem Namen
suchte, dessen Nachschlage-Treffer verdrängten die thematischen. Jetzt laufen beide
Verfahren immer, und jeder Abschnitt des Umschlags hat sein eigenes Budget. Die
Aufzählung („alle, die …") kommt als dritter Abschnitt hinzu (AP3).

**Vollständigkeit ist eine Angabe, keine Vermutung.** Die Identifikation weiß, wie viele
Namensträger es gibt, und sagt es auch, wenn sie nur einen Teil liefert. Die thematische
Auswahl weiß es prinzipiell nicht — sie ist deshalb **nie** vollständig und trägt keine
Gesamtzahl. Aussagen darüber, ob es etwas gibt, stützen sich nur auf die Identifikation
und die Aufzählung, nie auf thematische Nähe.

📖 **Feintuning:** Welche Zahlen sich verstellen lassen, was sie bewirken und wie man
misst, ob eine Änderung etwas verbessert hat, steht in ``docs/dev/kontextsuche.md``.
Jede Konstante hier ist gemessen; wer eine ändert, misst neu
(``python scripts/search_eval.py``).
"""

import asyncio
import logging
from dataclasses import dataclass, field, replace
from typing import Sequence
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.aliase import ALIAS_NORMALISIERT
from app.context.editions import aktive_bp_version
from app.context.embedding import generate_embedding
from app.context.filters import TITEL_NORMALISIERT as _TITEL_NORMALISIERT
from app.context.filters import Knotenfilter, wende_an
from app.context.lookup import nachschlage_begriff, normalisiere_titel
from app.context.nennung import genannt, namensindex
from app.context.schemas import anzeige_felder
from app.context.taxonomy import VORAB_TYPEN, rollen_typ_bonus
from app.context.visibility import read_scope_clause
from app.db.models import ContextEdge, ContextNode, NodeAlias, Subject

logger = logging.getLogger(__name__)


# ── Profil: wer sucht, mit welchem Budget ────────────────────────────────────


@dataclass(frozen=True)
class Suchprofil:
    """Was eine Oberfläche von der Suche braucht — statt eines eigenen Suchwegs.

    Die Budgets gelten **je Abschnitt**. Absichtlich getrennt: Ein gemeinsames Limit
    hieße, dass der eine Abschnitt den anderen verdrängt, und genau das war das Problem.
    Im ungünstigsten Fall liefert eine Anfrage also die Summe beider Budgets — bei einer
    Nachschlage-Anfrage mit vielen Gleichnamigen. Der Regelfall bleibt unverändert: Bei
    einer thematischen Anfrage ist die Identifikation leer.
    """

    pseudonym: str
    rollen: Sequence[str] = ()
    # Fach der Konversation, falls bekannt. Treffer daraus werden vorgezogen, nicht
    # gefiltert (siehe `_FACHBONUS`).
    subject_id: int | None = None
    identifikation: int = 8
    thematisch: int = 8
    # Die Aufzählung darf großzügiger sein: Sie beantwortet „alle, die …", und eine
    # Antwort mit acht von vierundzwanzig hilft dort niemandem. Die Zählung selbst ist
    # ohnehin vollständig, unabhängig davon, wie viele Treffer mitgeliefert werden.
    aufzaehlung: int = 50
    # Anker eines Assistenten (`retrieval_scope`). Sind sie gesetzt, sucht die
    # thematische Auswahl **nur** im Teilgraphen darunter — der frühere zweite Suchweg
    # ist damit eine Profilvariante und kein eigener Code mehr.
    anchor_ids: tuple[UUID, ...] = ()
    # Jahrgangsstufe der/des Fragenden, falls ableitbar. Entscheidet, welche
    # Bildungsplan-Fassung gilt, solange eine neue Edition nach oben wächst.
    grade: int | None = None
    # Rohe Metadaten an den Treffern (Breadcrumb, `afb`, `aliase`). Standardmäßig aus:
    # Sie kosten im Modellkontext Platz, den Import-Interna nicht wert sind.
    mit_metadaten: bool = False
    # Fächer, in denen die fragende Person Unterricht hat. Schwächerer Vorzug als
    # `subject_id` — er greift, wenn die Konversation **kein** Fach trägt (freier Chat).
    # „Energie" ist dann für eine Physikschülerin eher der Physikbegriff als der aus
    # Ethik, ohne dass Ethik verschwände.
    eigene_faecher: tuple[int, ...] = ()
    # Bezugsfächer des Fachs der Konversation (`subjects.bezugsfaecher`, gerichtet): NwT
    # liest Biologie, Chemie, Physik und Mathematik mit. Leer ohne `subject_id`. Noch ohne
    # Wirkung auf die Suche — die Begriffsnennung (0.16, Schritt 3) zählt sie wie das
    # eigene Fach.
    bezugsfaecher: tuple[int, ...] = ()
    # Begriffe, die die Unterrichtsgruppe der Konversation schon hatte (Kennungen als Text;
    # `planning.eingefuehrt`, 0.20). Nur die Vorab-Suche liest sie: Ein Treffer im Graubereich
    # wird für sie sicher (Päckchen AC, F2 a).
    eingefuehrt: frozenset[str] = frozenset()
    # Typen, die gar nicht erst gefunden werden (0.40): Die Suchseite der Bibliothek blendet die
    # Unterrichtsplanung aus. Wirkt in `_grundabfrage`, also in jedem Abschnitt und in der
    # Zählung der Aufzählung. Der Chat setzt es nie.
    ohne_typen: tuple[str, ...] = ()


# ── Ergebnisumschlag ─────────────────────────────────────────────────────────


@dataclass
class Gruppe:
    """„Mathematik: 3" — eine Zeile der Gruppierung einer Aufzählung.

    Gezählt wird über **alle** Treffer, nicht nur die mitgelieferten: Die Frage „in
    welchen Fächern gibt es das?" ist eine Frage nach dem Bestand, nicht nach dem
    Ausschnitt, der gerade ins Budget passte.
    """

    name: str
    anzahl: int


@dataclass
class Abschnitt:
    """Ein beschrifteter Teil des Ergebnisses samt Auskunft über seine Vollständigkeit.

    ``gesamt`` ist die Anzahl **aller** passenden Knoten, soweit bestimmbar — bei
    Identifikation und Aufzählung eine echte Zahl, bei der thematischen Auswahl
    ``None``: Dort gibt es keine Gesamtmenge, nur eine Rangfolge nach Ähnlichkeit.
    """

    treffer: list[dict] = field(default_factory=list)
    gesamt: int | None = None
    vollstaendig: bool = False
    gruppen: list[Gruppe] | None = None
    # Was dieser Abschnitt über sich selbst sagen muss — etwa dass die Zählung an eine
    # Obergrenze gestoßen ist. Nie stumm kürzen.
    hinweis: str | None = None

    @property
    def geliefert(self) -> int:
        return len(self.treffer)


@dataclass
class Suchergebnis:
    """Der Ergebnisumschlag: getrennte Abschnitte statt einer vermischten Liste."""

    identifikation: Abschnitt = field(default_factory=Abschnitt)
    thematisch: Abschnitt = field(default_factory=Abschnitt)
    # Erst mit AP3 belegt; ``None`` heißt „nicht als Filterabfrage aufgerufen".
    aufzaehlung: Abschnitt | None = None
    hinweise: list[str] = field(default_factory=list)


# ── Fachbonus ────────────────────────────────────────────────────────────────

# Wie viel Vorsprung ein Treffer aus dem Fach der Konversation bekommt — gerechnet in
# Kosinus-Distanz, also derselben Einheit wie die Ähnlichkeit selbst.
#
# **0,05 ist gemessen, nicht geschätzt** (Prüfsatz, 30.08.2026). Zur Einordnung: Innerhalb
# einer Zehnertrefferliste liegen zwischen Platz 1 und Platz 10 im Median 0,063. Der Bonus
# sortiert also innerhalb dessen, was ohnehin zur Auswahl stand — er holt nichts Fernes
# heran.
#
#   Bonus   richtiges Fach oben        fachfremder Treffer bleibt
#           (15 Fälle im Fach-Chat)    (3 Gegenfälle)
#   0,00              11/15                     3/3
#   0,03              13/15                     3/3
#   0,05              15/15                     3/3     ← gewählt
#   0,08              15/15                     2/3
#   0,15              15/15                     0/3
#
# Nach oben begrenzt ihn der Gegenfall: Wer im Physik-Chat nach dem Satz des Pythagoras
# fragt, soll die Mathematik-Kompetenz bekommen. Ab 0,08 verdrängt das Fach der
# Konversation genau solche Treffer — deshalb der Abstand zur Kippgrenze.
_FACHBONUS = 0.05


# ── Abgrenzungen zu einem Treffer ────────────────────────────────────────────

#: Wie viele Abgrenzungen je Treffer höchstens mitgehen.
#:
#: ⚠️ **Ein Deckel, kein Auswahlkriterium.** Die Abgrenzungen sind kurz, aber ein gut
#: vernetzter Begriff hat viele, und zwanzig Treffer mit je zehn Sätzen sind mehr
#: Kontext als die Knotentexte selbst. Fünf deckt den Bestand ab (Höchstwert im Pilot:
#: drei); wird der Deckel je erreicht, ist das ein Hinweis auf einen Knoten, der zu
#: viel abgrenzt — nicht auf einen zu kleinen Deckel.
ABGRENZUNGEN_JE_TREFFER = 5


async def abgrenzungen_zu(db: AsyncSession, node_ids) -> dict[str, list[dict]]:
    """„Wovon unterscheidet sich dieser Baustein, und wodurch?" — je Knoten.

    ⚠️ **Diese Sätze sind der Grund, warum es Abgrenzungen gibt** (Paket 9, N4): Sie
    stehen weder im Knotentext (`## Abgrenzung` bleibt bewusst aus `content` heraus,
    sonst zögen sie im Vektor die Fragen an, die sie abgrenzen sollen) noch im
    Embedding. Bis 09/2026 sah das Modell sie deshalb **gar nicht** — dabei sind es
    genau die Sätze, die Verwechslungen verhindern („eine Wasserstoffbrücke wirkt
    zwischen Molekülen, eine Elektronenpaarbindung innerhalb").

    **Eine Abfrage für alle Treffer**, nicht eine je Treffer: Bei zwanzig Treffern wären
    das zwanzig Rundreisen für ein paar Zeilen Text.

    Nur **aktive** Ziele und nur **Titel**, keine IDs: Ein archivierter Knoten ist für
    die fragende Person nicht erreichbar, und eine UUID im Modellkontext taucht früher
    oder später in einer Antwort auf.
    """
    ids = [i for i in (node_ids or []) if i]
    if not ids:
        return {}
    ziel = sa.orm.aliased(ContextNode)
    zeilen = (await db.execute(
        sa.select(
            ContextEdge.from_node_id,
            ziel.title,
            ContextEdge.metadata_["hinweis"].astext,
        )
        .join(ziel, ziel.id == ContextEdge.to_node_id)
        .where(
            ContextEdge.from_node_id.in_(ids),
            ContextEdge.relation == "related_to",
            ContextEdge.metadata_["art"].astext == "abgrenzung",
            ziel.status == "active",
        )
        .order_by(ContextEdge.from_node_id, ziel.title)
    )).all()

    nach_knoten: dict[str, list[dict]] = {}
    for von, titel, hinweis in zeilen:
        eintraege = nach_knoten.setdefault(str(von), [])
        if len(eintraege) >= ABGRENZUNGEN_JE_TREFFER:
            continue
        eintrag = {"zu": titel}
        if hinweis:
            eintrag["hinweis"] = hinweis
        eintraege.append(eintrag)
    return nach_knoten


# ── Trefferform ──────────────────────────────────────────────────────────────


def _treffer(row, *, mit_metadaten: bool = False) -> dict:
    """Eine Trefferzeile in die Form bringen, die Aufrufer und Modell erwarten.

    Gemeinsam für alle Verfahren — liefen sie auseinander, trüge dieselbe Trefferliste
    je nach Abschnitt unterschiedliche Felder.

    ``mit_metadaten`` hängt die rohe JSON-Spalte an. Standardmäßig bleibt sie **draußen**:
    Sie enthält Import-Interna, die im Modellkontext nur Platz kosten. Wer sie braucht
    (die Operatorenliste braucht ``afb`` und ``aliase``), fordert sie ausdrücklich an.
    """
    treffer = {
        "node_id": str(row["id"]),
        "title": row["title"],
        "category": row["category"],
        "content_type": row["content_type"],
        # Der Inhalt geht mit, damit das Modell die Knoten auch **lesen** kann.
        # `/context/search` streift ihn über sein response_model wieder ab — die
        # Vorschlagsliste im Chat zeigt nur Titel.
        "content": row["content"],
        # Der Fachname, nicht nur die interne `subject_id`: Auf die Frage „… in den
        # verschiedenen Fächern" konnte ein Modell mit `subject_id: 13` nichts anfangen
        # und meldete, es gebe keine Einträge je Fach.
        "fach": row["fach"],
        **anzeige_felder(row),
    }
    # Nur wenn vorhanden: Für die allermeisten Knoten wäre `"aliase": []` an jedem
    # Treffer Rauschen im Modellkontext, das nichts aussagt.
    if row["aliase"]:
        treffer["aliase"] = list(row["aliase"])
    if mit_metadaten:
        treffer["metadata"] = row["metadata"] or {}
    return treffer


# Die weiteren Namen eines Treffers, in Einfügereihenfolge (Migration 0057).
#
# Als korrelierte Unterabfrage statt als Join: Ein Join vervielfachte die Zeilen und
# machte `count() over()` — die Gesamtzahl, die die Existenzaussage trägt — falsch.
_ALIASE = (
    sa.select(
        sa.func.coalesce(
            sa.func.array_agg(aggregate_order_by(NodeAlias.alias, NodeAlias.id)),
            sa.text("'{}'::text[]"),
        )
    )
    .where(NodeAlias.node_id == ContextNode.id)
    .scalar_subquery()
    .label("aliase")
)


def _namens_bedingung(titel_bedingung, alias_ids: set[UUID]):
    """Titeltreffer — und, falls es welche gibt, die vorab gefundenen Aliastreffer.

    Ohne Aliastreffer bleibt die Bedingung **zeichengleich** zu der von vorher. Das ist
    kein Zufall, sondern die Bedingung dafür, dass der Planer weiter den Ausdrucksindex
    wählt: Ein leeres ``IN ()`` als zweiter OR-Zweig genügte ihm schon, um umzuschwenken.
    """
    if not alias_ids:
        return titel_bedingung
    return or_(titel_bedingung, ContextNode.id.in_(alias_ids))


async def knoten_mit_alias(db: AsyncSession, bedingung) -> set[UUID]:
    """Welche Knoten haben einen Alias, auf den ``bedingung`` passt?

    ⚠️ **Eine eigene Abfrage, absichtlich — kein ``EXISTS`` in der Hauptabfrage.** Der
    erste Entwurf hängte ein korreliertes ``EXISTS`` per ``OR`` an die Identifikation.
    Das ist richtig und war trotzdem falsch: Ein ``OR`` über zwei Tabellen macht aus dem
    Index-Scan auf dem Titelausdruck einen vollständigen Durchlauf. Der EXPLAIN-Test aus
    AP-Kontextsuche hat es gefangen — sonst wäre es die stille Verlangsamung **jeder**
    Suche geworden, vor der Migration 0053 ausdrücklich warnt.

    So bleibt die Hauptabfrage unverändert, solange kein Alias trifft (der Normalfall):
    Die zusätzliche Bedingung entfällt dann ganz. Die Vorabfrage selbst läuft über die
    Indizes aus 0057 und liefert eine kurze Liste.
    """
    treffer = await db.execute(
        sa.select(NodeAlias.node_id).where(bedingung).distinct()
    )
    return set(treffer.scalars().all())


def alias_aehnlichkeit(roh: str):
    """Die beste Trigramm-Ähnlichkeit unter den Aliasen — 0, wenn es keine gibt.

    Nötig für die Sortierung: Ein Knoten, der **nur** über einen Alias trifft, hat eine
    Titel-Ähnlichkeit nahe null und stünde sonst hinter jedem schwachen Titeltreffer.
    Ein Alias soll sich aber verhalten wie ein zweiter Titel.
    """
    return sa.func.coalesce(
        sa.select(sa.func.max(sa.func.similarity(sa.literal(roh), ALIAS_NORMALISIERT)))
        .select_from(NodeAlias)
        .where(NodeAlias.node_id == ContextNode.id)
        .scalar_subquery(),
        sa.cast(sa.literal(0.0), sa.Float),
    )


_SPALTEN = (
    ContextNode.id,
    ContextNode.category,
    ContextNode.content_type,
    ContextNode.title,
    ContextNode.content,
    ContextNode.subject_id,
    ContextNode.bp_version,
    ContextNode.metadata_.label("metadata"),
    Subject.name.label("fach"),
    _ALIASE,
)


def _grundabfrage(profil: Suchprofil):
    """Sichtbare, aktive Knoten mit Fachnamen — die gemeinsame Basis aller Verfahren.

    Sind Anker gesetzt, wird zusätzlich auf deren Teilgraphen eingeschränkt: Ein
    Assistent mit ``retrieval_scope`` soll nur finden, was zu seinem Gegenstand gehört.
    """
    stmt = (
        select(*_SPALTEN)
        .outerjoin(Subject, Subject.id == ContextNode.subject_id)
        .where(ContextNode.status == "active")
        .where(read_scope_clause(profil.pseudonym, profil.rollen))
    )
    if profil.anchor_ids:
        stmt = stmt.where(ContextNode.id.in_(teilgraph(profil.anchor_ids)))
    if profil.ohne_typen:
        stmt = stmt.where(ContextNode.content_type.notin_(profil.ohne_typen))
    rolle = _hilfe_nach_rolle(profil)
    if rolle is not None:
        stmt = stmt.where(rolle)
    return stmt


#: Hilfe als Kontext für den Chat (0.69, Päckchen BI): Abschnitte der Hilfeseiten.
HILFE_TYP = "hilfe_abschnitt"


def _hilfe_nach_rolle(profil: Suchprofil):
    """Keine Hilfe-Abschnitte für Lehrkräfte an Schüler:innen (BI, F5 a).

    Kein Lesebereich: Die Hilfe ist nicht geheim, die Seiten bleiben für alle erreichbar. Aber
    eine Schülerin, der der Chat das Anlegen eines Curriculums erklärt, sucht eine Funktion, die
    es für sie nicht gibt. Die Rolle steht in ``metadata.rolle`` (``alle`` | ``teacher``).
    Admins zählen als Lehrkräfte; in der Vorschau gilt die simulierte Rolle (``profil.rollen``).

    ⚠️ ``IS DISTINCT FROM`` statt ``!=``: ``content_type`` darf NULL sein, und ``NULL != x`` ist
    in SQL nicht wahr — so fielen alle Knoten ohne Typ still aus jeder Suche.
    """
    if {"teacher", "admin"} & set(profil.rollen or ()):
        return None
    return sa.or_(ContextNode.content_type.is_distinct_from(HILFE_TYP),
                  ContextNode.metadata_["rolle"].astext == "alle")


def _bonus(bedingung, wert: float):
    """Additiver Vorsprung in der Sortierung — ``CASE WHEN … THEN wert ELSE 0``."""
    return sa.case(
        (bedingung, sa.cast(sa.literal(wert), sa.Float)),
        else_=sa.cast(sa.literal(0.0), sa.Float),
    )


def _typ_bonus(profil: Suchprofil):
    """Rollenabhängiger Vorsprung je Knotenart — oder ``None``, wenn keiner gilt.

    Dieselbe Anfrage meint je nach Rolle etwas anderes: Wer als Schüler:in nach
    „Bruchrechnung" sucht, will lernen; wer als Lehrkraft danach sucht, will
    unterrichten oder prüfen. Beide finden dasselbe, nur in anderer Reihenfolge.

    Die Tabelle steht in :data:`app.context.taxonomy.ROLLEN_TYP_BONUS` — dort auch die
    Begründung je Typ und die Zusage, dass Bildungsplan-Typen bei 0 bleiben.
    """
    tabelle = rollen_typ_bonus(profil.rollen)
    if not tabelle:
        return None
    return sa.case(
        *[
            (ContextNode.content_type == typ, sa.cast(sa.literal(wert), sa.Float))
            for typ, wert in tabelle.items()
        ],
        else_=sa.cast(sa.literal(0.0), sa.Float),
    )


def _aus_dem_fach(profil: Suchprofil):
    """„Stammt dieser Knoten aus dem Fach der Konversation?" — oder ``None``.

    ⚠️ **Nicht durch ``ContextNode.subject_id == profil.subject_id`` ersetzen.** Ist kein
    Fach im Spiel, macht SQLAlchemy daraus ``subject_id IS NULL`` — und damit bekämen
    ausgerechnet die fachlosen Knoten (Leitperspektiven, prozessbezogene Gruppen,
    schulweite Dokumente) den Fachbonus. Im rohen SQL war das kein Thema:
    ``c.subject_id = NULL`` ist nie wahr, der Bonus fiel von selbst weg. Gemessen am
    Prüfsatz kostete der Fehler zwei Fälle, in denen ein fachloser Knoten den richtigen
    Fachtreffer von Platz 1 verdrängte.
    """
    if profil.subject_id is None:
        return None
    return ContextNode.subject_id == profil.subject_id


#: Vorsprung für die Fächer der eigenen Unterrichtsgruppen — schwächer als
#: `_FACHBONUS`. Beide zugleich kommen nicht vor: `eigene_faecher` wirkt nur im freien
#: Chat, und dort ist `subject_id` per Definition leer.
_GRUPPENFACH_BONUS = 0.02


def _aus_eigenem_fach(profil: Suchprofil):
    """„Stammt dieser Knoten aus einem Fach, das die Person hat?" — oder ``None``.

    Dieselbe Falle wie bei :func:`_aus_dem_fach`: Ohne Fächer darf hier **keine**
    Bedingung entstehen, sonst bekämen über ``subject_id IN ()`` … nichts, oder bei
    einem leeren ``IN`` je nach Dialekt alles den Bonus.
    """
    if not profil.eigene_faecher:
        return None
    return ContextNode.subject_id.in_(profil.eigene_faecher)


# ── Teilgraph unter Ankern (Profil `anchor_ids`) ─────────────────────────────

#: Knotenarten, die **über eine eingehende Kante** in den Teilgraphen eines Ankers
#: kommen. Bewusst kurz: Jede weitere Art holt alles herein, was auf dieselbe
#: Bildungsplan-Kompetenz zeigt — Arbeitsblätter, Klausuren, Stundenentwürfe.
BEGRIFFSTYPEN = ("begriff", "stoffsteckbrief")


def teilgraph(anchor_ids: Sequence[UUID]):
    """Die Knoten unter den Ankern eines Assistenten — als Unterabfrage.

    Drei Wege führen hinein, die ersten beiden aus ADR-013:

    * **Abstammung** — alles, was über ``part_of`` unter einem Anker hängt, rekursiv.
      Ein Curriculum-Anker erfasst so seine Kapitel und deren Lernsequenzen.
    * **Verweise** — was der Anker selbst über ``references`` oder ``develops``
      benennt. Eine Lernsequenz zieht damit die Kompetenzen herein, die sie entwickelt,
      ohne dass sie unter ihr hängen.
    * **Fachbegriffe, die auf den Teilgraphen zeigen** (Paket 9, N7 / E4 Variante A) —
      also **eingehende** ``references``, beschränkt auf ``begriff`` und
      ``stoffsteckbrief``.

    ⚠️ **Warum der dritte Weg nötig wurde, und warum er so eng ist.** Ein Fachbegriff
    verweist **auf** die Kompetenz, in der der Bildungsplan ihn verlangt — die Kante
    entsteht am Begriff, nicht an der Kompetenz (AP1: sonst trüge sie Tausende
    Rückverweise). Über die ersten beiden Wege ist er damit unerreichbar. Gemessen am
    26.09.2026: Der Teilgraph unter der Chemie-Leitidee
    „Bindungs- und Wechselwirkungsmodelle“ enthielt **13 Knoten — die Leitidee und
    ihre zwölf Kompetenzen**, keinen einzigen Begriff. Ein Anker-Assistent sah also nur
    Bildungsplan-Text und antwortete zum Rest aus dem Modellwissen.

    **Die Typbeschränkung ist die Leitplanke, nicht ein Detail.** Ohne sie holte die
    Umkehrung jedes Arbeitsblatt, jede Klausur und jeden Stundenentwurf herein, der auf
    dieselbe Kompetenz zeigt — genau die Kantendichte, vor der ADR-013 bei
    Bildungsplan-Knoten warnt. Wer die Menge erweitert, misst vorher.

    Bis 09/2026 stand diese Abfrage als roher SQL-Text in ``retrieval.py`` und war der
    einzige Ort mit einer zweiten Vektorsuche. Jetzt ist sie ein Vorfilter der Schicht:
    Anker-Assistenten erben damit Nachschlagen, Boni und Prüfsatz.
    """
    kanten = ContextEdge.__table__
    knoten = ContextNode.__table__
    ids = list(anchor_ids)

    abstammung = (
        sa.select(knoten.c.id)
        .where(knoten.c.id.in_(ids), knoten.c.status == "active")
        .cte("abstammung", recursive=True)
    )
    abstammung = abstammung.union_all(
        sa.select(kanten.c.from_node_id)
        .select_from(kanten.join(abstammung, kanten.c.to_node_id == abstammung.c.id))
        .where(kanten.c.relation == "part_of")
    )
    verwiesen = sa.select(kanten.c.to_node_id).where(
        kanten.c.from_node_id.in_(ids),
        kanten.c.relation.in_(["references", "develops"]),
    )
    # Eingehend, und nur von Fachbegriffen: Sie zeigen auf **alles**, was unter dem
    # Anker hängt — nicht nur auf den Anker selbst.
    begriffe = (
        sa.select(kanten.c.from_node_id)
        .select_from(kanten.join(knoten, knoten.c.id == kanten.c.from_node_id))
        .where(
            kanten.c.to_node_id.in_(sa.select(abstammung.c.id)),
            kanten.c.relation == "references",
            knoten.c.content_type.in_(BEGRIFFSTYPEN),
            knoten.c.status == "active",
        )
    )
    return sa.union(sa.select(abstammung.c.id), verwiesen, begriffe)


# ── Editionen: zwei gültige BP-Fassungen gleichzeitig ────────────────────────
#
# Solange eine neue Bildungsplan-Edition jahrgangsweise nach oben wächst, liegen dieselben
# Kompetenzen doppelt im Speicher — in der alten und der neuen Fassung, textlich oft nur
# in Nuancen verschieden. Ohne Gegenmaßnahme belegen beide je einen der Plätze und
# verdrängen anderes.
#
# Zwei Stufen, absichtlich in dieser Reihenfolge:
#   1. Filtern, wo ein Jahrgang bekannt ist — dann entscheidet der Fahrplan, welche
#      Fassung gilt (fachweise, inkl. Inhalts-Fallback).
#   2. Zusammenfassen, was danach noch doppelt ist — greift auch im freien Chat ohne
#      Gruppenbezug, wählt aber nur nach Ähnlichkeit.
#
# Seit 09/2026 gilt beides für **alle** Profile. Bis dahin lag es allein im Anker-Weg;
# der freie Chat bekam Fassungs-Dubletten ungefiltert.

# Überhang beim Holen: Filter und Zusammenfassung entfernen Treffer, deshalb wird ein
# Vielfaches des Budgets geladen und erst danach gekürzt.
_KANDIDATEN_FAKTOR = 3


async def _frontier_je_fach(
    db: AsyncSession, subject_ids: set[int], grade: int
) -> dict[tuple[int, str], str]:
    """{(subject_id, content_type): geltende bp_version} für diese Stufe im laufenden Schuljahr.

    Kombinationen ohne bestimmbare Fassung fehlen im Ergebnis — für sie wird nicht
    gefiltert. Der Editionsbestand kommt aus der DB, damit der Inhalts-Fallback greift (neue
    Edition laut Fahrplan in Kraft, aber noch nicht importiert → vorige Edition gilt weiter).

    ⚠️ **Je Fach *und Bausteinart*, nicht je Fach** (Päckchen AE, 27.10.2026). Eine Fassung
    kann eine Art ganz entbehren: Auf Dev hat Biologie V2 170 aktive Knoten, aber **keinen
    Operator** (die der Basisfassung sind archiviert, die von V3 gelten erst in Kl. 5–7). Je
    Fach gewählt galt für Kl. 9 V2 — und von den Operatoren blieb nichts übrig. Je Art gewählt
    gibt es für Operatoren in Kl. 9 keine geltende Fassung, also wird nicht gefiltert.
    """
    if not subject_ids:
        return {}

    zeilen = await db.execute(
        sa.select(ContextNode.subject_id, ContextNode.content_type, ContextNode.bp_version)
        .where(
            ContextNode.subject_id.in_(subject_ids),
            ContextNode.status == "active",
            ContextNode.bp_version != "",
        )
        .distinct()
    )
    bestand: dict[tuple[int, str], set[str]] = {}
    for subject_id, content_type, bp_version in zeilen.all():
        bestand.setdefault((subject_id, content_type), set()).add(bp_version)

    frontier: dict[tuple[int, str], str] = {}
    for schluessel, verfuegbar in bestand.items():
        gilt = aktive_bp_version(grade, verfuegbar)
        if gilt:
            frontier[schluessel] = gilt
    return frontier


def _filtere_auf_frontier(
    treffer: list[dict], frontier: dict[tuple[int, str], str]
) -> list[dict]:
    """Nur die geltende Fassung behalten — unversionierte Knoten bleiben immer.

    Kombinationen (Fach, Art) ohne Eintrag in ``frontier`` werden nicht gefiltert; sonst
    bliebe von einer Art, deren Fassung sich nicht bestimmen lässt, gar nichts übrig.
    """
    return [
        t
        for t in treffer
        if not t.get("bp_version")
        or frontier.get((t.get("subject_id"), t.get("content_type"))) in (None, t.get("bp_version"))
    ]


async def _auf_geltende_fassung(
    treffer: list[dict], profil: Suchprofil, db: AsyncSession
) -> list[dict]:
    """Beide Editionsstufen anwenden: erst filtern (wenn ein Jahrgang bekannt ist),
    dann zusammenfassen, was noch doppelt ist."""
    if profil.grade is not None:
        faecher = {
            t["subject_id"]
            for t in treffer
            if t.get("bp_version") and t.get("subject_id")
        }
        treffer = _filtere_auf_frontier(
            treffer, await _frontier_je_fach(db, faecher, profil.grade)
        )
    return fasse_fassungen_zusammen(treffer, _treffer_schluessel)


# ── Fassungen derselben Kompetenz ────────────────────────────────────────────
#
# Solange eine neue Bildungsplan-Edition jahrgangsweise nach oben wächst, liegen dieselben
# Kompetenzen doppelt im Speicher — in der alten und der neuen Fassung, textlich oft nur
# in Nuancen verschieden. Ohne Gegenmaßnahme belegen beide je einen Platz und verdrängen
# anderes; in einer Aufzählung verfälschen sie zusätzlich die Zählung.


def fassungs_schluessel(subject_id, content_type, nr) -> tuple | None:
    """Identität einer BP-Kompetenz **über Fassungen hinweg**: Fach, Typ, Nummer.

    ``None`` für alles ohne Nummer (Operatoren, Fachpläne, Nutzerknoten) — das wird nie
    zusammengefasst. Die Nummer genügt als Schlüssel: Sie ist je Fach und Knotentyp
    innerhalb einer Fassung eindeutig, das Stufenband steckt bereits in ihr.

    Eine Regel, zwei Aufrufer: die Aufzählung hier (auf Schicht-Treffern) und der
    Anker-Weg in :mod:`app.context.retrieval` (auf ORM-Objekten). AP5 führt beide
    zusammen; bis dahin teilen sie wenigstens die Entscheidung.
    """
    if subject_id is None or not nr:
        return None
    return (subject_id, content_type, nr)


def fasse_fassungen_zusammen(eintraege: list, schluessel) -> list:
    """Je Kompetenz nur den erstbesten Eintrag behalten (Reihenfolge bleibt).

    ``schluessel`` liefert je Eintrag den Fassungsschlüssel oder ``None``; Einträge ohne
    Schlüssel bleiben immer erhalten.
    """
    gesehen: set[tuple] = set()
    behalten: list = []
    for eintrag in eintraege:
        s = schluessel(eintrag)
        if s is None:
            behalten.append(eintrag)
            continue
        if s in gesehen:
            continue
        gesehen.add(s)
        behalten.append(eintrag)
    return behalten


def _treffer_schluessel(t: dict) -> tuple | None:
    """Der Fassungsschlüssel eines Schicht-Treffers.

    ``bp_version`` muss gesetzt sein: Unversionierte Knoten sind keine Fassungen
    voneinander, auch wenn sie zufällig dieselbe Nummer tragen.
    """
    if not t.get("bp_version"):
        return None
    return fassungs_schluessel(t.get("subject_id"), t.get("content_type"), t.get("nr"))


# ── Verfahren 3: Aufzählung ──────────────────────────────────────────────────

# Wie viele Zeilen die Aufzählung höchstens holt, um zu zählen und zu gruppieren. Die
# Zählung selbst ist unabhängig davon exakt (`COUNT(*) OVER ()`); die Obergrenze schützt
# nur davor, für eine allzu weite Bedingung den halben Wissensgraphen in den Speicher zu
# ziehen. Wird sie erreicht, sagt der Umschlag es.
_AUFZAEHLUNG_MAX = 500


async def aufzaehlung(
    filter_: Knotenfilter,
    profil: Suchprofil,
    db: AsyncSession,
    *,
    gruppierung: str | None = None,
    mit_metadaten: bool = False,
) -> Abschnitt:
    """„Alle Bausteine, die …" — deterministisch, gezählt, ohne Ähnlichkeitsmaß.

    Der Unterschied zur Identifikation ist der **Vollständigkeitsanspruch**, nicht das
    Matching: Beide können denselben Namen suchen (über dieselbe Normalisierung), aber
    die Identifikation liefert Anheft-Kandidaten im Budget der Oberfläche, die Aufzählung
    die gezählte Gesamtliste. Deshalb steht hier ``gesamt`` immer, auch wenn nur ein Teil
    mitgeliefert wird — „14 von 24" ist eine Antwort, 14 kommentarlos gelieferte Treffer
    sind eine Falle.

    ``gruppierung``: ``"fach"`` oder ``"typ"``; ohne Angabe wird nicht gruppiert.
    """
    stmt = (
        wende_an(_grundabfrage(profil), filter_)
        # ⚠️ Die Zählung **vor** dem Limit. Sie ist der Grund für dieses Verfahren.
        .add_columns(sa.func.count().over().label("gesamt"))
        .order_by(Subject.name.nulls_last(), ContextNode.title, ContextNode.id)
        .limit(_AUFZAEHLUNG_MAX)
    )
    zeilen = (await db.execute(stmt)).mappings().all()
    roh_gesamt = zeilen[0]["gesamt"] if zeilen else 0

    # Päckchen AE (0.22): Mit bekannter Stufe nur die Bildungsplan-Fassung, die für sie gilt
    # — wie in Suche und Vorab. Ohne Stufe nur zusammenfassen, wie bisher. Gezählt wird
    # danach: `gesamt` ist die Zahl der Bausteine, die für diese Person gelten. (Operatoren
    # tragen keine Kompetenznummer und fallen sonst nie zusammen — „erklären“ kam in jeder
    # Fassung jedes Fachs, bis zu 37-mal.)
    treffer = await _auf_geltende_fassung(
        [_treffer(z, mit_metadaten=mit_metadaten) for z in zeilen], profil, db
    )
    gruppen = _gruppiere(treffer, gruppierung) if gruppierung else None

    # ⚠️ Beim Deckel ist die Zählung **nicht** `len(treffer)`. Sonst meldete eine Suche
    # über alle Operatoren „500 von 500" — der Deckel als Gesamtzahl ausgegeben, was
    # vollständig aussieht und um mehr als das Doppelte danebenliegt (1 278 sind es).
    # Über dem Deckel gilt die rohe Zählung aus der Datenbank; sie ist exakt, nur eben
    # vor Fassungsfilter und -Zusammenfassung, die auf den geholten Zeilen arbeiten.
    gedeckelt = roh_gesamt > _AUFZAEHLUNG_MAX
    return Abschnitt(
        treffer=treffer[: profil.aufzaehlung],
        gesamt=roh_gesamt if gedeckelt else len(treffer),
        vollstaendig=not gedeckelt and len(treffer) <= profil.aufzaehlung,
        gruppen=gruppen,
        hinweis=(
            f"Mehr als {_AUFZAEHLUNG_MAX} Treffer: Gezählt ist der Bestand in allen "
            f"Fassungen; gruppiert, auf die geltende Fassung gefiltert und um "
            f"Fassungs-Dubletten bereinigt sind nur die ersten {_AUFZAEHLUNG_MAX}. "
            f"Grenze die Suche ein."
            if gedeckelt
            else None
        ),
    )


_GRUPPIERUNG_FELD = {"fach": "fach", "typ": "content_type"}


def _gruppiere(treffer: list[dict], nach: str) -> list[Gruppe]:
    """Nach Fach oder Typ zählen, absteigend nach Anzahl, dann alphabetisch."""
    feld = _GRUPPIERUNG_FELD.get(nach)
    if feld is None:
        return []
    zaehler: dict[str, int] = {}
    for t in treffer:
        name = t.get(feld) or "ohne Angabe"
        zaehler[name] = zaehler.get(name, 0) + 1
    return [
        Gruppe(name=name, anzahl=anzahl)
        for name, anzahl in sorted(zaehler.items(), key=lambda p: (-p[1], p[0]))
    ]


# ── Verfahren 1: Identifikation ──────────────────────────────────────────────

# Ab welcher Trigramm-Ähnlichkeit ein Titel als teilweise getroffen gilt.
#
# **0,50 ist gemessen** (01.09.2026, an den Testknoten aus
# `scripts/seed_search_eval_nodes.py` und den 21 thematischen Prüfsatzfällen):
#
#   Schwelle   S2-Fälle gefunden   thematische Fälle mit Namensträger-Block
#     0,30           4/4                        13 von 21
#     0,40           4/4                         6
#     0,45           4/4                         3
#     0,50           4/4                         0        ← gewählt
#     0,55           2/4                         0
#     0,60           2/4                         0
#
# Der Kipppunkt liegt genau dort: volle Trefferquote bei null Störung. Ab 0,55 fällt der
# Leitfall „Anleitung Operator nennen" durch — die Anfrage, um die es geht.
#
# Das ist **kein Gütesignal** im Sinne der verworfenen Ähnlichkeitsschwellen
# (Bestandsaufnahme): Es entscheidet nicht, ob ein Treffer gut ist, sondern ob zwei
# Zeichenketten einander ähnlich genug sind, um denselben Namen zu meinen.
_TEILTREFFER_SCHWELLE = 0.50

# Wie viel Vorsprung eigenes Material in der thematischen Auswahl bekommt — dieselbe
# Einheit und Größenordnung wie `_FACHBONUS`.
#
# ⚠️ **Heute nicht am Prüfsatz messbar, und das hat einen Grund.** Von 26 Knoten mit
# Eigentümer tragen 6 ein Embedding; keiner davon gehört dem Prüfsatz-Pseudonym. Wirksam
# wird der Bonus erst, wenn nutzererzeugte Typen eingebettet werden — dieselbe
# Vorbedingung, an der auch die rollenbasierte Typ-Gewichtung hängt (ADR-017-Nachtrag,
# AP6 Schritt 0). Bis dahin ist er nachweislich wirkungslos, nicht ungeprüft: Der
# Prüfsatz bleibt mit und ohne ihn unverändert.
_EIGENTUEMER_BONUS = 0.05


def _kandidaten(frage: str) -> list[str]:
    """Wonach die Identifikation sucht: reduzierter Begriff **und** Rohanfrage.

    Bis 09/2026 war die Wortlisten-Reduktion ein **Tor**: Sprach sie nicht an, fand die
    Identifikation gar nicht erst statt. Jetzt ist sie nur noch eine Kandidatenquelle,
    und eine verpasste Erkennung kostet Reihenfolge statt Treffer (ADR-017).

    Beide Formen sind nötig, und zwar für verschiedene Stufen: Der reduzierte Begriff
    isoliert den Namen aus der Frageform („Was bedeutet der Operator nennen?" →
    ``nennen``) und trägt damit den **exakten** Abgleich. Für die **Teilsuche** wäre er
    schädlich — sie vergleicht ganze Titel, und `reduziere()` wirft mit „Operator" genau
    das Wort weg, das „Anleitung zur Verwendung des Operators nennen" ausmacht. Gemessen:
    Mit dem reduzierten Begriff wird der Leitfall bei **keiner** Schwelle gefunden, mit
    der Rohanfrage bei jeder bis 0,50.
    """
    roh = normalisiere_titel(frage)
    begriff = nachschlage_begriff(frage)
    return [k for k in dict.fromkeys([begriff, roh]) if k]


def _eigen(profil: Suchprofil):
    """„Gehört der suchenden Person“ — in der Vorschau nie (0.29): Eine Schüler:in bekommt
    keinen Vorrang für die Bausteine ihrer Lehrkraft."""
    from app.auth.vorschau import eigenes_zaehlt

    if not eigenes_zaehlt(profil.pseudonym):
        return sa.false()
    return ContextNode.owner_pseudonym == profil.pseudonym


def _vorrang(profil: Suchprofil) -> list:
    """Eigenes zuerst, dann das Fach der Konversation.

    Der Eigentümer-Vorrang ist eine **Sortierstufe, kein Filter**: Fremde gleichnamige
    Bausteine verschwinden nicht, sie rücken nach. Wer nach „seinem" Merkblatt sucht,
    soll es oben finden, ohne dass die Handreichung der Fachschaft unauffindbar wird.
    """
    stufen = [sa.case((_eigen(profil), 0), else_=1)]
    aus_dem_fach = _aus_dem_fach(profil)
    if aus_dem_fach is not None:
        stufen.append(sa.case((aus_dem_fach, 0), else_=1))
    return stufen


def _sortierung(profil: Suchprofil) -> list:
    """Vorrangstufen, dann stabil nach Fach und ID — damit dieselbe Frage nicht bei
    jedem Aufruf anders sortiert erscheint."""
    return [*_vorrang(profil), Subject.name.nulls_last(), ContextNode.id]


def identifikations_abfrage(
    begriffe: list[str] | str, profil: Suchprofil, *, alias_ids: set[UUID] = frozenset()
):
    """Die Abfrage hinter dem **exakten** Namensabgleich — eigenständig, damit prüfbar.

    Der Integrationstest lässt sie von PostgreSQL erklären (``EXPLAIN``) und stellt so
    sicher, dass der Ausdrucksindex aus Migration 0053 tatsächlich greift. Sein Ausfall
    ist still: dasselbe Ergebnis, nur rund 70 statt 0,3 ms — bei **jeder** Suche.
    """
    if isinstance(begriffe, str):
        begriffe = [begriffe]
    return (
        _grundabfrage(profil)
        # Die Gesamtzahl **vor** dem Limit: Sonst wäre nicht zu sagen, ob die gelieferten
        # Namensträger alle sind. Genau diese Auskunft trägt die Existenzaussage.
        .add_columns(sa.func.count().over().label("gesamt"))
        .where(_namens_bedingung(_TITEL_NORMALISIERT.in_(begriffe), alias_ids))
        .order_by(*_sortierung(profil))
        .limit(profil.identifikation)
    )


def teiltreffer_abfrage(
    roh: str, profil: Suchprofil, *, ausschluss: set[str],
    alias_ids: set[UUID] = frozenset(),
):
    """Die zweite Stufe: Titel, die dem Gesuchten **ähneln**.

    Nutzt den GIN-Trigramm-Index aus Migration 0054 über den ``%``-Operator. Die Schwelle
    ist eine Sitzungseinstellung (siehe :func:`_setze_schwelle`) — deshalb steht sie hier
    nicht im SQL.
    """
    stmt = (
        _grundabfrage(profil)
        .where(_namens_bedingung(sa.literal(roh).op("%")(_TITEL_NORMALISIERT), alias_ids))
        .order_by(
            *_vorrang(profil),
            # Der bessere der beiden Namen entscheidet. Ohne das `greatest` stünde ein
            # reiner Aliastreffer hinter jedem schwachen Titeltreffer.
            sa.func.greatest(
                sa.func.similarity(sa.literal(roh), _TITEL_NORMALISIERT),
                alias_aehnlichkeit(roh),
            ).desc(),
            ContextNode.id,
        )
        .limit(profil.identifikation + len(ausschluss))
    )
    if ausschluss:
        stmt = stmt.where(ContextNode.id.notin_([UUID(i) for i in ausschluss]))
    return stmt


def praefix_abfrage(
    roh: str, profil: Suchprofil, *, ausschluss: set[str],
    alias_ids: set[UUID] = frozenset(),
):
    """Titel, die mit dem Getippten **anfangen** — für die Namensvervollständigung.

    ⚠️ **Warum die Trigramm-Stufe das nicht abdeckt.** Ihre Ähnlichkeit ist
    längennormiert: Ein kurzer Anfang gegen einen langen Titel fällt unter die Schwelle.
    Gemessen am 01.09.2026 liefert „Satz" gegen „Satz des Pythagoras" **keinen** Treffer
    (rund 0,25 gegen eine Schwelle von 0,50) — wer einen bekannten Titel von vorne
    tippt, sähe also bis zum letzten Wort nichts. Genau dieser Fall ist der Anlass des
    `@`-Shortcodes.

    Der GIN-Trigramm-Index aus Migration 0054 trägt auch das ``LIKE 'x%'``; eine eigene
    Migration braucht es nicht.

    Sortiert wird nach **Titellänge**: Bei „Satz" steht „Satz des Pythagoras" vor einem
    Kompetenztext, der genauso anfängt und drei Zeilen weitergeht. Für eine
    Vervollständigung ist der kürzeste passende Titel der wahrscheinlich gemeinte.
    """
    stmt = (
        _grundabfrage(profil)
        .where(_namens_bedingung(_TITEL_NORMALISIERT.like(sa.literal(roh + "%")), alias_ids))
        .order_by(
            *_vorrang(profil),
            # Bewusst weiter die **Titel**länge, auch bei einem Aliastreffer: Die
            # Vervollständigung zeigt den Titel, und danach soll sie sortieren.
            sa.func.length(_TITEL_NORMALISIERT),
            ContextNode.id,
        )
        .limit(profil.identifikation + len(ausschluss))
    )
    if ausschluss:
        stmt = stmt.where(ContextNode.id.notin_([UUID(i) for i in ausschluss]))
    return stmt


async def _setze_schwelle(db: AsyncSession) -> None:
    """Die Trigramm-Schwelle für **diese Transaktion** setzen.

    ⚠️ **Transaktionslokal**, nicht sitzungsweit. Die pg_trgm-Schwellen sind
    Sitzungseinstellungen; im gepoolten Async-Betrieb wanderte ein einfaches ``SET`` mit
    der Verbindung zum nächsten Request und veränderte dort eine Suche, die nie darum
    gebeten hat.

    ``set_config(…, true)`` statt ``SET LOCAL``, weil ``SET`` keine Parameter annimmt
    („syntax error at or near $1"). Die Alternative wäre, den Wert in die Anweisung zu
    schreiben — das geht hier nur um eine Modulkonstante, aber eine Abfrage ohne
    Parameterbindung ist eine Gewohnheit, die man sich nicht angewöhnt.
    """
    await db.execute(
        sa.select(
            sa.func.set_config(
                "pg_trgm.similarity_threshold", str(_TEILTREFFER_SCHWELLE), True
            )
        )
    )


async def identifikation(
    frage: str, profil: Suchprofil, db: AsyncSession, *, praefix: bool = False
) -> Abschnitt:
    """Knoten, deren Titel der gesuchte Name **ist** — oder ihm nahekommt.

    Zwei Stufen, und die Reihenfolge ist die Aussage: erst die exakten Namensträger,
    dahinter die ähnlich benannten. Nur die erste Stufe trägt die Zählung und damit die
    Existenzaussage; welcher Stufe ein Treffer entstammt, steht an ihm (``treffer_art``).

    ``praefix`` schiebt eine dritte Stufe dazwischen: Titel, die mit dem Getippten
    **anfangen**. Sie gilt nur für die Namensvervollständigung des `@`-Shortcodes —
    dort tippt man einen bekannten Titel von vorne, und ohne sie sähe man bis zum
    letzten Wort nichts (Begründung und Messung: :func:`praefix_abfrage`). Für alle
    anderen Aufrufer bleibt sie aus, damit der Prüfsatz vergleichbar bleibt.

    ⚠️ **Ohne Embedding-Filter, anders als die thematische Auswahl.** Ein Titel wird
    verglichen, nicht eingebettet — und 16 der 46 Knotentypen tragen laut
    ``taxonomy.yaml`` bewusst kein Embedding (Fachpläne, Curricula, Methoden,
    Leitperspektiven …). Bliebe der Filter hier stehen, wären diese Knoten unter ihrem
    eigenen Namen unauffindbar, während die Aufzählung sie zählt: zwei Grundmengen in
    einem Umschlag, und die Existenzaussage wäre gebrochen.
    """
    kandidaten = _kandidaten(frage)
    if not kandidaten:
        return Abschnitt(gesamt=0, vollstaendig=True)

    # ⚠️ **`mit_metadaten` galt hier bis 09/2026 nicht.** Das Feld stand im Profil, die
    # thematische Auswahl und die Aufzählung werteten es aus — die Identifikation nicht.
    # Wer nach einem Begriff bei seinem Namen fragt, landet aber genau hier, und ohne
    # Metadaten fehlte dem Modell ausgerechnet im Nachschlagefall, was der Knoten an
    # Fachlichem trägt (Paket 9, AP3).
    md = profil.mit_metadaten

    # Aliastreffer vorab auflösen — je Stufe eine kurze, indexgestützte Abfrage.
    # Warum nicht als EXISTS in der Hauptabfrage: siehe `knoten_mit_alias`.
    alias_exakt = await knoten_mit_alias(db, ALIAS_NORMALISIERT.in_(kandidaten))

    zeilen = (
        await db.execute(
            identifikations_abfrage(kandidaten, profil, alias_ids=alias_exakt)
        )
    ).mappings().all()
    gesamt = zeilen[0]["gesamt"] if zeilen else 0
    exakt = [_treffer(z, mit_metadaten=md) | {"treffer_art": "exakt"} for z in zeilen]

    # Die weiteren Stufen füllen nur auf, was die erste offen gelassen hat.
    rest = profil.identifikation - len(exakt)
    roh = normalisiere_titel(frage)
    gesehen = {t["node_id"] for t in exakt}
    weitere: list[dict] = []

    if praefix and rest > 0:
        alias_praefix = await knoten_mit_alias(
            db, ALIAS_NORMALISIERT.like(roh + "%")
        )
        zeilen_p = (await db.execute(
            praefix_abfrage(roh, profil, ausschluss=gesehen, alias_ids=alias_praefix)
        )).mappings().all()
        neu = [
            _treffer(z, mit_metadaten=md) | {"treffer_art": "praefix"}
            for z in zeilen_p[:rest]
        ]
        weitere += neu
        gesehen |= {t["node_id"] for t in neu}
        rest -= len(neu)

    if rest > 0:
        # Die Schwelle **vor** der Alias-Vorabfrage: Auch dort entscheidet `%` über die
        # Ähnlichkeit, und ohne gesetzte Schwelle gälte die Voreinstellung von 0,3.
        await _setze_schwelle(db)
        alias_teil = await knoten_mit_alias(
            db, sa.literal(roh).op("%")(ALIAS_NORMALISIERT)
        )
        zeilen_t = (await db.execute(
            teiltreffer_abfrage(
                roh, profil, ausschluss=gesehen, alias_ids=alias_teil
            )
        )).mappings().all()
        weitere += [
            _treffer(z, mit_metadaten=md) | {"treffer_art": "teilweise"}
            for z in zeilen_t[:rest]
        ]

    return Abschnitt(
        treffer=exakt + weitere,
        # `gesamt` zählt die **exakten** Namensträger. Für die Teiltreffer gibt es keine
        # verteidigbare Gesamtmenge — sie hängt an einer Schwelle, und eine Zahl daraus
        # zu machen hieße, die Schwelle als Wahrheit auszugeben.
        gesamt=gesamt,
        vollstaendig=len(exakt) >= gesamt,
    )


# ── Verfahren 2: Thematische Auswahl ─────────────────────────────────────────


# Sentinel: „hol den Vektor selbst" — zu unterscheiden von `None` (= es gibt keinen,
# also ILIKE-Rückfall). Ein blosses `None` als Vorgabe könnte beides bedeuten.
_SELBST_HOLEN = object()


async def vektor_oder_none(frage: str) -> list[float] | None:
    """Das Anfrage-Embedding — oder ``None``, wenn es nicht zu haben ist.

    Ausgelagert, damit Aufrufer den Netzaufruf **vorziehen** können: Er dauert rund
    370 ms und ist damit der weitaus teuerste Teil einer Suche (die Datenbank braucht
    zusammen rund 70 ms, gemessen 01.09.2026). Wer ihn als Task startet, kann in der
    Zwischenzeit die Identifikation über die Datenbank laufen lassen.

    ⚠️ Nebenläufig laufen darf nur der **Netzaufruf**, nie zwei Datenbankabfragen: Eine
    ``AsyncSession`` verträgt das nicht und wirft ``IllegalStateChangeError``.
    """
    try:
        return await generate_embedding(frage)
    except Exception:
        logger.warning("Embedding-Suche fehlgeschlagen, Fallback auf ILIKE")
        return None


async def thematisch(
    frage: str,
    profil: Suchprofil,
    db: AsyncSession,
    *,
    ausschluss: set[str] | None = None,
    vektor=_SELBST_HOLEN,
) -> Abschnitt:
    """Semantische Suche über alle sichtbaren Knoten mit Embedding.

    ``profil.subject_id`` = Fach der Konversation, falls bekannt. Treffer aus diesem Fach
    werden **vorgezogen, nicht gefiltert**: Fachfremdes bleibt in der Liste, denn eine
    Mathematik-Kompetenz kann im Physik-Chat genau das Gesuchte sein. Ein harter Filter
    schiede zusätzlich alle Knoten **ohne** Fach aus (Leitperspektiven, schulweite
    Dokumente); auch deshalb nur ein Bonus.

    ``ausschluss`` sind bereits in der Identifikation gelieferte Knoten — sie sollen
    nicht zweimal im selben Umschlag stehen.

    Sind ``profil.anchor_ids`` gesetzt, läuft dieselbe Suche im Teilgraphen unter den
    Ankern — das ist der frühere ``get_semantic_context``.

    Fällt auf ILIKE zurück, wenn kein Embedding erzeugt werden kann oder kein Knoten ein
    Embedding hat.
    """
    ausschluss = ausschluss or set()
    # Überhang holen: Der Ausschluss der Identifikations-Treffer und die
    # Editionsbereinigung entfernen Zeilen, und beides erst nach der Abfrage.
    hole = (profil.thematisch + len(ausschluss)) * _KANDIDATEN_FAKTOR

    async def fertig(zeilen) -> Abschnitt:
        treffer = [
            t
            for t in (_treffer(z, mit_metadaten=profil.mit_metadaten) for z in zeilen)
            if t["node_id"] not in ausschluss
        ]
        treffer = await _auf_geltende_fassung(treffer, profil, db)
        # Die thematische Auswahl ist **nie** vollständig: Zu „ähnlich genug" gibt es
        # keine Grenze, die sich verteidigen ließe (in der Bestandsaufnahme widerlegt).
        return Abschnitt(treffer=treffer[: profil.thematisch], gesamt=None, vollstaendig=False)

    aus_dem_fach = _aus_dem_fach(profil)
    if vektor is _SELBST_HOLEN:
        vektor = await vektor_oder_none(frage)

    if vektor is not None:
        naehe = ContextNode.embedding.cosine_distance(vektor)
        # ⚠️ Die Boni müssen als **Fließkommazahl** in die Abfrage. Werden sie als ganze
        # Zahl typisiert — was PostgreSQL aus dem anderen CASE-Zweig ableiten kann —,
        # runden sie auf 0 und die Sortierung bleibt unverändert. Ohne Fehlermeldung:
        # Die Abfrage läuft, sie tut nur nichts.
        if aus_dem_fach is not None:
            naehe = naehe - _bonus(aus_dem_fach, _FACHBONUS)
        aus_eigenem_fach = _aus_eigenem_fach(profil)
        if aus_eigenem_fach is not None:
            naehe = naehe - _bonus(aus_eigenem_fach, _GRUPPENFACH_BONUS)
        naehe = naehe - _bonus(_eigen(profil), _EIGENTUEMER_BONUS)
        typ_bonus = _typ_bonus(profil)
        if typ_bonus is not None:
            naehe = naehe - typ_bonus
        stmt = (
            _grundabfrage(profil)
            .where(ContextNode.embedding.is_not(None))
            .order_by(naehe)
            .limit(hole)
        )
        zeilen = (await db.execute(stmt)).mappings().all()
        if zeilen:
            return await fertig(zeilen)
        # Kein Knoten hat ein Embedding → Fallback

    # Fallback: ILIKE auf Titel und Inhalt — mit demselben Fachvorzug. Ohne ihn verhielte
    # sich die Rückfallebene anders als der Normalfall, und das fiele erst auf, wenn
    # ohnehin schon etwas klemmt.
    stmt = (
        _grundabfrage(profil)
        .where(
            or_(
                ContextNode.title.ilike(f"%{frage}%"),
                ContextNode.content.ilike(f"%{frage}%"),
            )
        )
        .limit(hole)
    )
    if aus_dem_fach is not None:
        stmt = stmt.order_by(sa.case((aus_dem_fach, 0), else_=1))
    return await fertig((await db.execute(stmt)).mappings().all())


# ── Einstiegspunkt ───────────────────────────────────────────────────────────

_HINWEIS_KEIN_NAME = (
    "Die Anfrage benennt keinen Baustein; der Abschnitt der exakten Namensträger bleibt "
    "deshalb leer. Das ist keine Aussage darüber, ob es solche Bausteine gibt."
)


def _hinweise(frage: str, ident: Abschnitt) -> list[str]:
    """Was der Umschlag über sich selbst sagen muss.

    Ein leerer Identifikationsabschnitt hat zwei sehr verschiedene Bedeutungen, und wer
    sie verwechselt, antwortet falsch: Entweder hat die Anfrage gar keinen Namen genannt
    (dann ist der leere Abschnitt bedeutungslos), oder sie hat einen genannt, den es
    nicht gibt (dann ist er eine belastbare Auskunft — aber nur über den **Namen**,
    nicht über das Thema).
    """
    if ident.gesamt:
        if ident.vollstaendig:
            return []
        exakt = sum(1 for t in ident.treffer if t.get("treffer_art") == "exakt")
        return [
            f"{ident.gesamt} Bausteine tragen diesen Namen, {exakt} davon stehen hier."
        ]

    # Keine exakten Namensträger. Ähnlich benannte gelten ausdrücklich **nicht** als
    # Beleg dafür, dass es den gesuchten Namen gibt — sonst führte die Teilsuche genau
    # die Verwechslung wieder ein, die der Umschlag auflösen soll.
    teilweise = sum(1 for t in ident.treffer if t.get("treffer_art") == "teilweise")
    begriff = nachschlage_begriff(frage)
    if not begriff:
        return [_HINWEIS_KEIN_NAME]
    kern = f"Kein Baustein heißt genau „{begriff}“."
    if teilweise:
        return [
            f"{kern} {teilweise} ähnlich benannte stehen hier — prüfe am Titel, ob "
            f"einer davon gemeint ist."
        ]
    return [
        f"{kern} Über Bausteine zu diesem Thema sagt das nichts — dafür stehen die "
        f"nächstliegenden Bausteine da."
    ]


async def suche(
    frage: str,
    profil: Suchprofil,
    db: AsyncSession,
    *,
    nur_identifikation: bool = False,
) -> Suchergebnis:
    """Beide Verfahren, ein Umschlag.

    Die Identifikation läuft zuerst: Ihre Treffer werden aus der thematischen Auswahl
    ausgeschlossen, damit kein Knoten zweimal im selben Umschlag steht.

    ``nur_identifikation`` lässt die thematische Auswahl aus. Das ist keine
    Sparmaßnahme am Rand: Sie kostet einen **Netzaufruf zum Embedding-Modell** (rund
    370 ms, gemessen 01.09.2026), und das `@`-Dropdown fragt bei jedem Tastendruck neu.
    Wer dort einen Titel nachschlägt, will Namensträger — thematische Nachbarn wären
    weder gezeigt noch gewollt, nur bezahlt (der Aufruf läuft über den Master-Key, also
    aufs Systembudget).
    """
    if nur_identifikation:
        # Mit Präfix-Stufe: Der einzige Aufrufer ist die Namensvervollständigung des
        # `@`-Shortcodes, und dort wird ein bekannter Titel von vorne getippt.
        ident = await identifikation(frage, profil, db, praefix=True)
        return Suchergebnis(identifikation=ident, hinweise=_hinweise(frage, ident))

    # Das Embedding zuerst **anstoßen**, aber noch nicht abwarten: Es dauert rund 370 ms
    # (Netzaufruf zum Modell), die Identifikation rund 70 ms (Datenbank). Nacheinander
    # sind das 440 ms, überlappt 370 — die Titelabfragen laufen, während der Vektor
    # unterwegs ist.
    #
    # ⚠️ Überlappt wird der **Netzaufruf**, nicht die Datenbankarbeit. Zwei Abfragen
    # gleichzeitig auf derselben `AsyncSession` enden in `IllegalStateChangeError`; die
    # Identifikation ist deshalb `await`, nicht Teil eines `gather`.
    vektor_task = asyncio.create_task(vektor_oder_none(frage))
    try:
        ident = await identifikation(frage, profil, db)
    except BaseException:
        vektor_task.cancel()
        raise

    thema = await thematisch(
        frage,
        profil,
        db,
        ausschluss={t["node_id"] for t in ident.treffer},
        vektor=await vektor_task,
    )
    return Suchergebnis(
        identifikation=ident, thematisch=thema, hinweise=_hinweise(frage, ident)
    )


# ── Verfahren 4: Vorab-Suche als Grundschicht (Paket 9, N11) ─────────────────

#: Wie nah ein Treffer sein muss, um **ungefragt** in den Prompt zu kommen —
#: Kosinus-Distanz, kleiner ist näher.
#:
#: **Gemessen am 26.09. und 06.10.2026** (bge-m3), je Nachricht die Distanz zum
#: nächsten Treffer. Am 26.09. der Pilotbestand Chemie (36 Begriffe) plus Methoden- und
#: Operatorenblätter; am 06.10. 107 Begriffe und 13 Stoffsteckbriefe, **alle mit Vektor**
#: (der erste Lauf des Tages fand 100 Begriffe ohne und zeigte eine scheinbar zerbrochene
#: Schwelle — seither prüft das Skript das vorab). Treffer nach dem Stand vom 06.10.:
#:
#: ===================================================== ======= =======
#: Nachricht                                             26.09.  06.10.
#: ===================================================== ======= =======
#: „Was ist eine Oxidation?" → Oxidation                   0,249   0,249
#: „Ist Salzsäure eine Säure?" → Salzsäure                 0,292   0,292
#: „Beim Sieden zerfällt Wasser …?" → Wasser                 —     0,344
#: „Wie heißt die Bindung im Wassermolekül?" → Wasser      0,357   0,353
#: „Wie viel Mol sind 18 g Wasser?" → Stoffmenge             —     0,362
#: „Zeichen mit der Flamme?" → Flamme (GHS02)              0,432   0,433
#: ----------------------------------------------------- ------- -------
#: „Hilf mir bei meiner Bewerbung" → Operatorenblatt       0,481   0,481
#: „Was heißt ‚to consider'?" → Expositions-Risiko-Bez.      —     0,577
#: „Kannst du mir einen Witz erzählen?" → GHS06              —     0,581
#: „Wie geht es dir?" → Gesundheitsgefahr (GHS08)          0,590   0,590
#: „Danke!" → Donator-Akzeptor-Prinzip                     0,609   0,608
#: „Wann sind die Sommerferien?" → Elektronegativität      0,688¹  0,644
#: ===================================================== ======= =======
#:
#: ¹ am 26.09. → Totenkopf (GHS06). **Die Lücke hält: 0,048**, obwohl sich der Bestand
#: verdreifacht hat. Näher gerückt ist ein unerwünschter Fall, der weit weg lag
#: (Sommerferien, 0,688 → 0,644), nicht der entscheidende (Bewerbung, 0,481).
#:
#: ⚠️ **Die Verteilungen überlappen, und zwar an einer lehrreichen Stelle.** Zwischen
#: dem letzten erwünschten (0,433) und dem ersten unerwünschten Treffer (0,481) liegen
#: 0,048 — und genau dazwischen fällt ein Fall, der **richtig** wäre: „Ich muss ein
#: Gedicht von Goethe interpretieren" findet das Merkblatt zur Gedichtanalyse bei 0,482.
#: Keine Schwelle trennt ihn vom Bewerbungsschreiben. Der Wert steht deshalb **unter**
#: beiden: Lieber kein Kontext als ein falscher — ein verfehlter Treffer kostet nur,
#: dass das Modell sein Werkzeug benutzen muss, ein falscher steht als Wissen der Schule
#: im Prompt und wird geglaubt.
#:
#: ⚠️ **Der Wert hängt am Bestand und ist nachzumessen, wenn er wächst** —
#: `backend/scripts/vorab_schwelle.py` fährt die Messung und sagt am Ende, ob der Wert
#: noch in der Lücke liegt (Exit-Code 1, wenn nicht). Der Abstand zum GHS02-Fall beträgt
#: nur 0,017. Nicht geändert in 0.14 (F5): Den Gedicht-Fall hereinzuholen verlangte eine
#: Regel (Fachbezug), und dafür ist ein einzelner Fall zu wenig.
VORAB_SCHWELLE = 0.45

#: Wie viele Treffer die Grundschicht höchstens beisteuert. Das Werkzeug darf mehr; hier
#: geht es um Platz im Prompt **jeder** Nachricht, nicht nur der nachgeschlagenen.
VORAB_MAX = 5

#: Das **Angebot** (0.16, Plan „Vorab-Suche-Begriffe" § 7): Bis zu dieser rohen Distanz steht
#: ein Knoten, der nicht als Inhalt vorliegt, als **Titel** im Systemtext — „gibt es dazu: …,
#: den Inhalt holst du mit dem Werkzeug". Ein Inhalt wird geglaubt, also muss er sicher sein
#: (:data:`VORAB_SCHWELLE`); ein Titel kostet nichts, also darf er breit sein.
#:
#: Gemessen am 14.10.2026 (Variante 4): Ohne Angebot sucht gpt-oss praktisch nie, mit Angebot
#: in rund 60 % der Fälle, und ein liegengelassener falscher Titel verbiegt die Antwort nicht.
#: Kein Tor trennt Alltagswörter („Stoff", „Probe") von gewollten Nennungen — beide liegen
#: zwischen 0,46 und 0,55; deshalb führt eine Nennung nur noch zum Angebot, nie zum Inhalt.
VORAB_ANGEBOT = 0.50

#: Wie viele Titel das Angebot höchstens nennt — Nennungen zuerst, dann Distanz.
VORAB_ANGEBOT_MAX = 5

#: Hilfe-Abschnitte in der Vorab-Suche (0.69, Päckchen BI, F6′ a). Ein eigener Zweig, nicht über
#: ``VORAB_TYPEN``: Die Hilfe verschöbe sonst die gemessenen Prompts. Sicher ist ein Abschnitt
#: nur, wenn er **nah** liegt (:data:`VORAB_HILFE_SCHWELLE`) und der nächste Fachbaustein
#: **deutlich weiter weg** (:data:`VORAB_HILFE_ABSTAND`). Kein Weg über Namen oder Aliase, kein
#: Angebot.
#:
#: Gemessen 28.11.2026 (``scripts/hilfe_abstaende.py``, Befund in
#: ``Plaene/Messungen-Hilfe/befund-lauf1.md``): 40 Plattformfragen, 1.244 andere Nachrichten
#: aus allen Szenarien. Die Abstände allein trennen schlecht (Plattformfragen 0,25–0,46,
#: Szenarien ab 0,29). Mit beiden Bedingungen: 19 von 40 Plattformfragen sicher, 2 Fehlalarme
#: (Entfall, Jahresplan — Lehrkräfte-Szenarien, die tatsächlich Bedienung berühren).
#: Die Regel „näher an der Hilfe als am Fach“ allein trennte gar nicht: Fast jede Nachricht
#: liegt näher an der Hilfe.
VORAB_HILFE_SCHWELLE = 0.36
VORAB_HILFE_ABSTAND = 0.18
VORAB_HILFE_MAX = 2

#: Sieht die Nachricht nach einer Bedienungsfrage aus? Dann bietet der Chat keinen Assistenten
#: an (0.69, Päckchen BI, F11). **Breiter** als die Regel für den Prompt: Ein Fehlgriff kostet
#: hier nur einen Vorschlagskasten, der ausbleibt, kein falsch geglaubter Abschnitt.
#:
#: Gerechnet 28.11.2026 aus ``Plaene/Messungen-Hilfe/lauf2.json``: 17 von 20 Bedienungsfragen
#: von Schüler:innen ohne Vorschlag; von den 364 Beispielnachrichten des Vorschlags
#: (``scripts/szenarien/assistent_vorschlag.yaml``) verliert genau eine ihn („Arduino-Ampel“).
#: Bei 0,45 / 0,10 wären es sieben gewesen. Gemessen gegen **alle** Abschnitte, wie die
#: Regel rechnet: Für die Frage, ob es um die Plattform geht, zählt die Rolle nicht.
HILFE_FRAGE_SCHWELLE = 0.42
HILFE_FRAGE_ABSTAND = 0.12

#: Metadatenfeld und Wert, mit denen eine Fachschaft einen Knoten aus dem Angebot **über die
#: Distanz** nimmt (0.16, Plan „Vorab-Suche-Begriffe" § 7.9). Für Einträge, deren Thema einem
#: Alltagsthema nahe liegt, die aber nur fachlich gemeint sind: „Umwelt (GHS09)" stand bei
#: „Ich will etwas für die Umwelt tun." im Angebot, und das Modell schlug es nach. Der Vektor
#: trennt beides nicht — das Thema ist ja verwandt.
#:
#: Gemessen 15.10.2026 an zwölf neuen Umwelt-Sätzen: Die Sperre nimmt alle Distanz-Angebote
#: und kostet keine echte GHS09-Frage. Sie gilt **nur** dem Angebot: In der sicheren Stufe
#: kostete dieselbe Sperre sechs von neun echten Fragen den Inhalt — „Piktogramm mit dem toten
#: Fisch" trifft GHS09 nur über die Distanz, die Nennung scheitert an der Beugung. Das Feld
#: steht in `taxonomy.yaml` an `begriff` und `stoffsteckbrief`.
NUR_WENN_GENANNT = ("angebot", "nur wenn genannt")


def _nur_wenn_genannt(zeile) -> bool:
    feld, wert = NUR_WENN_GENANNT
    return (zeile["metadata"] or {}).get(feld) == wert


@dataclass
class Vorabergebnis:
    """Was :func:`vorab` liefert: die sichere Stufe und das Angebot (0.16)."""

    #: Treffer, deren **Inhalt** in den Prompt geht — höchstens :data:`VORAB_MAX`.
    sicher: list[dict] = field(default_factory=list)
    #: Treffer, deren **Titel** angeboten wird — höchstens :data:`VORAB_ANGEBOT_MAX`. Jeder
    #: trägt ``quelle`` (``nennung`` oder ``distanz``) und ``distanz``; beides nur für
    #: Messung und Statistik, ins Modell gehen Titel und Fach.
    angebot: list[dict] = field(default_factory=list)
    #: Hilfe-Abschnitte mit Inhalt (0.69, BI) — höchstens :data:`VORAB_HILFE_MAX`. Jeder trägt
    #: ``pfad`` (``/help/…#…``), ``distanz`` und ``abstand_fach``.
    hilfe: list[dict] = field(default_factory=list)
    #: Rohe Distanz des nächsten Hilfe-Abschnitts **jeder Rolle** und sein Vorsprung vor dem
    #: nächsten Fachbaustein — auch, wenn er nicht sicher ist. Für :func:`sieht_nach_hilfe` (F11).
    hilfe_naechster: float | None = None
    hilfe_abstand_fach: float | None = None


def sieht_nach_hilfe(distanz: float | None, abstand_fach: float | None) -> bool:
    """Bedienungsfrage nach :data:`HILFE_FRAGE_SCHWELLE` und :data:`HILFE_FRAGE_ABSTAND`.

    Ohne Fachkandidaten zählt nur die Schwelle, wie in :func:`_hilfe_vorab`."""
    if distanz is None or distanz > HILFE_FRAGE_SCHWELLE:
        return False
    return abstand_fach is None or abstand_fach >= HILFE_FRAGE_ABSTAND


def _nennbar(profil: Suchprofil) -> set[int] | None:
    """Aus welchen Fächern eine Nennung — und ein Distanztreffer der sicheren Stufe (F8) —
    kommen darf: Fach der Konversation und seine Bezugsfächer; ``None`` im Chat ohne Fach
    (dann aus allen). Fachlose immer."""
    if profil.subject_id is None:
        return None
    return {profil.subject_id, *profil.bezugsfaecher}


async def vorab(
    frage: str, profil: Suchprofil, db: AsyncSession, *, vektor=_SELBST_HOLEN
) -> Vorabergebnis:
    """Was ohne Nachfrage in den Prompt darf — die Grundschicht jedes Chats (N11).

    **Zwei Stufen** (0.16), weil hier niemand um Kontext gebeten hat:

    *Sicher* — der Inhalt geht in den Prompt, bis :data:`VORAB_MAX`. Zwei Wege, beide
    **eng**:

    1. **Exakter Namens- oder Suchbegriff-Treffer.** Wer „Was ist ein Mol?" schreibt,
       nennt den Eintrag beim Namen — dafür braucht es keine Ähnlichkeitsschwelle.
    2. **Semantische Nähe unterhalb von** :data:`VORAB_SCHWELLE` — im Chat mit Fach nur aus
       diesem Fach, seinen Bezugsfächern und fachlos (0.16, F8). Ein näher liegender Knoten
       eines Fachs ohne Bezug wird **angeboten** statt eingefügt: „schriftliche Addition"
       im Mathe-Chat traf sonst die Addition der Chemie (0,392). Gemessen 15.10.2026: Die
       sieben Fehltreffer aus Fächern ohne Bezug fielen weg, kein erwarteter Knoten ging
       verloren. Namenstreffer filtert das nicht — wer den Namen nennt, meint den Eintrag.
       Im freien Chat gibt es kein Fach, also auch keinen Filter.

    *Sicher wegen der Gruppe* (0.20, Päckchen AC, F2 a) — ein Knoten, der sonst ins Angebot
    käme, aber in :attr:`Suchprofil.eingefuehrt` steht, geht mit Inhalt in den Prompt, solange
    unter :data:`VORAB_MAX` Platz ist (Kennzeichen ``grund = "gruppe"``). „Stoff" im Chat der
    Chemiegruppe, die den Stoffbegriff hatte, ist kein Alltagswort mehr; im Deutsch-Chat bleibt
    es Angebot. Gemessen 20.10.2026: „Gemisch" lag bei 0,465 und fehlte in drei von drei
    Antworten. Was die Fachschaft auf „nur wenn genannt" gestellt hat, bleibt dabei draußen.

    *Angebot* — nur der Titel, bis :data:`VORAB_ANGEBOT_MAX`. Was nicht sicher ist und
    roh höchstens :data:`VORAB_ANGEBOT` entfernt liegt, aus zwei Quellen:

    1. **Im Satz genannt** (:mod:`app.context.nennung`): Titel oder Alias steht als
       Wortfolge in der Nachricht, der Knoten stammt aus dem Fach der Konversation, einem
       Bezugsfach oder keinem. Zuerst, weil die Nennung sagt, dass er gemeint sein kann.
    2. **Distanz** — aus denselben Kandidaten wie Weg 2 der sicheren Stufe, ohne eigene
       Abfrage. So fällt auch ein Knoten unter der Schwelle, den der Deckel aus der
       sicheren Stufe gedrängt hat, nicht durch beide Stufen. Ausgenommen sind Knoten,
       die ihre Fachschaft auf „nur wenn genannt“ gestellt hat (:data:`NUR_WENN_GENANNT`).

    Beschränkt auf :data:`app.context.taxonomy.VORAB_TYPEN` — die Arten, die
    Schüler:innen im Unterricht in die Hand bekommen. Bildungsplan-Kompetenzen und
    Curricula bleiben dem Werkzeug vorbehalten; sie beantworten die Frage einer
    Lehrkraft und sind zahlreich genug, jeden Prompt zu füllen.

    ⚠️ **Die Schwellen gelten auf der rohen Distanz, nicht auf der sortierten.** Fach- und
    Eigentümerbonus verschieben die *Reihenfolge*; zöge man sie vor dem Vergleich ab,
    rutschte ein fachfremder Knoten allein deshalb unter die Schwelle, weil er aus dem
    richtigen Fach kommt. Die Gegenprobe dazu steht in den Tests.

    ⚠️ **Kein ILIKE-Rückfall.** Gibt es kein Embedding, bleibt es beim Namenstreffer —
    auch die Nennung steuert nichts bei, weil das Angebot eine Distanz braucht. Eine
    Teilstringsuche über *jede* Nachricht schriebe bei „Wie geht es dir?" alles in den
    Prompt, was irgendwo „wie" enthält — im Werkzeugweg ist der Rückfall richtig, weil
    dort jemand ausdrücklich gesucht hat.
    """
    aus_profil = replace(profil, identifikation=VORAB_MAX)
    sicher: list[dict] = []
    gesehen: set[str] = set()

    kandidaten = _kandidaten(frage)
    if kandidaten:
        alias_exakt = await knoten_mit_alias(db, ALIAS_NORMALISIERT.in_(kandidaten))
        zeilen = (await db.execute(
            identifikations_abfrage(kandidaten, aus_profil, alias_ids=alias_exakt)
            .where(ContextNode.content_type.in_(VORAB_TYPEN))
        )).mappings().all()
        for z in zeilen:
            t = _treffer(z, mit_metadaten=profil.mit_metadaten)
            sicher.append(t)
            gesehen.add(t["node_id"])

    if vektor is _SELBST_HOLEN:
        vektor = await vektor_oder_none(frage)
    if vektor is None:
        return Vorabergebnis(sicher=await _auf_geltende_fassung(sicher[:VORAB_MAX], profil, db))

    roh = ContextNode.embedding.cosine_distance(vektor)
    sortiert = roh
    aus_dem_fach = _aus_dem_fach(profil)
    if aus_dem_fach is not None:
        sortiert = sortiert - _bonus(aus_dem_fach, _FACHBONUS)
    aus_eigenem_fach = _aus_eigenem_fach(profil)
    if aus_eigenem_fach is not None:
        sortiert = sortiert - _bonus(aus_eigenem_fach, _GRUPPENFACH_BONUS)
    basis = (
        _grundabfrage(profil)
        .add_columns(roh.label("distanz"))
        .where(ContextNode.content_type.in_(VORAB_TYPEN))
        .where(ContextNode.embedding.is_not(None))
    )
    naechste = (await db.execute(
        basis.order_by(sortiert).limit(VORAB_MAX * _KANDIDATEN_FAKTOR)
    )).mappings().all()
    erlaubt = _nennbar(profil)
    for z in naechste:
        if len(sicher) >= VORAB_MAX:
            break
        if z["distanz"] > VORAB_SCHWELLE:
            continue
        # F8: Ein Fach ohne Bezug bleibt draußen — die Schleife des Angebots unten nimmt den
        # Knoten auf, weil er nicht in `gesehen` steht.
        if erlaubt is not None and z["subject_id"] is not None and z["subject_id"] not in erlaubt:
            continue
        t = _treffer(z, mit_metadaten=profil.mit_metadaten)
        if t["node_id"] in gesehen:
            continue
        # Für die Zeile „Kontext" unter der Antwort (0.14): wie nah der Treffer lag.
        # Ins Modell geht sie nicht — `fuer_modell` streift sie ab.
        t["distanz"] = float(z["distanz"])
        sicher.append(t)
        gesehen.add(t["node_id"])

    nennungen = [
        k for k in genannt(frage, await namensindex(db), _nennbar(profil)) if k not in gesehen
    ]
    # Genannte Knoten, die schon unter den Kandidaten stehen, kommen aus deren Zeilen; nur die
    # übrigen **eigens** über ihre Kennung. Alle immer eigens zu holen kostete mit Nennung
    # +9,7 % gegenüber 0.15, so +1,5 %; sie in die Distanzabfrage zu falten (Rang als Spalte)
    # kostete jede Nachricht 0,7 ms, auch ohne Nennung (A/B, 14.10.2026).
    schon_da = {str(z["id"]): z for z in naechste}
    genannte = [schon_da[k] for k in nennungen if k in schon_da]
    fehlen = [k for k in nennungen if k not in schon_da]
    if fehlen:
        genannte += (await db.execute(
            basis.where(ContextNode.id.in_([UUID(k) for k in fehlen]))
        )).mappings().all()
    genannte.sort(key=lambda z: z["distanz"])
    angebot: list[dict] = []
    for quelle, zeilen in (("nennung", genannte), ("distanz", naechste)):
        for z in zeilen:
            if z["distanz"] > VORAB_ANGEBOT or str(z["id"]) in gesehen:
                continue
            if quelle == "distanz" and _nur_wenn_genannt(z):
                continue
            t = _treffer(z, mit_metadaten=profil.mit_metadaten)
            t["distanz"] = float(z["distanz"])
            if t["node_id"] in profil.eingefuehrt and len(sicher) < VORAB_MAX:
                t["grund"] = "gruppe"
                sicher.append(t)
                gesehen.add(t["node_id"])
                continue
            if len(angebot) >= VORAB_ANGEBOT_MAX:
                continue
            t["quelle"] = quelle
            angebot.append(t)
            gesehen.add(t["node_id"])

    # Beide Stufen in **einem** Durchgang: Die sicheren stehen vorn, also bleiben sie, wie
    # sie allein blieben — und eine andere Fassung desselben Begriffs fällt aus dem Angebot.
    alle = await _auf_geltende_fassung([*sicher[:VORAB_MAX], *angebot], profil, db)
    fach_naechster = min((float(z["distanz"]) for z in naechste), default=None)
    hilfe, hilfe_naechster = await _hilfe_vorab(vektor, fach_naechster, profil, db)
    return Vorabergebnis(
        sicher=[t for t in alle if "quelle" not in t],
        angebot=[t for t in alle if "quelle" in t],
        hilfe=hilfe,
        hilfe_naechster=hilfe_naechster,
        hilfe_abstand_fach=(None if hilfe_naechster is None or fach_naechster is None
                            else fach_naechster - hilfe_naechster),
    )


async def _hilfe_vorab(vektor, fach_naechster: float | None, profil: Suchprofil,
                       db: AsyncSession) -> tuple[list[dict], float | None]:
    """Der Zweig der Hilfe (0.69, BI, F6′ a): nah an der Hilfe, weit weg vom Fach.

    ``fach_naechster`` ist die rohe Distanz des nächsten Kandidaten der Vorab-Typen, so wie
    :func:`vorab` sie ohnehin geholt hat — keine eigene Abfrage. Ohne Fachkandidaten (leerer
    Bestand) zählt nur die Schwelle. Die Rolle filtert :func:`_grundabfrage`.

    Liefert die sicheren Treffer und die Distanz des nächsten Abschnitts überhaupt, ohne
    Rollenfilter (F11).
    """
    roh = ContextNode.embedding.cosine_distance(vektor)
    zeilen = (await db.execute(
        _grundabfrage(profil)
        .add_columns(roh.label("distanz"))
        .where(ContextNode.content_type == HILFE_TYP)
        .where(ContextNode.embedding.is_not(None))
        .order_by(roh)
        .limit(VORAB_HILFE_MAX)
    )).mappings().all()
    treffer = []
    for z in zeilen:
        d = float(z["distanz"])
        abstand = None if fach_naechster is None else fach_naechster - d
        if d > VORAB_HILFE_SCHWELLE or (abstand is not None and abstand < VORAB_HILFE_ABSTAND):
            continue
        t = _treffer(z)
        t["pfad"] = (z["metadata"] or {}).get("pfad")
        t["distanz"] = d
        t["abstand_fach"] = abstand
        treffer.append(t)
    # F11: Für „ist das eine Bedienungsfrage?“ zählt jeder Abschnitt, auch einer für Lehrkräfte —
    # „Wie lege ich ein Curriculum an?“ fragt auch eine Schülerin nach der Plattform. In den
    # Prompt kommt davon nichts; die Zahl entscheidet nur über den Vorschlagskasten.
    naechster = (await db.execute(
        select(sa.func.min(roh))
        .where(ContextNode.content_type == HILFE_TYP, ContextNode.status == "active",
               ContextNode.embedding.is_not(None))
    )).scalar()
    return treffer, (None if naechster is None else float(naechster))


#: Hilfesuche nach Sinn (0.82, Päckchen BN, E6): so viele Treffer, höchstens so weit entfernt.
#: Großzügiger als der Vorab-Zweig (0,36) — hier hat jemand ausdrücklich gesucht, und die
#: Treffer stehen als „Passt vielleicht auch“ unter der Textsuche, nicht im Prompt.
HILFESUCHE_MAX = 5
HILFESUCHE_SCHWELLE = 0.55


async def hilfe_nach_sinn(vektor, profil: Suchprofil, db: AsyncSession) -> list[dict]:
    """Die nächsten Hilfe-Abschnitte zum Vektor einer Suchanfrage, gefiltert nach Rolle.

    Nur Vektor, keine Titelstufe: Genaue Wörter findet schon die Textsuche im Browser
    (`frontend/src/lib/hilfe_suche.js`). Liefert ``titel`` („Seite › Abschnitt“), ``pfad``
    (`/help/…#…`) und ``distanz``.
    """
    roh = ContextNode.embedding.cosine_distance(vektor)
    zeilen = (await db.execute(
        _grundabfrage(profil)
        .add_columns(roh.label("distanz"))
        .where(ContextNode.content_type == HILFE_TYP)
        .where(ContextNode.embedding.is_not(None))
        .order_by(roh)
        .limit(HILFESUCHE_MAX)
    )).mappings().all()
    treffer = []
    for z in zeilen:
        d = float(z["distanz"])
        pfad = (z["metadata"] or {}).get("pfad")
        if d > HILFESUCHE_SCHWELLE or not pfad:
            continue
        treffer.append({"titel": z["title"], "pfad": pfad, "distanz": round(d, 3)})
    return treffer
