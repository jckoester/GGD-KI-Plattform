"""Pydantic-Schemas für die Context-Nodes-API."""

from datetime import date, datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator


class ContextNodeCreate(BaseModel):
    category: str
    content_type: str | None = None
    title: str
    content: str | None = None
    metadata_: dict[str, Any] = Field(default_factory=dict, alias="metadata")
    owner_pseudonym: str | None = None
    read_scope: str = "school"
    write_scope: str = "private"
    read_scope_group_id: int | None = None
    write_scope_group_id: int | None = None
    assistant_id: int | None = None
    subject_id: int | None = None
    min_grade: int | None = None
    max_grade: int | None = None
    valid_until: date | None = None
    schuljahr: str | None = None
    # Weitere Namen (Migration 0057). Eigene Tabelle, deshalb kein Metadatenfeld.
    aliase: list[str] = Field(default_factory=list)
    #: Gleichnamige Fachbegriffe anderer Fächer, von denen sich dieser abgrenzt (0.16, F7).
    #: Ohne sie lehnt das Anlegen eines Begriffs ab, den ein anderes Fach schon führt; mit
    #: ihnen entsteht je Ziel eine Abgrenzungskante.
    abgrenzung_zu: list[UUID] = Field(default_factory=list)
    #: `draft` nur für Kapitel und Lernsequenzen eines Entwurfs (0.45) — der Editor legt sie
    #: gleich so an, damit ein abgebrochenes Speichern kein sichtbares Kapitel hinterlässt.
    status: Literal["active", "draft"] = "active"

    model_config = ConfigDict(populate_by_name=True)


class ContextNodeUpdate(BaseModel):
    title: str | None = None
    content: str | None = None
    metadata_: dict[str, Any] | None = Field(default=None, alias="metadata")
    read_scope: str | None = None
    write_scope: str | None = None
    read_scope_group_id: int | None = None
    write_scope_group_id: int | None = None
    subject_id: int | None = None
    min_grade: int | None = None
    max_grade: int | None = None
    valid_until: date | None = None
    schuljahr: str | None = None
    status: str | None = None
    # `None` heißt „nicht angefasst", `[]` heißt „alle entfernen" — der Unterschied
    # entscheidet, ob ein Formular ohne Aliasfeld die vorhandenen löscht.
    aliase: list[str] | None = None
    #: Wie beim Anlegen (0.16, F7) — gebraucht, wenn ein neuer Titel oder Suchbegriff erst
    #: eine Kollision mit einem anderen Fach schafft.
    abgrenzung_zu: list[UUID] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


class ContextNodeTitleUpdate(BaseModel):
    """Nur-Titel-Korrektur importierter BP-Knoten (C1, admin-only)."""
    title: str = Field(min_length=1, max_length=500)


class ContextNodeRead(BaseModel):
    id: UUID
    category: str
    content_type: str | None
    title: str
    title_locked: bool = False  # manueller Titel gegen BP-Re-Import gesperrt (C1)
    content: str | None
    metadata_: dict[str, Any] = Field(
        validation_alias=AliasChoices("metadata_", "metadata"),
        serialization_alias="metadata",
    )
    owner_pseudonym: str | None
    read_scope: str
    write_scope: str
    read_scope_group_id: int | None
    write_scope_group_id: int | None
    assistant_id: int | None
    subject_id: int | None
    min_grade: int | None
    max_grade: int | None
    status: str
    valid_until: date | None
    archived_at: datetime | None
    schuljahr: str | None
    created_at: datetime
    updated_at: datetime
    # Weitere Namen des Knotens. Leer, wo der Endpunkt sie nicht nachlädt — sie stehen
    # in einer eigenen Tabelle und werden nur dort geholt, wo die Oberfläche sie zeigt.
    aliase: list[str] = Field(default_factory=list)

    # Darf die anfragende Person diesen Knoten ändern, archivieren, löschen?
    #
    # `None` heißt **nicht geprüft**, nicht „nein": Gesetzt wird das Feld nur dort, wo die
    # Oberfläche Aktionen anbietet (Liste und Einzelabruf). Wo es fehlt, zeigt die UI die
    # Aktion und meldet einen abgelehnten Versuch — das ist der ehrlichere Zustand als
    # eine Rechteauskunft, die niemand berechnet hat.
    darf_schreiben: bool | None = None
    #: Nur in der Curricula-Liste, nur bei Entwürfen (0.45, E12): jüngste Änderung im Baum.
    zuletzt_geaendert: datetime | None = None
    #: Nur an Knoten einer kommenden Bildungsplan-Fassung (`upcoming`, 0.46): Startjahr des
    #: Schuljahrs, ab dem sie für die Stufen des Knotens gilt.
    gilt_ab: int | None = None

    @field_validator("title_locked", mode="before")
    @classmethod
    def _title_locked_default(cls, v):
        # Frisch erzeugte Knoten haben den Server-Default (false) vor dem DB-Roundtrip
        # noch nicht gesetzt → None. Als False behandeln.
        return False if v is None else v

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# ── Context Anchor Schemas ──────────────────────────────────────────────────

from typing import Literal


class ContextAnchorCreate(BaseModel):
    node_id: UUID
    role: Literal["always_include", "retrieval_scope"]


class ContextAnchorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    assistant_id: int
    node_id: UUID
    role: str
    node_title: str
    node_content_type: str | None = None


# ── KS-Phase-4 Schemas ────────────────────────────────────────────────────


class ContextEdgeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    from_node_id: UUID
    to_node_id: UUID
    relation: str
    metadata_: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("metadata_", "metadata"),
        serialization_alias="metadata",
    )
    created_at: datetime


class NeighborhoodResponse(BaseModel):
    nodes: list[ContextNodeRead]
    edges: list[ContextEdgeRead]


class NodeReferenzRead(BaseModel):
    """Ein Knoten, der auf den zu löschenden zeigt — Begründung einer 409-Antwort."""
    id: UUID
    title: str
    content_type: str | None
    relation: str
    fremd: bool   # gehört jemand anderem — nur solche Referenzen blockieren


class ArchivedReferenceRead(BaseModel):
    id: UUID
    title: str
    category: str
    content_type: str | None
    archived_at: datetime
    relation: str
    suggested_successor_id: UUID | None
    #: Schuljahr, ab dem die Bildungsplan-Edition dieses Knotens für sein Fach gilt —
    #: oder ``None``. Nur der Fall „gilt noch nicht“ lässt sich aus dem Fahrplan
    #: erklären; alle anderen Archivierungsgründe bleiben unbenannt, statt geraten zu
    #: werden (siehe `editions.gilt_ab_schuljahr`).
    gilt_ab: int | None = None


class ContextNodeCopyRequest(BaseModel):
    schuljahr: str | None = None
    valid_until: date | None = None
    read_scope_group_id: int | None = None
    write_scope_group_id: int | None = None


# ── KS-Phase-5 Chat Context Nodes ────────────────────────────────────────


class ChatContextNodeAdd(BaseModel):
    node_id: UUID


# ── Einordnende Felder für Auswahl- und Kontextlisten ────────────────────
#
# Ein Knotentitel allein trägt in einer Liste nicht: Der Knotentyp steht bei
# Bildungsplan-Kompetenzen ohnehin in der Nummer, das **Fach** dagegen nirgends —
# `2.1.1` gibt es in 24 Fächern. Und solange zwei Editionen aktiv sind, stehen
# gleiche Nummern mit verschiedenem Text nebeneinander. Beides muss mitreisen,
# damit die Oberfläche einordnen kann, statt nur `ik_kompetenz` zu zeigen.


class KontextKnotenAnzeige(BaseModel):
    """Fach, Fassung und Nummer eines Knotens — die einordnenden Felder."""

    subject_id: int | None = None
    bp_version: str | None = None
    nr: str | None = None


def anzeige_felder(node) -> dict:
    """Liest die einordnenden Felder aus einem ``ContextNode``.

    Nimmt ORM-Objekte **und** ``RowMapping``s aus rohem SQL — beide Formen kommen
    im Suchpfad vor, und beide erlauben Attributzugriff.

    Die Nummer steht je nach Knotentyp unter verschiedenen Metadatenschlüsseln:
    IK/PK führen ``kompetenz_nr``, Leitidee und PK-Gruppe ``nr``, PKs zusätzlich
    ``pk_id``. Knoten ohne Nummer (Dokumente, Nutzerwissen) liefern ``None``.
    """
    def feld(name):
        return getattr(node, name, None)

    # Reihenfolge zwingend: Am ORM-Objekt ist `metadata` die SQLAlchemy-MetaData,
    # nicht die JSON-Spalte — die heißt dort `metadata_`. Am RowMapping ist es
    # umgekehrt: dort heißt die Spalte schlicht `metadata`.
    md = feld("metadata_")
    if md is None:
        md = feld("metadata")
    if not isinstance(md, dict):
        md = {}

    return {
        "subject_id": feld("subject_id"),
        "bp_version": feld("bp_version") or None,
        "nr": md.get("kompetenz_nr") or md.get("nr") or md.get("pk_id"),
    }


class ChatContextNodeRead(KontextKnotenAnzeige):
    model_config = ConfigDict(from_attributes=True)

    node_id: UUID
    category: str
    title: str
    content_type: str | None
    added_at: datetime


# ── KS-Phase-5 Semantic Search ──────────────────────────────────────────


class ContextSearchRequest(BaseModel):
    query: str
    # Optional. Ist sie gesetzt und hat die Konversation ein Fach, werden Treffer aus
    # diesem Fach vorgezogen (nicht gefiltert). Ohne Angabe entscheidet allein die
    # Ähnlichkeit.
    conversation_id: UUID | None = None

    # Das Fach eines Chats, den es als Konversation **noch nicht gibt**: Wer einen neuen
    # Chat per `#` einem Fach zuordnet und sofort sucht, hat noch keine
    # `conversation_id` — die entsteht erst beim ersten Senden. Ohne dieses Feld wäre die
    # Zuordnung für die Suche unsichtbar, und „nennen" lieferte Operatoren quer durch
    # alle Fächer statt das eigene zuerst.
    #
    # ⚠️ **Nicht durch `subject_id` ersetzen.** Das ist die Facette: Sie *filtert* und
    # schaltet zusätzlich die Aufzählung ein. Das Fach der Konversation ist ein
    # **Vorzug** — es sortiert, blendet aber nichts aus (ADR-017; wer im Physik-Chat nach
    # Pythagoras fragt, soll die Mathematik-Kompetenz weiter bekommen).
    conversation_subject_id: int | None = None

    # ── Facetten der Suchseite ────────────────────────────────────────────────
    #
    # Sie **verfeinern das Ergebnis**, sie sind keine Vorbedingung: Ohne Facette liefert
    # die Suche dasselbe wie der Suchknopf im Chat. Ist mindestens eine gesetzt, kommt
    # der Aufzählungs-Abschnitt hinzu — dann ist die Frage „alle, die …", und darauf
    # gehört eine Zahl.
    content_type: list[str] | None = None
    subject_id: int | None = None
    grade: int | None = Field(default=None, ge=1, le=13)
    # Suchseite der Bibliothek (0.40): Unterrichtsplanung nicht finden. Der Chat schickt es
    # nicht — `@`-Suche und Suchknopf finden Stunden weiter.
    exclude_planning: bool = False

    # Nur die Namensträger, ohne thematische Auswahl. Für das `@`-Dropdown: Dort wird ein
    # **bekannter Titel** nachgeschlagen, und die thematische Auswahl kostete bei jedem
    # Tastendruck einen Embedding-Netzaufruf (rund 370 ms, aufs Systembudget) für
    # Treffer, die das Dropdown gar nicht zeigt.
    identification_only: bool = False
    # Wie viele Treffer je Abschnitt. Die Suchseite darf großzügiger sein als das
    # Vorschlagsfenster im Chat — dort ist die Trefferzahl eine Platzfrage, hier nicht.
    limit: int | None = Field(default=None, ge=1, le=200)


class ContextSearchResult(KontextKnotenAnzeige):
    node_id: UUID
    title: str
    category: str
    content_type: str | None
    # Nur in der Identifikation gesetzt: `exakt` heißt „trägt genau diesen Namen",
    # `teilweise` heißt „hat einen ähnlichen Titel". Der Unterschied entscheidet, ob
    # ein Treffer eine Existenzaussage stützt — er darf in der Oberfläche nicht
    # verlorengehen.
    treffer_art: str | None = None


class SucheGruppe(BaseModel):
    """„Mathematik: 3" — eine Zeile der Gruppierung einer Aufzählung."""

    name: str
    anzahl: int


class SucheAbschnitt(BaseModel):
    """Ein beschrifteter Teil des Suchergebnisses samt Vollständigkeitsauskunft.

    ``gesamt`` ist die Zahl aller passenden Bausteine, soweit bestimmbar — bei den
    Namensträgern die Zahl der Gleichnamigen, bei den nächstliegenden Bausteinen
    ``None``: Dort gibt es keine Gesamtmenge, nur eine Rangfolge nach Ähnlichkeit.
    """

    treffer: list[ContextSearchResult] = Field(default_factory=list)
    gesamt: int | None = None
    vollstaendig: bool = False
    # Zählung je Fach bzw. Bausteinart — nur bei der Aufzählung belegt. Gezählt wird über
    # **alle** Treffer, nicht nur die mitgelieferten.
    gruppen: list[SucheGruppe] | None = None
    hinweis: str | None = None


class SearchEnvelope(BaseModel):
    """Antwort der Suchschicht (ADR-017): getrennte Abschnitte statt einer Liste.

    Warum nicht eine Liste: Sie kann nicht sagen, ob ein Treffer der gesuchte Baustein
    **ist** oder ihm nur ähnelt — und ob etwas fehlt. Beides braucht man, um „gibt es
    das?" zu beantworten, und beides ging in der gemeinsamen Liste verloren.
    """

    identifikation: SucheAbschnitt = Field(default_factory=SucheAbschnitt)
    thematisch: SucheAbschnitt = Field(default_factory=SucheAbschnitt)
    # Erst mit AP3 belegt (Filterabfrage „alle, die …").
    aufzaehlung: SucheAbschnitt | None = None
    hinweise: list[str] = Field(default_factory=list)


# ── KS-Phase-6 Edge Schemas ─────────────────────────────────────────────


class ContextEdgeCreate(BaseModel):
    from_node_id: UUID
    to_node_id: UUID
    relation: str
    metadata_: dict[str, Any] = Field(default_factory=dict, alias="metadata")
    model_config = ConfigDict(populate_by_name=True)


class ContextEdgeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    from_node_id: UUID
    to_node_id: UUID
    relation: str
    metadata_: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("metadata_", "metadata"),
        serialization_alias="metadata",
    )
    created_at: datetime


# ── KS-Phase-6 Curriculum Create ─────────────────────────────────────────


class CurriculumCreate(BaseModel):
    """Schema für das Anlegen eines neuen Curriculum-Knotens über die UI.

    fachplan_node_id ist die ContextNode-UUID des fachplan-Knotens (Primärschlüssel) —
    nicht zu verwechseln mit dem Geschäftsschlüssel metadata.fachplan_id der
    Bildungsplan-Importe.
    """
    fach_code: str
    schulart: str
    jahrgangsstufe: str
    bp_version: str
    schule: str
    fachplan_node_id: str
    model_config = ConfigDict(populate_by_name=True)


# ── KS-Phase-6 Curriculum ───────────────────────────────────────────────


class CurriculumDraftEntry(BaseModel):
    """Ein einzelner Eintrag in einer Lernsequenz-Tabelle."""
    # ik akzeptiert: str (Legacy), list[str] (Legacy-Multi), list[dict({nr, partiell})] (neu)
    ik: str | list | None = None
    ik_partiell: bool = False
    pk: list[str | dict] = Field(default_factory=list)
    #: Ganze Kompetenzbereiche (0.74, BR): `{nr, art}` mit `art` "ik" (BP-Kapitel, `leitidee`)
    #: oder "pk" (`pk_gruppe`); ohne `art` wird beides versucht.
    bereiche: list[dict] = Field(default_factory=list)
    konkretisierung: str | None = None
    hinweise: str | None = None
    lp: list[str] = Field(default_factory=list)
    material: str | None = None
    # 0.44 (AQ): Namen, kein Verweis — Text oder {name, fassung}; `curriculum_begriffe`.
    begriffe: list[str | dict] = Field(default_factory=list)
    fachmethoden: list[str | dict] = Field(default_factory=list)
    confidence: float = Field(default=1.0, description="Konfidenz der Extraktion (0.0-1.0)")
    warnings: list[str] = Field(default_factory=list, description="Warnungen für diesen Eintrag")


class CurriculumDraftLernsequenz(BaseModel):
    """Eine Lernsequenz im Zwischenformat."""
    bp_titel: str | None = None
    bp_leitidee: str | None = None
    reihenfolge: int | None = None
    # ⚠️ **Zahl oder Text — das Zwischenformat nimmt beides.** Es kommt aus
    # LLM-Extraktion, YAML und dem eigenen Export; ein strenger Typ hier würde
    # Importe abweisen, deren Angabe „12“ oder „12-14“ lautet. Zur **Zahl** wird der
    # Wert erst beim Schreiben des Knotens (`als_stundenzahl`, `context/service.py`);
    # so steht in der Datenbank ein Typ und an der Grenze steht Nachsicht.
    std: int | str | None = None
    eintraege: list[CurriculumDraftEntry] = Field(default_factory=list)
    confidence: float = Field(default=1.0, description="Konfidenz der Extraktion")
    warnings: list[str] = Field(default_factory=list)


class CurriculumDraftKapitel(BaseModel):
    """Ein Kapitel im Zwischenformat."""
    titel: str
    reihenfolge: int
    # Siehe `CurriculumDraftLernsequenz.std`: nachsichtig an der Grenze,
    # normalisiert beim Schreiben.
    std: int | str | None = None
    hinweis: str | None = None
    konkretisierung: list[str] = Field(default_factory=list)
    lernsequenzen: list[CurriculumDraftLernsequenz] = Field(default_factory=list)
    #: Absprachen mit anderen Fächern (0.63, AY Teil 2), Ziel über Fach und Kapiteltitel —
    #: `absprachen.aus_yaml`, aufgelöst beim Import.
    absprachen: list[dict] = Field(default_factory=list)
    confidence: float = Field(default=1.0)
    warnings: list[str] = Field(default_factory=list)


class CurriculumDraftConfirmed(BaseModel):
    """Bestätigtes Zwischenformat für die Speicherung (Stufe 2)."""
    schule: str
    fach_code: str
    fach: str | None = None
    schulart: str
    jahrgangsstufe: str
    # Geschäftsschlüssel des Fachplans. In der Praxis **leer**: Vom Scraper importierte
    # Fachplan-Knoten tragen `bp_id`, nicht `fachplan_id` (geprüft: alle 28 Knoten der
    # Dev-Instanz). Deshalb optional — die Auflösung greift auf `bp_id` bzw. auf
    # Fach + Edition zurück, siehe `resolve_fachplan`.
    fachplan_id: str | None = None
    # `bp_id` des Fachplans (z. B. `BP2016BW_ALLG_GYM_CH.V2`) — der belastbare
    # Bezeichner beim Übertragen zwischen Instanzen.
    bp_id: str | None = None
    bp_version: str
    vorwort: str | None = None
    #: Woraus der Entwurf entstand (0.62, BH), etwa ein Beispielcurriculum — `metadata.quelle`.
    quelle: str | None = None
    #: Rahmenangaben (0.46, E20): Wochenstunden je Stufe, Lehrwerk, Beschlüsse, Schwerpunkte,
    #: Absprachen — siehe `app/context/curriculum_rahmen.py`.
    rahmen: dict | None = None
    kapitel: list[CurriculumDraftKapitel]

    @field_validator("rahmen")
    @classmethod
    def _rahmen(cls, v):
        from app.context.curriculum_rahmen import rahmen_normalisieren

        return rahmen_normalisieren(v) if v is not None else None


# -- KS-Phase-6 Curriculum Read Models -----------------------------------------


class LernsequenzRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    metadata_: dict = Field(
        validation_alias="metadata",
        serialization_alias="metadata",
    )
    ik_refs: list[dict]  # [{node_id, title, partiell}, ...]
    pk_refs: list[dict]  # [{node_id, title}, ...]
    bereich_refs: list[dict] = Field(default_factory=list)  # 0.74 (BR): [{node_id, title, nr, art}, ...]
    leitperspektive_refs: list[dict]  # [{node_id, title, lp_code}, ...]


class KapitelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    metadata_: dict = Field(
        validation_alias="metadata",
        serialization_alias="metadata",
    )
    lernsequenzen: list[LernsequenzRead]


class CurriculumMetaUpdate(BaseModel):
    """Die **einzigen** Angaben eines Curriculums, die frei änderbar sind (seit 5.4 auch die Quelle).

    Bewusst ein eigenes, enges Schema statt `ContextNodeUpdate`: Dort ließe sich
    `metadata_` als Ganzes überschreiben — und damit `bp_version`, die bestimmt, gegen
    welche Bildungsplan-Edition die Kompetenzverweise aufgelöst wurden. Sie zu ändern
    hieße, die Verweise stillschweigend auf eine andere Edition zeigen zu lassen; dafür
    gibt es den geprüften Weg über `POST /curricula/{id}/relink`.

    Nicht gesetzte Felder bleiben unberührt (`exclude_unset`).
    """

    title: str | None = Field(default=None, min_length=1, max_length=300)
    jahrgangsstufe: str | None = Field(default=None, min_length=1, max_length=50)
    #: Woraus das Curriculum entstand (Hilfe-Durchsicht D, Schritt 5.4) — `metadata.quelle`.
    #: Leer entfernt die Angabe.
    quelle: str | None = Field(default=None, max_length=500)


class BegriffName(BaseModel):
    name: str = Field(max_length=500)
    fassung: str | None = Field(default=None, max_length=500)


class BegriffeAufloesenAnfrage(BaseModel):
    """Namen zum Abgleich gegen die Begriffe eines Curriculum-Fachs (0.44, AQ)."""
    namen: list[BegriffName] = Field(default_factory=list, max_length=200)


class QuerverweiseAnfrage(BaseModel):
    """Kompetenzen, deren Querverweise in andere Fächer gesucht sind (AY Teil 1). Obergrenze:
    der größte Fachplan (Deutsch, etwa 1.250 inhaltsbezogene Kompetenzen) mit Luft."""
    kompetenz_ids: list[UUID] = Field(default_factory=list, max_length=3000)
    nur_veroeffentlicht: bool = False


class QuerverweisFundstelle(BaseModel):
    curriculum_id: str
    curriculum: str
    kapitel_id: str
    kapitel: str
    status: str  # active · draft
    stufen: Optional[str] = None


class QuerverweisRead(BaseModel):
    """Ein Querverweis des Bildungsplans in ein anderes Fach (`app/context/querverweise.py`)."""
    ziel_id: str
    typ: str  # ik · bereich · pk
    fach_id: int
    fach: str
    fach_code: Optional[str] = None
    fach_slug: str
    icon: Optional[str] = None
    color: Optional[str] = None
    nr: Optional[str] = None
    titel: str
    min_grade: Optional[int] = None
    max_grade: Optional[int] = None
    status: str
    ab_schuljahr: Optional[int] = None
    #: Wo das Zielfach die Stelle in einem Curriculum behandelt (Schritt 5).
    fundstellen: list[QuerverweisFundstelle] = Field(default_factory=list)


class CurriculumRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    metadata_: dict = Field(
        validation_alias="metadata",
        serialization_alias="metadata",
    )
    subject_id: int | None
    write_scope_group_id: int | None
    #: `active` oder `draft` (0.45) — die Oberfläche zeigt bei Entwürfen einen Hinweis.
    status: str = "active"
    kapitel: list[KapitelRead]
    can_edit: bool
    # 0.45 (AP Teil A, Schritt 4): Veröffentlichen und „Als Entwurf kopieren“.
    darf_veroeffentlichen: bool = False
    wer_veroeffentlicht: str = ""
    darf_kopieren: bool = False
    darf_loeschen: bool = False
    offener_entwurf: dict | None = None
    kopie_von: dict | None = None
    #: Auflösung der Begriffe aller Einträge für die lesende Person (0.44, AQ) — neben dem
    #: Baum, nicht in ihm (`app/context/curriculum_begriffe.py`).
    begriffe: list[dict] = Field(default_factory=list)
    #: Gilt die Fassung des Curriculums noch nicht für alle seine Stufen: das Schuljahr, ab dem
    #: sie es tut („2029/30“), sonst None (0.88.6). Der Weg in die Vernetzung der Fächer öffnet
    #: dieses Jahr — vorher zeigt die Zeitachse das Curriculum nicht oder nur zum Teil.
    vernetzung_schuljahr: str | None = None


# ── Bildungsplan Hierarchie Schemas ────────────────────────────────────────


class IkKompetenzRead(BaseModel):
    """Inhaltsbezogene Kompetenz (IK) für Bildungsplan-Hierarchie."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    min_grade: int | None = None
    max_grade: int | None = None
    niveau: str = "regulär"
    metadata_: dict = Field(
        default_factory=dict,
        validation_alias="metadata",
        serialization_alias="metadata",
    )


class LeitideeRead(BaseModel):
    """Leitidee mit IK-Kompetenz-Kindern und optionalen Unter-Leitideen (rekursiv)."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    content: str | None = None
    min_grade: int | None = None
    max_grade: int | None = None
    niveau: str = "regulär"
    metadata_: dict = Field(
        default_factory=dict,
        validation_alias="metadata",
        serialization_alias="metadata",
    )
    ik_kompetenzen: list[IkKompetenzRead] = Field(default_factory=list)
    unter_leitideen: list["LeitideeRead"] = Field(default_factory=list)


LeitideeRead.model_rebuild()


class BandRead(BaseModel):
    """Ein Jahrgangsstufen-Niveau-Band, z. B. Kl. 5–6 oder Kl. 11–12 · Basis."""

    min_grade: int
    max_grade: int
    niveau: str
    label: str


class PkKompetenzRead(BaseModel):
    """Prozessbezogene Kompetenz (PK) für Bildungsplan-Hierarchie."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    metadata_: dict = Field(
        default_factory=dict,
        validation_alias="metadata",
        serialization_alias="metadata",
    )


class PkGruppeRead(BaseModel):
    """PK-Gruppe mit ihren PK-Kompetenz-Kindern."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    metadata_: dict = Field(
        default_factory=dict,
        validation_alias="metadata",
        serialization_alias="metadata",
    )
    pk_kompetenzen: list[PkKompetenzRead] = Field(default_factory=list)


class FachplanTreeRead(BaseModel):
    """Verschachtelte Bildungsplan-Hierarchie für ein Fach."""
    model_config = ConfigDict(from_attributes=True)

    fachplan: ContextNodeRead | None = None
    leitideen: list[LeitideeRead] = Field(default_factory=list)
    pk_gruppen: list[PkGruppeRead] = Field(default_factory=list)
    can_edit: bool = False
    bands: list[BandRead] = Field(default_factory=list)
    selected_band: BandRead | None = None
    bp_version: str = ""
    available_versions: list[str] = Field(default_factory=list)
    #: Kommende Fassungen (`upcoming`, 0.46) → Startjahr des Schuljahrs, ab dem sie für das Fach
    #: gelten (`None`, wenn der Fahrplan es nicht hergibt).
    kuenftige_versionen: dict[str, int | None] = Field(default_factory=dict)


# ── „Meine Bausteine" (AP7) ──────────────────────────────────────────────────


class AufmerksamkeitRead(BaseModel):
    """Zählwerte für Warnbanner und Sidebar — aus **einer** Abfrage.

    `gesamt` ist nicht die Summe der Kategorien: Ein Baustein kann in mehreren
    zugleich stecken und wird nur einmal gezählt.
    """

    gesamt: int = 0
    laeuft_bald_ab: int = 0
    abgelaufen: int = 0
    archivierte_referenzen: int = 0
    unvollstaendig: int = 0


class MeinBausteinRead(BaseModel):
    """Eine Zeile in „Meine Bausteine" — was A4 je Zeile verlangt, nicht mehr.

    Bewusst **nicht** `ContextNodeRead`: Der Inhalt gehört nicht in eine Liste
    (er kann sehr lang sein), und das Embedding schon gar nicht.
    """
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    category: str
    content_type: str | None
    status: str
    valid_until: date | None
    updated_at: datetime
    #: Welche Aufmerksamkeits-Kategorien zutreffen — trägt Warnfarbe und Filter.
    kategorien: list[str] = Field(default_factory=list)
    #: Ursprungs-Artefakt oder Assistent, falls bekannt (Herkunfts-Chip).
    herkunft: dict[str, Any] | None = None
    #: Einheiten und Stunden, in denen der Baustein steckt. Nur für Lehrkräfte
    #: gefüllt; leer heißt „nirgends eingesetzt" und damit Archiv-Kandidat (A4).
    eingesetzt_in: list["EinsatzortRead"] = Field(default_factory=list)


class FachabschnittRead(BaseModel):
    """Ein einklappbarer Abschnitt der Liste. `fach = None` → „Ohne Fach"."""

    subject_id: int | None = None
    fach: str | None = None
    anzahl: int = 0
    bausteine: list[MeinBausteinRead] = Field(default_factory=list)


class MeineBausteineRead(BaseModel):
    abschnitte: list[FachabschnittRead] = Field(default_factory=list)
    gesamt: int = 0
    aufmerksamkeit: AufmerksamkeitRead = Field(default_factory=AufmerksamkeitRead)


class BausteinVerwalten(BaseModel):
    """Was Selbstverwaltung in „Meine Bausteine" umfasst — und nicht mehr.

    Bewusst **nicht** `ContextNodeUpdate`: Der generische Weg öffnet Scopes, Inhalt
    und Metadaten. Für eine Seite, die auch Schüler:innen offensteht, wäre das zu
    breit — eine versehentlich auf `school` gestellte Sichtbarkeit veröffentlicht
    einen Text, den jemand für sich geschrieben hat. Leitprinzip 5 der UI-Notiz sagt
    dasselbe von der anderen Seite: „Verwalten ist nicht Bearbeiten."
    """

    title: str | None = Field(default=None, min_length=1, max_length=500)
    status: Literal["active", "archived"] | None = None
    #: Ausdrücklich `null` setzbar — das ist der Weg zu „gilt dauerhaft".
    valid_until: date | None = None
    valid_until_gesetzt: bool = Field(
        default=False,
        description=(
            "True, wenn `valid_until` bewusst mitgeschickt wurde. Ohne das Flag "
            "ließe sich `null` nicht von „Feld weggelassen“ unterscheiden."
        ),
    )


class EinsatzortRead(BaseModel):
    """Wo ein Baustein im Unterricht steckt — Chip in „Meine Bausteine" (A4)."""

    id: UUID
    titel: str
    content_type: str


class ZielZaehlung(BaseModel):
    """Ein offener Verweis samt Häufigkeit — die Arbeitsliste im Importbericht."""

    ziel: str
    anzahl: int


class KollisionRead(BaseModel):
    """Ein gleichnamiger Eintrag eines anderen Fachs (0.16, F7) — im Bericht und im Editor."""

    node_id: UUID
    titel: str
    fach: str | None = None
    #: Kennung (`seed_id`) für den Verweis `[[…]]` über Fachgrenzen.
    kennung: str | None = None
    #: „gleicher Titel", „gleicher Suchbegriff" …
    art: str
    sperrend: bool


class KollisionsZeileRead(BaseModel):
    datei: str
    titel: str
    fach: str
    gegen: KollisionRead
    #: `uebergangen` · `abgegrenzt` · `hinweis` · `bestand`
    folge: str


class DateiErgebnisRead(BaseModel):
    """Eine Zeile der Importvorschau (AP4).

    ⚠️ **Je Datei, nicht nur als Summe.** Der Dialog lässt bei handveränderten Knoten
    je Zeile wählen („behalten" oder „überschreiben"); eine Zahl „3 übersprungen"
    trüge diese Entscheidung nicht.
    """

    datei: str
    titel: str
    #: `neu` · `aktualisiert` · `unveraendert` · `uebersprungen` (Handänderung) ·
    #: `uebergangen` (gelesen, aber nicht geschrieben — Grund steht in `warnungen`)
    zustand: str
    node_id: UUID | None = None
    #: Arbeitsstand aus der Datei, im Wortlaut. Wird **nicht** importiert.
    pruefstatus: str = ""
    #: Trägt die Datei einen anderen Stand als „geprüft"? Import ist Freigabe — die
    #: Vorschau fragt dann nach, verhindert aber nichts.
    entwurf: bool = False
    #: Wohin die Datei geht — beim Lauf über mehrere Fächer (Admin-Seite, 0.15.2).
    fach: str = ""


class FachbegriffImportBericht(BaseModel):
    """Was ein Import- oder Probelauf ergeben hat (Paket 10, AP3).

    Dieselben Zahlen, die das Admin-Skript auf die Konsole schreibt. Der Probelauf
    liefert sie, **ohne** dass etwas geschrieben wurde — daran hängt die Vorschau aus
    AP4: Was hier steht, ist genau das, was der echte Lauf tun würde.
    """

    probelauf: bool
    #: Das Fach des Laufs; leer, wenn jede Datei ihr Fach selbst nennt (`fach_aus_datei`).
    fach: str
    neu: int = 0
    aktualisiert: int = 0
    unveraendert: int = 0
    #: Dateien, deren Knoten seit dem letzten Import in der Oberfläche bearbeitet
    #: wurde. Sie bleiben unangetastet, bis jemand das Überschreiben verlangt.
    uebersprungen: list[str] = Field(default_factory=list)
    kanten: int = 0
    kanten_geaendert: int = 0
    #: Knoten, deren Vektor verworfen wurde. Sie sind erst nach dem nächtlichen
    #: Backfill wieder über die Bedeutung auffindbar, nicht sofort.
    neu_einzubetten: int = 0
    warnungen: list[str] = Field(default_factory=list)
    #: Eine Zeile je gelesener Datei, in Bündelreihenfolge.
    dateien: list[DateiErgebnisRead] = Field(default_factory=list)
    #: Datei → Kennung, die der Lauf vergeben hat, weil `id:` fehlte.
    vergebene_ids: dict[str, str] = Field(default_factory=dict)
    offene_ziele: list[ZielZaehlung] = Field(default_factory=list)
    offene_fundstellen: list[ZielZaehlung] = Field(default_factory=list)
    archivierte_ziele: list[ZielZaehlung] = Field(default_factory=list)
    #: Kanten, die über eine Fachgrenze geschlossen wurden (0.16, F6).
    ueber_fachgrenzen: list[ZielZaehlung] = Field(default_factory=list)
    #: Gleichnamige Einträge anderer Fächer (0.16, F7).
    kollisionen: list[KollisionsZeileRead] = Field(default_factory=list)
