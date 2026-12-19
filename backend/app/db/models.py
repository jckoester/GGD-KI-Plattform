from __future__ import annotations

from datetime import datetime, date, timezone
from uuid import UUID, UUID as UUIDType

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint, event, text, TIMESTAMP, Text, ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, validates
from sqlalchemy.dialects.postgresql import JSONB, ARRAY as PGARRAY
from sqlalchemy import Numeric, Boolean, BigInteger, Float, Integer, SmallInteger, case, literal_column
from pgvector.sqlalchemy import Vector

import enum
from typing import Optional

from app.config import settings
from app.context.lookup import titel_normalisiert_sql


class Base(DeclarativeBase):
    pass


def _jetzt() -> datetime:
    """Zeitpunkt für `onupdate`. Python-seitig, nicht `now()` in der Datenbank.

    Der Serverwert wäre gleichwertig, macht das Attribut aber nach dem Schreiben stale —
    im Async-Stack ist ein Nachladen an dieser Stelle eine Falle. Die Handschreibstellen
    im Projekt benutzen ohnehin `datetime.now(timezone.utc)`.
    """
    return datetime.now(timezone.utc)


def ohne_aenderungsstempel() -> dict:
    """Zusatz für `update(...).values(...)`, wenn die Schreibung **keine** Änderung ist.

    `updated_at` ist das einzige Änderungssignal, das Clients von außen haben (der
    Unterrichtsplanungs-Sync hängt daran, „Meine Bausteine" sortiert danach). Abgeleitete
    Daten — ein neu berechnetes Embedding, eine Fehlermarke der Einbettung — sind keine
    inhaltliche Änderung: Der Knoten liest sich danach genau wie vorher.

    `onupdate` feuert auch bei Core-`update()`, also auch im nächtlichen Backfill. Ohne
    diesen Zusatz sähe nach einem Modellwechsel **jeder** Knoten geändert aus. Die Spalte
    in `values()` mitzugeben unterdrückt `onupdate`; die Selbstzuweisung schreibt den
    alten Wert zurück.

    Nicht verwenden, wo sich der Zustand wirklich ändert (Archivieren, Löschen) — dort
    ist der Sprung erwünscht.
    """
    return {"updated_at": ContextNode.updated_at}


# Enums for CHECK constraints
class AssistantStatus(enum.Enum):
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    ACTIVE = "active"
    DISABLED = "disabled"
    ARCHIVED = "archived"


class AssistantAudience(enum.Enum):
    STUDENT = "student"
    TEACHER = "teacher"
    ALL = "all"


class AssistantScope(enum.Enum):
    PRIVATE = "private"
    SUBJECT_DEPARTMENT = "subject_department"
    TEACHERS = "teachers"
    ACTIVITY_GROUP = "activity_group"
    TEACHING_GROUP = "teaching_group"
    ALL_STUDENTS = "all_students"
    ALL = "all"


class AssistantVisibility(enum.Enum):
    PUBLIC = "public"
    PRIVATE = "private"
    HIDDEN = "hidden"


class MessageRole(enum.Enum):
    USER = "user"
    ASSISTANT = "assistant"


class ExchangeRateSource(enum.Enum):
    ECB = "ECB"
    MANUAL = "manual"


# 1. subjects
class Subject(Base):
    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Bildungsplan-Fachkürzel (z. B. 'M', 'CH'); aus config/subjects.yaml geseedet.
    # Nullable: nicht jedes Fach hat einen Bildungsplan-Code (z. B. Deutsch).
    fach_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    icon: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    color: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    min_grade: Mapped[Optional[int]] = mapped_column(nullable=True)
    max_grade: Mapped[Optional[int]] = mapped_column(nullable=True)
    sort_order: Mapped[int] = mapped_column(default=0, nullable=False)
    # Alternative SSO-Gruppennamen (z. B. 'bildende.kunst' → Fach 'kunst',
    # 'religion.ev' → 'religion-ev'); geseedet aus config/subjects.yaml.
    # Single Source of Truth statt sso.subject_aliases in auth.yaml.
    # PG-ARRAY (statt generischem sa.ARRAY), damit der Overlap-Operator (&&)
    # für das Alias-Matching in _resolve_subject_id zur Verfügung steht.
    sso_aliases: Mapped[list[str]] = mapped_column(
        PGARRAY(Text), nullable=False, server_default=text("'{}'"), default=list
    )
    # Fachkürzel des Stundenplans (WebUntis). Drittes Vokabular neben Slug und
    # `fach_code`: ETH≠ET, INFWFO≠INF — siehe Alembic 0045. Aus subjects.yaml geseedet.
    untis_codes: Mapped[list[str]] = mapped_column(
        PGARRAY(Text), nullable=False, server_default=text("'{}'"), default=list
    )
    # Fächer, die dieses Fach „mitliest" (Slugs, gerichtet): NwT → Biologie, Chemie …
    # Aus subjects.yaml geseedet, dort gegen die Slugs geprüft — siehe Alembic 0085.
    bezugsfaecher: Mapped[list[str]] = mapped_column(
        PGARRAY(Text), nullable=False, server_default=text("'{}'"), default=list
    )

    __table_args__ = (
        # Partiell-unique: Fächer ohne Bildungsplan-Code (fach_code IS NULL) dürfen
        # mehrfach vorkommen, gesetzte Codes müssen eindeutig sein (Migration 0022).
        Index(
            "idx_subjects_fach_code", "fach_code", unique=True,
            postgresql_where=text("fach_code IS NOT NULL"),
        ),
    )


# 2. groups
class Group(Base):
    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    subject_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True
    )
    sso_group_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Selbst vergebener Name, vom Schulkonto-Sync unangetastet. `name` gehört dem
    # Schulkonto (`sync_groups` überschreibt ihn bei jedem Login) und bleibt maßgeblich,
    # wo Maschinen lesen — vor allem in der Stundenplan-Zuordnung, die den Klassennamen
    # und die Kursart-Marker darin sucht.
    display_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Von der Lehrkraft gesetzte Freigabe für die Schüler:innen dieser Gruppe. Gelesen
    # **nur** bei `STUDENT_SUBJECTS_OPT_IN=true` (begrenzter Testbetrieb) — ohne den
    # Schalter ist die Spalte folgenlos und die Fachsicht die gewohnte.
    # Bewusst gesetzt statt abgeleitet: „Gruppe hat ein Lehrkraft-Mitglied" wäre eine
    # Aussage über die Person, nicht über die Gruppe — der Sync schreibt die Lehrkraft
    # beim Login in alle ihre Gruppen (siehe Alembic 0063).
    student_visible: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false"), default=False
    )
    # Der Jahrgang, **entschieden** (Alembic 0073). Leer heißt „noch nicht entschieden",
    # nicht „hat keinen": Dann leitet `app/groups/jahrgang.py` aus dem Namen ab. Nötig
    # wurde die Spalte für Gruppen **ohne Klasse** — Stundenplangruppen und Kursstufe
    # tragen nichts in `group_source_classes`, und ohne Jahrgang bot die
    # Curriculum-Auflösung alle Curricula des Fachs an.
    jahrgang: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    # Ob die Gruppe ihre Mitglieder aus den Quellklassen zieht (Alembic 0069).
    # **Entschieden, nicht gezählt:** Ob eine Gruppe den ganzen Klassenverband
    # unterrichtet oder eine Auswahl daraus, weiß nur die Lehrkraft — Religion und Ethik
    # teilen eine Klasse, ohne dass der Stundenplan zwei Klassennamen nennt. Die Anzahl
    # der Quellklassen ist nur die **Vorbelegung** beim Anlegen.
    erbt_mitglieder: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false"), default=False
    )
    # Letzter Tag der Gruppe (Alembic 0118, BT). Leer heißt: läuft. Ab dem Tag danach gilt sie
    # als früher — vor allen anderen Regeln, auch mit `sso_group_id` (`app/groups/aktualitaet.py`).
    # Gesetzt wird er „zum Halbjahr“: der Tag vor `halbjahreswechsel`.
    endet_am: Mapped[Optional[date]] = mapped_column(nullable=True)
    # Gewählte Variante des Jahresverlaufsplans (Alembic 0125, BJ). Leer: die Standardvariante gilt.
    # Bewusst ohne Fremdschlüssel auf context_nodes: ein CASCADE-TRUNCATE dort würde sonst die
    # Gruppen mitleeren. Zeigt die ID ins Leere, fällt die Auswahl auf die Standardvariante zurück
    # (Regel in `app/planning/verlaufsplan_gruppe.py`, Schritt 2).
    verlaufsplan_id: Mapped[Optional[UUID]] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    @property
    def anzeigename(self) -> str:
        """Der Name für Menschen — der selbst vergebene, sonst der aus dem Schulkonto."""
        return self.display_name or self.name

    __table_args__ = (
        CheckConstraint(
            "type IN ('school_class','subject_department','teaching_group','activity_group','teachers')",
            name="check_groups_type",
        ),
        Index("idx_groups_type", "type"),
        Index("idx_groups_subject_id", "subject_id"),
        Index("idx_groups_verlaufsplan_id", "verlaufsplan_id",
              postgresql_where=text("verlaufsplan_id IS NOT NULL")),
    )


# 2b. teacher_group_exclusions
class TeacherGroupExclusion(Base):
    __tablename__ = "teacher_group_exclusions"

    pseudonym: Mapped[str] = mapped_column(Text, primary_key=True)
    class_group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True
    )


# 3. group_memberships
class GroupMembership(Base):
    __tablename__ = "group_memberships"

    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    pseudonym: Mapped[str] = mapped_column(Text, primary_key=True)
    role_in_group: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Woher die Mitgliedschaft stammt — und damit, wer sie aufräumen darf (Alembic 0068).
    # Vorher war das aus Rolle und Gruppeneigenschaften **erraten**; mit dem Beitrittscode
    # trägt das nicht mehr, weil dann nicht jede Schüler-Mitgliedschaft geerbt ist.
    # Aufgeräumt wird nur `sso` (Immediate Mirror) und `geerbt` (Vererbungslauf).
    herkunft: Mapped[str] = mapped_column(Text, nullable=False, default="manuell")
    # Wann und über welchen Code jemand beigetreten ist (Alembic 0070). Beide `NULL`
    # für alles, was nicht per Code entstand. Sie tragen die Rücknahme von
    # Fehlbeitritten: ohne Namen lässt sich nur eine **Menge** zurücknehmen — eine
    # Code-Runde oder ein Tag daraus.
    beigetreten_am: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    join_code_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("group_join_codes.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "role_in_group IS NULL OR role_in_group IN ('teacher','student')",
            name="check_group_memberships_role",
        ),
        CheckConstraint(
            "herkunft IN ('sso','geerbt','code','eigen','manuell')",
            name="check_group_memberships_herkunft",
        ),
        Index("idx_group_memberships_pseudonym", "pseudonym"),
        Index("idx_group_memberships_join_code", "join_code_id"),
    )


class SsoGroupOffer(Base):
    """Eine neue SSO-Unterrichtsgruppe, die noch keiner Plattform-Gruppe zugeordnet ist.

    **Angeboten statt angelegt** (Alembic 0071). Aus den SSO-Daten lässt sich nicht
    bestimmen, ob `unterricht.9d.ch` die vorhandene Gruppe *Chemie 9D* meint oder eine
    neue ist — `ParsedGroup` trägt keine Klassennamen, nur einen Namen als Freitext. Eine
    falsche Verschmelzung schiebt zwei Jahrespläne ineinander und ist aus Nutzersicht
    nicht rückgängig zu machen; deshalb entscheidet die Lehrkraft.

    **Je Lehrkraft eine Zeile.** Sonst verstecken sich Angebote gegenseitig: Ignoriert
    eine Kollegin, wäre die Frage für alle weg.
    """

    __tablename__ = "sso_group_offers"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    sso_group_id: Mapped[str] = mapped_column(Text, nullable=False)
    pseudonym: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    subject_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True
    )
    gesehen_am: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")
    )
    # Gesetzt heißt abgelehnt. Die Zeile bleibt, damit die Frage nicht wiederkehrt.
    ignoriert_am: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("sso_group_id", "pseudonym", name="uq_sso_group_offers"),
        Index("idx_sso_group_offers_pseudonym", "pseudonym"),
    )


class GroupJoinCode(Base):
    """Ein Beitrittscode für eine Unterrichtsgruppe (Alembic 0070).

    **Gruppen-Berechtigung, kein Personenmerkmal.** Der Code gehört der Gruppe; wer ihn
    einlöst, hinterlässt eine Mitgliedschaft mit Pseudonym — dieselbe Datenkategorie wie
    jede andere Mitgliedschaft. Der Code selbst erlaubt keinen Rückschluss auf Personen
    und wird deshalb auch nicht personenbezogen gelöscht: Er verfällt und stirbt mit der
    Gruppe. Nur `erstellt_von` fällt unter die 90-Tage-Frist und wird dann genullt.

    **Kurzlebig statt lang und kompliziert.** Drei Tage Gültigkeit (Entscheidung Jan,
    23.09.2026): Der Code wird im Unterricht ausgegeben, der Beitritt geschieht sofort
    oder am selben Abend. Das macht zugleich die Rücknahme brauchbar — eine Code-Runde
    deckt dann faktisch eine Unterrichtsstunde ab.
    """

    __tablename__ = "group_join_codes"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    erstellt_am: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")
    )
    # Endet auf `_pseudonym`, damit `test_pseudonym_deletion_coverage` die Tabelle
    # findet — der Wächter erkennt sie am Namensmuster, nicht am Inhalt.
    erstellt_von_pseudonym: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    gueltig_bis: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    widerrufen_am: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    __table_args__ = (Index("idx_group_join_codes_group", "group_id"),)


class GroupSourceClass(Base):
    """Aus welchen Klassen sich eine Unterrichtsgruppe speist (Alembic 0068).

    Ersetzt `groups.source_class_group_id`. Eine Gruppe kann aus **mehreren** Klassen
    stammen — NwT 10a/10b/10c ist eine Gruppe aus drei Klassenverbänden. Mit der alten
    Spalte erbte sie bestenfalls aus einer davon.

    Beide Fremdschlüssel löschen mit (`CASCADE`): Verschwindet die Klasse, verschwindet
    die Herkunftsangabe — die Unterrichtsgruppe selbst bleibt und erbt eben nicht mehr
    von dort. `SET NULL` wie bei der alten Spalte geht nicht, weil beide Spalten den
    Schlüssel bilden.
    """

    __tablename__ = "group_source_classes"

    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    class_group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )

    __table_args__ = (
        Index("idx_group_source_classes_class", "class_group_id"),
    )


# 4. assistants
class Assistant(Base):
    __tablename__ = "assistants"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    subject_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True
    )
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    temperature: Mapped[Optional[float]] = mapped_column(Numeric(3, 2), nullable=True)
    max_tokens: Mapped[Optional[int]] = mapped_column(nullable=True)

    status: Mapped[str] = mapped_column(default="draft", server_default=text("'draft'"))
    audience: Mapped[str] = mapped_column(Text, default="student", server_default=text("'student'"))
    scope: Mapped[str] = mapped_column(Text, default="private", server_default=text("'private'"))
    scope_pending: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scope_group_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )

    visibility: Mapped[str] = mapped_column(
        Text, default="public", server_default=text("'public'")
    )

    @validates("visibility")
    def _visibility_ohne_private(self, _key, wert):
        """`private` heißt seit 0.22 `hidden` (Päckchen C1, F3, Jan 25.10.2026): nicht in
        Übersicht und Vorschlag, über Link und Einstieg erreichbar. Neben dem **Scope**
        `private` war ein zweites „privat“ nur verwirrend. Angenommen wird der alte Wert
        weiter (ältere YAML-Exporte), gespeichert wird `hidden` — hier, damit jeder
        Schreibweg (API, Import, Seed, Skripte) dasselbe tut."""
        return "hidden" if wert == "private" else wert

    min_grade: Mapped[Optional[int]] = mapped_column(nullable=True)
    max_grade: Mapped[Optional[int]] = mapped_column(nullable=True)

    tags: Mapped[Optional[list]] = mapped_column(ARRAY(Text), nullable=True)
    icon: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    import_metadata: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    tool_groups: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'")
    )

    # Bildarten (IDs aus config/image_models.yaml), die dieser Assistent führen darf.
    # **Leer = alle konfigurierten** — so behalten Assistenten aus der Zeit vor der
    # Mehrmodell-Fähigkeit ihr Verhalten ohne Datenmigration. Greift nur zusammen mit der
    # Tool-Gruppe `image_generation`.
    image_kinds: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'")
    )

    # 0.40 (Alembic 0102): Was der Assistent herstellt — Kennungen aus
    # `app/assistants/produkte.py`. Nicht leer = Werkzeug (Marke und Filter in der Liste).
    produces: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'")
    )

    # Päckchen AF (Alembic 0091): Fächer (Slugs), aus denen die Plattform die Definition eines
    # Operators holt, den die Schülernachricht nennt („Erläutere …"), und als Abschnitt
    # „Operator dieser Aufgabe" in den Systemtext setzt. **Leer = aus** — der Abschnitt gehört
    # zu einem Prompt mit Prüfregel (Plan „Operator-im-Satz-AF-Plan", F2/F3).
    operator_faecher: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'")
    )

    # 0.26 (Alembic 0093): Bausteine aus `app/assistants/bausteine/`, die die Plattform hinter
    # den Prompt hängt (etwa „Begleiten statt lösen“). Liste von Schlüsseln; leer = keiner.
    bausteine: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'")
    )

    # Pädagogische Lernverhalten-Augmentierungen (pedagogy.yaml), die für diesen
    # Assistenten deaktiviert sind — Liste von Augmentierungs-Keys. Greift nur in der
    # Schüler-Behandlung (Phase 13).
    disabled_augmentations: Mapped[list] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )

    force_cost_display: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    sort_order: Mapped[int] = mapped_column(default=0, server_default=text("0"))

    # Vorschlag im Chat (Alembic 0090, Päckchen C1 F5; ausgewertet erst mit C2).
    # `specific` — eng umrissene Aufgabe; `fallback` — allgemeiner Assistent eines Gebiets;
    # `never` — nie vorschlagen (Vorgabe: ohne Auslöser-Beispiele gäbe es nichts zu vergleichen).
    suggest: Mapped[str] = mapped_column(
        Text, nullable=False, default="never", server_default=text("'never'")
    )
    # Der Satz, mit dem der Dialog den Assistenten anbietet — die Beschreibung ist für Admins.
    suggestion_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # IDs allgemeiner Assistenten, die unter einem spezifischen Treffer erscheinen. Beim
    # Löschen eines Assistenten nimmt `delete_assistant` ihn aus allen Listen.
    fallbacks: Mapped[list] = mapped_column(
        ARRAY(Integer), nullable=False, default=list, server_default=text("'{}'")
    )

    available_from:  Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    available_until: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)

    created_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_by_pseudonym: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    creator_role: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'admin'")
    )
    reject_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Löschantrag für **schulweite** Assistenten (Alembic 0076). Bewusst ein Feld und
    # kein Status: Der Antrag schaltet nichts ab — der Assistent bleibt im Unterricht,
    # bis der Admin entscheidet. Ein Statuswert müsste überall wie `active` behandelt
    # werden und machte die Spalte mehrdeutig. Eigene Gruppen-Assistenten löscht die
    # Lehrkraft selbst; dort gibt es nichts zu beantragen.
    deletion_requested_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    deletion_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','pending_review','active','disabled','archived')",
            name="check_assistant_status",
        ),
        CheckConstraint(
            "audience IN ('student','teacher','all')",
            name="check_assistant_audience",
        ),
        CheckConstraint(
            "scope IN ('private','subject_department','teachers','activity_group',"
            "          'teaching_group','all_students','all')",
            name="check_assistant_scope",
        ),
        CheckConstraint(
            "scope_pending IS NULL OR scope_pending IN "
            "('private','subject_department','teachers','activity_group',"
            " 'teaching_group','all_students','all')",
            name="check_assistant_scope_pending",
        ),
        CheckConstraint(
            "visibility IN ('public','private','hidden')",
            name="check_assistant_visibility",
        ),
        CheckConstraint(
            "suggest IN ('specific', 'fallback', 'never')",
            name="check_assistant_suggest",
        ),
        CheckConstraint(
            "creator_role IN ('admin', 'teacher')",
            name="check_assistant_creator_role",
        ),
        Index("idx_assistants_status", "status"),
        Index("idx_assistants_subject_id", "subject_id"),
    )


# 4b. assistant_documents
class AssistantDocument(Base):
    __tablename__ = "assistant_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    assistant_id: Mapped[int] = mapped_column(
        ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False
    )
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        Index("idx_assistant_documents_assistant_id", "assistant_id"),
    )


# 4c. assistant_trigger_examples (Alembic 0090, Päckchen C1 Schritt 3)
class AssistantTriggerExample(Base):
    """Eine typische erste Nachricht, für die ein Assistent passt — oder gerade nicht.

    ``art``: ``beispiel`` oder ``gegenbeispiel`` (F4 b). Gepflegt über die Listen
    ``trigger_examples``/``trigger_counterexamples`` am Assistenten
    (:mod:`app.assistants.ausloeser`).

    ⚠️ **Der Vektor gilt nur zusammen mit ``embedding_model``.** Die Spalte hat keine feste
    Breite (anders als ``context_nodes.embedding``); ein Vektor eines anderen Modells ist
    veraltet und wird neu eingebettet, statt die Spalte umzustellen.
    """

    __tablename__ = "assistant_trigger_examples"

    id: Mapped[int] = mapped_column(primary_key=True)
    assistant_id: Mapped[int] = mapped_column(
        ForeignKey("assistants.id", ondelete="CASCADE"), nullable=False
    )
    art: Mapped[str] = mapped_column(Text, nullable=False)
    # `text_` wie `metadata_`: Ein Attribut `text` verdeckte im Klassenrumpf `sqlalchemy.text`.
    text_: Mapped[str] = mapped_column("text", Text, nullable=False)
    position: Mapped[int] = mapped_column(nullable=False, default=0, server_default=text("0"))
    embedding: Mapped[Optional[list]] = mapped_column(Vector(), nullable=True)
    embedding_model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "art IN ('beispiel', 'gegenbeispiel')", name="check_trigger_example_art"
        ),
        UniqueConstraint("assistant_id", "art", "text", name="uq_trigger_example_text"),
        Index("ix_trigger_examples_assistant", "assistant_id"),
    )


# 5. conversations
class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    pseudonym: Mapped[str] = mapped_column(nullable=False)
    subject_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL")
    )
    group_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL")
    )
    # Ab 0.15: Stundenbezug (Päckchen A, F4). Gehört immer zur Gruppe oben — gesetzt nur
    # mit ihr zusammen (`app/planning/stundenbezug.py`), und wer die Gruppe ändert, verliert ihn.
    stunde_node_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="SET NULL"), nullable=True
    )
    # Ab 0.46: Curriculumbezug (Curriculum-Assistent, `app/context/curriculum_bezug.py`).
    curriculum_node_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="SET NULL"), nullable=True
    )
    # Ab 0.46: der zuletzt erfolgreich geprüfte Stapel des Curriculum-Assistenten
    # (`preview_curriculum_operations`) — nach Zustimmung schreibt ihn `apply_curriculum_operations`
    # ohne Operationen, sofern sich das Curriculum seitdem nicht geändert hat.
    curriculum_vorschlag: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    # Ab Phase 8: aktuell aktiver Assistent (wird bei Wechsel mid-Chat aktualisiert)
    assistant_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("assistants.id", ondelete="SET NULL")
    )
    # Ab Phase 8: Snapshot beim letzten Assistentenwechsel (nicht nur beim Start)
    system_prompt_snapshot: Mapped[Optional[str]] = mapped_column(nullable=True)
    total_cost_usd: Mapped[Optional[float]] = mapped_column(
        Numeric(10, 6), default=0, server_default=text("0")
    )
    last_message_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model_used: Mapped[str] = mapped_column(Text, nullable=False)
    is_test: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    # Ruheregel des Assistenten-Vorschlags (Alembic 0092, Päckchen C2 F4): IDs der in dieser
    # Konversation schon angebotenen Assistenten, 0 = „Assistent beenden". Gefüllt beim
    # **Anzeigen**, geleert bei einem angenommenen Wechsel.
    vorgeschlagen: Mapped[list] = mapped_column(
        ARRAY(Integer), nullable=False, server_default=text("'{}'")
    )
    # Ab Phase 11 (ADR-008 Teil 7): Soft-Delete-Marker für geflaggte Konversationen.
    # Eine Konversation mit offenem Flag wird beim Nutzer-Löschwunsch nur ausgeblendet.
    # Vorschaumodus (0.29, ADR-016, F2 a): der simulierte Kontext (Jahrgang, Gruppe,
    # Assistent), wenn der Chat in der Vorschau entstand — sonst NULL. Eigene Liste, Frist
    # 30 Tage (`cleanup_stale_conversations`), keine Krisen-Flags und Zähler.
    # ⚠️ `none_as_null`: Ohne schreibt SQLAlchemy für ein ausdrücklich übergebenes None den
    # JSON-Wert `null`, und `IS NULL` trifft nicht mehr — in 0.29.0 galten so alle neuen Chats
    # in den Listen und im Löschlauf als Vorschau-Chats (repariert mit Migration 0100).
    preview_context: Mapped[Optional[dict]] = mapped_column(JSONB(none_as_null=True), nullable=True)
    hidden_by_user: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        Index("idx_conversations_pseudonym", "pseudonym"),
        Index("idx_conversations_last_message_at", "last_message_at"),
        Index("idx_conversations_group_id", "group_id"),
        Index("idx_conversations_stunde_node_id", "stunde_node_id",
              postgresql_where=text("stunde_node_id IS NOT NULL")),
        Index("idx_conversations_curriculum_node_id", "curriculum_node_id",
              postgresql_where=text("curriculum_node_id IS NOT NULL")),
    )


# 6. messages
class ZugAusloeser(Base):
    """Treffer eines Zug-Auslösers je Schülernachricht (0.26, Migration 0094) — ohne Text.

    Siehe `app/pedagogy/druck.py` und `scripts/zug_ausloeser_statistik.py`."""

    __tablename__ = "zug_ausloeser"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    #: Die wievielte Schülernachricht des Gesprächs (wie in der Anfrage gezählt, 1 = erste).
    nutzer_nachricht: Mapped[int] = mapped_column(nullable=False)
    art: Mapped[str] = mapped_column(Text, nullable=False)              # druck | lehrkraft
    quelle: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # regex | korpus | korpus-satz
    treffer: Mapped[bool] = mapped_column(nullable=False)
    anweisung: Mapped[bool] = mapped_column(nullable=False)
    erstellt: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False)

    # Aus Migration 0094 nachgetragen (0.34): Ohne sie meldete `alembic check` die Indizes
    # als zu löschen, und `--autogenerate` hätte es vorgeschlagen.
    __table_args__ = (
        Index("ix_zug_ausloeser_conversation", "conversation_id"),
        Index("ix_zug_ausloeser_erstellt", "erstellt"),
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False
    )
    role: Mapped[str] = mapped_column(nullable=False)
    content: Mapped[str] = mapped_column(nullable=False)
    # Der schulinterne Aliasname (`chat-standard`) — das, was an LiteLLM ging.
    model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Das Anbietermodell dahinter (`openai/openai/gpt-oss-120b`), beim Schreiben aufgelöst.
    # Der Alias allein ist für eine Quellenangabe wertlos; zitierfähig ist dieser Wert.
    # Nullable: bei nicht erreichbarem Proxy unbekannt, und für Bestandszeilen nicht
    # rekonstruierbar.
    provider_model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Aufgaben-Weiterleitung (Plan „Freier Schüler-Chat“, 7a, Migration 0113): das Modell, das
    # ohne Weiterleitung geantwortet hätte. Leer = nicht weitergeleitet. Die Oberfläche zeigt
    # für einen solchen Wechsel keinen Trenner; ein selbst gewählter zeigt weiter einen.
    weitergeleitet_von: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    assistant_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("assistants.id", ondelete="SET NULL"), nullable=True
    )
    # cost/token fields - nullable, only for assistant
    cost_usd: Mapped[Optional[float]] = mapped_column(Numeric(10, 6), nullable=True)
    # Wie belastbar `cost_usd` ist: `ausstehend` (wird im Hintergrund nachgetragen),
    # `vollstaendig` (alle Anfragen des Zuges abgerechnet), `unvollstaendig`
    # (Teilsumme — mindestens ein SpendLog blieb aus).
    #
    # `NULL` heißt **keine Aussage**, nicht „vollständig": So stehen alle Zeilen von
    # vor Migration 0058 da, und unter deren Beträgen sind Teilsummen, die niemand
    # mehr auseinanderhalten kann. Ebenso jede User-Nachricht, die gar keine Kosten
    # trägt.
    cost_status: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tokens_input: Mapped[Optional[int]] = mapped_column(nullable=True)
    tokens_output: Mapped[Optional[int]] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    # Durch eine bearbeitete Nachricht ersetzt (0088, 0.19): ausgeblendet, nicht gelöscht —
    # Krisenmeldung, Bausteine und Bilder hängen per CASCADE an ihr. Der Verlauf lässt sie
    # weg, die Krisen-Einsicht zeigt sie.
    ersetzt_am: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    # Antwort vorzeitig beendet (Stopp, Tab zu, Netz weg) — gespeichert ist der Teil bis dahin.
    abgebrochen: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Schreibende Werkzeuge, die diese Antwort ausgeführt hat — für den Hinweis beim
    # Bearbeiten, dass ihre Wirkung bleibt (Plan F6).
    werkzeuge_mit_wirkung: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant')",
            name="check_message_role"
        ),
        CheckConstraint(
            "cost_status IS NULL OR cost_status IN "
            "('ausstehend', 'vollstaendig', 'unvollstaendig')",
            name="check_messages_cost_status",
        ),
        Index("idx_messages_conversation_id", "conversation_id"),
        Index("idx_messages_assistant_id", "assistant_id"),
        Index("idx_messages_created_at", "created_at"),
        # Teilindex aus Migration 0058 (im Modell seit 0.34, `alembic check`).
        Index("idx_messages_cost_ausstehend", "created_at",
              postgresql_where=text("cost_status = 'ausstehend'")),
    )


#: Die Reihenfolge eines Gesprächs — für **jede** Abfrage, die Nachrichten in Folge
#: braucht: `.order_by(*NACHRICHTEN_FOLGE)`.
#:
#: ⚠️ **`created_at` allein ist mehrdeutig.** Frage und Antwort eines Zuges entstehen in
#: einer Transaktion (`_persist`), und `now()` ist in PostgreSQL deren **Beginn** — beide
#: tragen denselben Zeitstempel. Bei Gleichstand lieferte die Datenbank die Folge, die
#: ihr Abfrageplan zufällig ergab. Am 07.10.2026 kippte der Plan des Chat-Ladewegs auf
#: einen Hash Right Join (Statistiken nach vielen Messläufen): Er gibt die Nachrichten mit
#: Assistent zuerst aus, und jede Antwort stand über ihrer Frage. Innerhalb eines
#: Zeitpunkts kommt deshalb die Frage zuerst — das gilt auch für den ganzen Bestand,
#: ohne Migration.
NACHRICHTEN_FOLGE = (
    Message.created_at.asc(),
    case((Message.role == "user", 0), else_=1),
)


# 6b. generated_images (Phase 16 — Bildgenerierung)
class GeneratedImage(Base):
    """Referenz auf ein generiertes Bild; die Bytes liegen auf Disk (image_store).

    Stirbt per FK-Cascade mit seiner Konversation (93-Tage-Lifecycle) bzw. Nachricht.
    `message_id` wird erst in Schritt 5 gesetzt — die Assistant-Nachricht existiert bei
    der Generierung mid-Stream noch nicht.
    """

    __tablename__ = "generated_images"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    pseudonym: Mapped[str] = mapped_column(Text, nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), nullable=True
    )
    model: Mapped[str] = mapped_column(Text, nullable=False)
    # Bildart-ID, mit der das Bild erzeugt wurde. Nullable: Bilder von vor der
    # Mehrmodell-Fähigkeit haben keine, und aus Modell + Größe wäre sie nicht eindeutig
    # rekonstruierbar (zwei Bildarten dürfen dasselbe Modell nutzen).
    bildart: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Anbietermodell hinter `model` (siehe Message.provider_model).
    provider_model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    size: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(nullable=False)
    # Der (LLM-gebildete) Bild-Prompt — dient als „roher Quelltext" beim Promoten in die
    # Artefaktbibliothek (Phase 18). Nullable: Alt-Bilder vor Einführung der Spalte.
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        Index("idx_generated_images_conversation_id", "conversation_id"),
        Index("idx_generated_images_pseudonym", "pseudonym"),
    )


class RenderedSvg(Base):
    """Cache: Hash der Render-Quelle → fertiges SVG (Phase 17, Server-Rendering).

    Rendern ist eine reine, deterministische Funktion (Quelle → SVG), daher
    content-adressiert per Hash. Konversations-/nutzerunabhängig; altersbasiert
    aufgeräumt (`app.render.cache.cleanup_rendered_svg`). Der Sidecar hält zusätzlich
    einen eigenen In-Prozess-Cache; dies ist der persistente Haupt-Cache.
    """

    __tablename__ = "rendered_svg"

    hash: Mapped[str] = mapped_column(Text, primary_key=True)
    svg: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        Index("idx_rendered_svg_created_at", "created_at"),
    )


class Artifact(Base):
    """Persönliche Bibliothek: persistentes, konversationsübergreifendes Artefakt (Phase 18).

    Anders als `generated_images` (konversationsgebunden, 90/93-Tage-Lifecycle) überlebt ein
    Artefakt die Konversation. Bytes auf Disk (`app.artifacts.store`); `source` hält bei
    code-generierten Artefakten den **rohen Quelltext** (kopier-/re-export-fähig).
    `expires_at` wird beim Speichern aus der role-/jahrgangsbasierten Aufbewahrung eingefroren
    (kein Rollen-Lookup im Cleanup nötig). `origin_conversation_id` ist nur Herkunfts-Notiz
    (kein FK/CASCADE — das Artefakt überlebt die Konversation bewusst).
    """

    __tablename__ = "artifacts"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    owner_pseudonym: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # image | circuit | plot | smiles | mermaid | ggb | (document …)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Idempotenz-Schlüssel der Herkunft: `image:<image_id>` bzw. `<kind>:<quell-hash>`.
    # Zweimaliges „In Bibliothek speichern" desselben Inhalts liefert dasselbe Artefakt.
    origin_ref: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    origin_conversation_id: Mapped[Optional[UUID]] = mapped_column(nullable=True)
    # Anbietermodell, mit dem der Inhalt erzeugt wurde — beim Promoten aus der Quelle
    # übernommen. Muss hier stehen, weil das Artefakt die Konversation überlebt, die
    # Quellzeile aber per CASCADE mit ihr stirbt: Ohne die Kopie ist die Herkunft nach
    # spätestens 93 Tagen weg. Nullable, solange die Quelle keine kennt (Diagramme,
    # Dokumente — siehe Alembic 0050).
    provider_model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)

    # ── Ordnung der Werkstatt (0.41, Alembic 0103) ──────────────────────────
    # Eigenes Fach: beim Speichern aus dem Chat kopiert, danach änderbar. Überlebt die
    # Konversation (93 Tage) — bis 0.40 hing der Fachbezug allein an ihr. Keine Gruppe:
    # die Werkstatt ist privat, ein Gruppenbesitz wäre eine falsche Aussage.
    subject_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True
    )
    topic: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Ursprungsprodukt (etwa das Dokument eines Exports); geht mit ihm (Plan 0.41, F5).
    derived_from: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    # Name des Assistenten zur Zeit des Speicherns — Kopie wie `provider_model` (F12).
    assistant_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("idx_artifacts_owner", "owner_pseudonym"),
        Index("idx_artifacts_expires_at", "expires_at"),
        Index("idx_artifacts_owner_subject", "owner_pseudonym", "subject_id"),
        Index("idx_artifacts_derived_from", "derived_from"),
        # Idempotenz: pro Eigentümer:in höchstens ein Artefakt je Herkunft (partiell — nur
        # wenn origin_ref gesetzt; manuell erzeugte Artefakte tragen keine Herkunft).
        Index(
            "uq_artifacts_owner_origin", "owner_pseudonym", "origin_ref",
            unique=True, postgresql_where=text("origin_ref IS NOT NULL"),
        ),
    )


# 6b. conversation_flags (ADR-008 Teil 5)
# Automatisch (Phase 11: nur flag_source='auto_crisis') oder menschlich erzeugte Flags
# auf Konversationen. Persistent bis zum Löschen der Konversation.
class ConversationFlag(Base):
    __tablename__ = "conversation_flags"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    # Die auslösende Nachricht; CASCADE, damit kein verwaister Flag zurückbleibt.
    message_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), nullable=True
    )
    flag_source: Mapped[str] = mapped_column(Text, nullable=False)  # auto_crisis | auto_guardrail | manual_admin
    flag_category: Mapped[str] = mapped_column(Text, nullable=False)  # z. B. 'suizidalitaet'
    severity: Mapped[str] = mapped_column(Text, nullable=False)  # info | warning | alert
    trigger_rule: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Regelname, kein Klartext
    coreviewer_role: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    flagged_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="open", server_default=text("'open'")
    )
    # Zeitpunkt der Resolution (Flag → resolved/dismissed). Grundlage der
    # 180-Tage-Aufbewahrung im Cleanup (ADR-008 Teil 7).
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    # Wann zuletzt an diesen offenen Fall erinnert wurde (Migration 0059).
    # `NULL` = noch nie. Zwei Aufgaben: den täglichen Lauf davon abhalten, täglich
    # dieselbe Liste zu schicken — und die Obergrenze davon abhängig machen, dass
    # überhaupt gewarnt wurde. Ungefragt zu löschen wäre der schlechtere Ausfall.
    last_reminder_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "flag_source IN ('auto_crisis','auto_guardrail','manual_admin')",
            name="check_flag_source",
        ),
        CheckConstraint(
            "severity IN ('info','warning','alert')",
            name="check_flag_severity",
        ),
        CheckConstraint(
            "status IN ('open','under_review','resolved','dismissed')",
            name="check_flag_status",
        ),
        Index("idx_flags_conversation", "conversation_id"),
        Index("idx_flags_status_severity", "status", "severity"),
        # Teilindex aus Migration 0059 (im Modell seit 0.34, `alembic check`).
        Index("idx_flags_offen_flagged_at", "flagged_at",
              postgresql_where=text("status IN ('open', 'under_review')")),
    )


# 6c. conversation_access_requests (ADR-008 Teil 6)
# Seit 0.85 (Päckchen BV): die Einsicht einer Person des Krisenteams (Rolle `review`) in eine
# geflaggte Konversation, gleich mit Status `approved` und Zeitfenster. Bis 0.84 ein Antrag des
# Admins mit Zweitfreigabe (`pending` → `approved`/`denied`, `coreviewer`); diese Spalten und
# Zustände bleiben für alte Zeilen. Dazu der Auftrag zur Identifizierung an den Admin.
class ConversationAccessRequest(Base):
    __tablename__ = "conversation_access_requests"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    flag_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversation_flags.id", ondelete="CASCADE"), nullable=False
    )
    # Pseudonym der antragstellenden Person (kein Klarname).
    requested_by: Mapped[str] = mapped_column(Text, nullable=False)
    requested_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    # Optionaler Zusatzkontext der antragstellenden Person (z. B. out-of-band-Hinweis
    # einer Lehrkraft). NICHT der Zweck selbst — der ergibt sich aus dem Flag
    # (Kategorie + Schweregrad). Kein erzwungener Boilerplate-Mindesttext.
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    required_coreviewer_role: Mapped[str] = mapped_column(
        Text, nullable=False, default="review", server_default=text("'review'")
    )
    # Beim Antrag gewünschte Fensterdauer (Stunden); wird bei Freigabe (Schritt 6)
    # zu access_granted_until = Freigabe-Zeitpunkt + access_window_hours.
    access_window_hours: Mapped[int] = mapped_column(
        nullable=False, default=48, server_default=text("48")
    )
    # Pseudonym der zweitfreigebenden review-Person; bis dahin NULL.
    coreviewer: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    coreviewer_approved_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    # Zeitfenster, bis zu dem die Einsicht erlaubt ist (gesetzt bei Freigabe).
    access_granted_until: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="pending", server_default=text("'pending'")
    )
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Wann zuletzt an diesen wartenden Antrag erinnert wurde (Migration 0060).
    # `NULL` = noch nie. Eigene Spalte trotz `flag_id`, weil die beiden Erinnerungen
    # an verschiedene Postfächer gehen: die des Flags an die Krisen-Zuständigen, diese
    # an die `review`-Personen. Steuert **nur** den Rhythmus, keine Löschfrist — ein
    # Antrag verfällt per Cascade mit seinem Flag.
    last_reminder_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    # Auftrag zur Identifizierung (Migration 0122, BV): Das Krisenteam braucht die Person hinter
    # dem Pseudonym; der Admin ordnet sie mit `scripts/krisenfall_zuordnen.py` zu. Gespeichert wird
    # nur wer, wann und ob es einen Treffer gab — **nie ein Name**.
    identification_requested_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    identification_requested_by_pseudonym: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    identification_done_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    identification_done_by_pseudonym: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    identification_result: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # treffer | kein_treffer

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','denied','expired','revoked')",
            name="check_access_request_status",
        ),
        CheckConstraint(
            "(identification_requested_at IS NULL) = (identification_requested_by_pseudonym IS NULL)",
            name="check_identification_requested_pair",
        ),
        CheckConstraint(
            "(identification_done_at IS NULL) = (identification_done_by_pseudonym IS NULL) "
            "AND (identification_done_at IS NULL) = (identification_result IS NULL)",
            name="check_identification_done_complete",
        ),
        CheckConstraint(
            "identification_done_at IS NULL OR identification_requested_at IS NOT NULL",
            name="check_identification_done_after_request",
        ),
        CheckConstraint(
            "identification_result IS NULL OR identification_result IN ('treffer','kein_treffer')",
            name="check_identification_result",
        ),
        # F10: Wer identifiziert, hat den Auftrag nicht erteilt und den Fall nicht geöffnet —
        # auch wenn jemand `admin` und `review` zugleich ist.
        CheckConstraint(
            "identification_done_by_pseudonym IS NULL OR (identification_done_by_pseudonym <> identification_requested_by_pseudonym "
            "AND identification_done_by_pseudonym <> requested_by)",
            name="check_identification_distinct_person",
        ),
        # 4-Augen-Prinzip auch auf DB-Ebene: Zweitperson ≠ Antragsteller.
        CheckConstraint(
            "coreviewer IS NULL OR coreviewer <> requested_by",
            name="check_access_request_distinct_coreviewer",
        ),
        CheckConstraint(
            "access_window_hours BETWEEN 1 AND 168",
            name="check_access_request_window_hours",
        ),
        Index("idx_access_requests_conversation", "conversation_id"),
        Index("idx_access_requests_flag", "flag_id"),
        Index("idx_access_requests_status", "status"),
        # Teilindex aus Migration 0060 (im Modell seit 0.34, `alembic check`).
        Index("idx_access_requests_pending_requested_at", "requested_at",
              postgresql_where=text("status = 'pending'")),
        Index("idx_access_requests_identification_open", "identification_requested_at",
              postgresql_where=text(
                  "identification_requested_at IS NOT NULL AND identification_done_at IS NULL"
              )),
    )


# 6d. conversation_access_audit (ADR-008 Teil 6: Protokoll)
# Append-only: jeder Einsicht-/Export-Zugriff erzeugt einen Eintrag. Wird von der
# App nie aktualisiert oder gelöscht (nur über CASCADE mit der Konversation).
class ConversationAccessAudit(Base):
    __tablename__ = "conversation_access_audit"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    access_request_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversation_access_requests.id", ondelete="CASCADE"), nullable=False
    )
    # Pseudonym der zugreifenden Person.
    viewer: Mapped[str] = mapped_column(Text, nullable=False)
    viewed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)  # view | export | annotate | share
    ip_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "action IN ('view','export','annotate','share')",
            name="check_access_audit_action",
        ),
        Index("idx_access_audit_request", "access_request_id"),
    )


# 7. user_preferences
class UserPreference(Base):
    __tablename__ = "user_preferences"

    pseudonym: Mapped[str] = mapped_column(primary_key=True)
    preferences: Mapped[dict] = mapped_column(
        JSONB, default={}, server_default=text("'{}'")
    )


class BudgetAccrual(Base):
    """Bis zu welcher Unterrichtswoche einer Nutzerin Budget zugeteilt wurde.

    Das Budget wird nicht zurückgesetzt, sondern wöchentlich aufgestockt
    (``Budget-Wochenmodell-Plan.md``). Diese Zeile ist der Merkposten dafür — ohne sie
    wüsste ein zweiter Lauf in derselben Woche nicht, dass er nichts mehr zu tun hat.

    Bei ~40 Läufen im Schuljahr über alle Nutzer fällt ein Teilabbruch nicht auf; deshalb
    ist Idempotenz hier keine Feinheit, sondern die Voraussetzung dafür, dass man den Lauf
    ohne Nachdenken wiederholen kann.

    ``schuljahr`` erledigt den Jahreswechsel nebenbei: Steht dort ein anderes als das
    aktuelle, beginnt die Zählung von vorn — es braucht keinen eigenen Rücksetzlauf.
    """

    __tablename__ = "budget_accrual"

    pseudonym: Mapped[str] = mapped_column(primary_key=True)
    # Aus school_year.yaml, z. B. "2026/27".
    schuljahr: Mapped[str] = mapped_column(Text, nullable=False)
    # `Unterrichtswoche.index` der zuletzt gebuchten Woche (1-basiert).
    letzte_woche: Mapped[int] = mapped_column(nullable=False)
    # Wann zuletzt gebucht wurde. `onupdate` seit 0.46 — vorher blieb hier der erste Eintrag
    # stehen, weil `merke()` nur Schuljahr und Woche fortschreibt. Clientseitig, keine Migration.
    aktualisiert_am: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), onupdate=text("now()"), nullable=False
    )


class BudgetGrant(Base):
    """Ein von Hand aufgebuchter Zuschlag — und zugleich sein Protokoll (0.12, AP1).

    **Append-only.** Jede Vergabe ist eine Zeile; geändert oder gelöscht wird nichts
    (außer mit dem Konto, s. u.). Damit ist die Tabelle das Protokoll, das die Roadmap
    verlangt — ein eigenes `audit_log` braucht es dafür nicht (seit 0.28 gibt es eins; die
    Zuschläge bleiben hier, weil die Tabelle zugleich die Grundlage der Budgetrechnung ist).

    **Warum eine eigene Tabelle und nicht einfach `max_budget` anheben.** Die
    Wochenaufstockung deckelt die Grenze auf `verbrauch + vorsprung × wochenbetrag`. Ein
    nur am Proxy erhöhtes Limit liegt über diesem Deckel und friert die Aufstockung ein,
    bis der Verbrauch aufholt — gemessen: sieben Wochen ohne Zuwachs. Der Zuschlag wäre
    eine **Vorauszahlung** der kommenden Wochen, keine Zugabe. Die Summe dieser Zeilen
    hebt deshalb den Deckel mit an (`accrual.berechne(zusatz_usd=…)`).

    **Je Mitglied, nicht je Gruppe** (F1). Budgets leben am LiteLLM-*User*; eine
    Gruppenvergabe schreibt eine Zeile je Mitglied und vermerkt die Gruppe in
    `quelle_gruppe_id`. Wer später beitritt, bekommt nichts — der Zuschlag hängt am
    Menschen, nicht an der Mitgliedschaft.

    **Endet mit dem Schuljahr** (F2). `schuljahr` filtert in der Aufstockung; Zeilen
    eines früheren Jahres wirken nicht mehr.

    ⚠️ **Kein Fremdschlüssel auf `pseudonym_audit`** — wie `budget_accrual`. Die Zeilen
    werden deshalb in `cleanup_inactive_accounts` ausdrücklich mitgelöscht; ohne diese
    Zeile bliebe je verlassenem Konto ein Pseudonym zurück, das nichts mehr aufräumt.
    """

    __tablename__ = "budget_grants"

    id: Mapped[int] = mapped_column(primary_key=True)
    pseudonym: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    # Aus school_year.yaml, z. B. "2026/27".
    schuljahr: Mapped[str] = mapped_column(Text, nullable=False)
    betrag_usd: Mapped[float] = mapped_column(nullable=False)
    grund: Mapped[str] = mapped_column(Text, nullable=False)
    # Pseudonym der vergebenden Person — keine reale Identität.
    # NULL nach der Kontolöschung der vergebenden Person (Päckchen U, F2; Alembic 0115).
    erstellt_von: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    erstellt_am: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    # Gruppe, über die vergeben wurde; NULL bei Einzelvergabe. Wird die Gruppe
    # gelöscht, bleibt die Zeile (sie ist Protokoll) und verliert nur den Verweis.
    quelle_gruppe_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )
    # `zuschlag` (Verwaltung) oder `nachschlag` (selbst aus dem Schultopf, Päckchen AI, 0121).
    # Beide heben den Deckel gleich an; die Art zählt für Kontingent und „einmal je Woche“.
    art: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'zuschlag'"))

    __table_args__ = (
        CheckConstraint("betrag_usd > 0", name="check_budget_grants_positiv"),
        CheckConstraint("art IN ('zuschlag','nachschlag')", name="check_budget_grants_art"),
        Index("ix_budget_grants_pseudonym_schuljahr", "pseudonym", "schuljahr"),
    )


class SystemSpend(Base):
    """Was die Plattform für sich selbst verbraucht — eine Zeile je Tag (0.12, AP3).

    Einbettungen (Suche, Import, Backfill), Assistenten-Vorschlag und Aufgabenerkennung im
    Schüler-Chat (siehe `app/litellm/systemkonto.py`); sie gehören keiner Person und erscheinen
    deshalb in keinem `messages.cost_usd`. Der Betrag kommt aus dem
    Antwortkopf `x-litellm-response-cost`, nicht aus den SpendLogs des Proxys: So zählt
    er auch, solange noch der Master-Key benutzt wird, und Zeitraum und Zeitzone
    funktionieren wie bei den Nachrichten.

    `tag` ist das **Berliner** Datum des Aufrufs. `kosten_usd` führt wie
    `messages.cost_usd` die Währung der LiteLLM-Preise, im Euro-Betrieb also Euro.
    Kein Personenbezug, deshalb kein Eintrag in der Kontolöschung.
    """

    __tablename__ = "system_spend"

    tag: Mapped[date] = mapped_column(primary_key=True)
    # Wofür (seit 0119): `einbettung`, `vorschlag`, `aufgabe`, `messung`; Bestand `unbekannt`.
    # Daraus wird der Systemzuschlag gemessen, der die Schätzung von 15 % ablöst (E22).
    zweck: Mapped[str] = mapped_column(
        Text, primary_key=True, server_default=text("'unbekannt'")
    )
    kosten_usd: Mapped[float] = mapped_column(nullable=False, server_default=text("0"))
    anfragen: Mapped[int] = mapped_column(nullable=False, server_default=text("0"))


class BudgetTopf(Base):
    """Eine Buchung im Schultopf — **ohne Pseudonym** (Päckchen AI, 0120).

    Der Schultopf ist die nicht garantierte Schicht über dem Wochenbetrag: Was die Kappung
    im Montagslauf abschneidet (`verfall`), fließt hinein; eine Reserve füllt ihn zu Beginn
    (`reserve`); Nachschläge entnehmen daraus (`nachschlag`, negativ). Zwei Töpfe:
    `schueler` und `lehrkraefte` (E3). Der Stand ist die Summe der Zeilen des Schuljahres
    (`app/budget/topf.py`); mit dem Schuljahr verfällt er wie die Reste.

    Verfall steht als **eine Zeile je Woche und Topf** da (Teilindex `uq_budget_topf_verfall`),
    die der Montagslauf je Person in derselben Transaktion wie den Merkposten aufaddiert — ein
    abgebrochener Lauf verliert so nichts und bucht nichts doppelt.

    `betrag_usd` führt wie `budget_grants` die Währung des Proxys.
    """

    __tablename__ = "budget_topf"

    id: Mapped[int] = mapped_column(primary_key=True)
    schuljahr: Mapped[str] = mapped_column(Text, nullable=False)
    topf: Mapped[str] = mapped_column(Text, nullable=False)
    art: Mapped[str] = mapped_column(Text, nullable=False)
    betrag_usd: Mapped[float] = mapped_column(Numeric(12, 6), nullable=False)
    montag: Mapped[Optional[date]] = mapped_column(nullable=True)
    grund: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Kein `erstellt_von`: Das wäre eine Pseudonym-Spalte mit Lösch- und Exportpflicht.
    # Reserve und Korrektur bucht heute ein Skript; die Oberfläche (Teil B) schreibt ins Audit-Log.
    erstellt_am: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint("topf IN ('schueler','lehrkraefte')", name="check_budget_topf_topf"),
        CheckConstraint(
            "art IN ('reserve','verfall','nachschlag','korrektur')", name="check_budget_topf_art"
        ),
        Index("ix_budget_topf_schuljahr_topf", "schuljahr", "topf"),
        Index(
            "uq_budget_topf_verfall", "schuljahr", "topf", "montag",
            unique=True, postgresql_where=text("art = 'verfall'"),
        ),
    )


class BudgetAnsatz(Base):
    """Haushaltsansatz eines Haushaltsjahres — **ohne Pseudonym** (Päckchen AI, Teil B, 0123).

    Drei Posten in Euro: Schüler:innen, Lehrkräfte, System (E20, E27). Das Haushaltsjahr
    2027 zählt den Verbrauch vom 01.12.2026 bis 30.11.2027 (E26, `app/budget/haushalt.py`).
    Bearbeitbar sind das laufende und das nächste Jahr; ältere bleiben als Archiv (E35).
    Wer geändert hat, steht im Audit-Log (`budget_plan_changed`), nicht hier.
    """

    __tablename__ = "budget_ansatz"

    haushaltsjahr: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    schueler_eur: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    lehrkraefte_eur: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    system_eur: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    # Vorgeplante Wochenbeträge und Nutzerzahlen (`{"betraege": {key: eur}, "personen": {key: n}}`).
    # Nie automatisch angewendet; im laufenden Jahr bietet `/budget` sie zum Übernehmen an.
    planung: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    geaendert_am: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "schueler_eur >= 0 AND lehrkraefte_eur >= 0 AND system_eur >= 0",
            name="check_budget_ansatz_nicht_negativ",
        ),
        CheckConstraint("haushaltsjahr BETWEEN 2000 AND 2999", name="check_budget_ansatz_jahr"),
    )


class BudgetWoche(Base):
    """Verbrauch je Kalenderwoche und Gruppe — **ohne Pseudonym** (Päckchen AI, 0119).

    `/budget` las Hochrechnung und Verlauf aus `messages.cost_usd`. Die Nachrichten
    verschwinden aber mit den Chats nach 93 Tagen und mit den Konten nach 90 Tagen ohne
    Login — die Hochrechnung sänke still. Diese Tabelle hält die Wochensummen fest, solange
    die Nachrichten noch vollständig sind (`app/budget/wochenstatistik.py`).

    `gruppe`: `stufe_5` … `stufe_12`, `lehrkraefte`, `unbekannt` (kein Eintrag in
    `pseudonym_audit` mehr). `verbrauch_usd` führt wie `messages.cost_usd` die Währung der
    LiteLLM-Preise. Verfall und Nachschläge schreiben spätere Schritte (Schultopf).
    Kein Personenbezug, deshalb kein Eintrag in der Kontolöschung.
    """

    __tablename__ = "budget_wochen"

    montag: Mapped[date] = mapped_column(primary_key=True)
    gruppe: Mapped[str] = mapped_column(Text, primary_key=True)
    verbrauch_usd: Mapped[float] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0")
    )
    nachrichten: Mapped[int] = mapped_column(nullable=False, server_default=text("0"))
    verfall_usd: Mapped[float] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0")
    )
    nachschlag_usd: Mapped[float] = mapped_column(
        Numeric(12, 6), nullable=False, server_default=text("0")
    )
    nachschlaege: Mapped[int] = mapped_column(nullable=False, server_default=text("0"))
    aktualisiert_am: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )


# 8. pseudonym_audit
class PseudonymAudit(Base):
    __tablename__ = "pseudonym_audit"

    pseudonym: Mapped[str] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(nullable=False)  # Primärrolle (teacher>student), für Budget
    # Voller Rollensatz inkl. additiver Rollen (admin/review) — Basis für die automatische
    # Session-Revocation bei Rollen-Schrumpfung (Sicherheits-Audit #11). Nullable, wird beim
    # ersten Login nach dem Rollout gefüllt.
    roles: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    grade: Mapped[Optional[int]] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    last_login_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    revoked_all_before: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    litellm_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class AuditLog(Base):
    """Audit-Log (0.28, ADR-010 Teil 2, Nachtrag §2.5) — sicherheitsrelevante Ereignisse.

    **Nur anhängen.** Ein Trigger weist `UPDATE`, `DELETE` und `TRUNCATE` ab, außer die
    Transaktion hat `SET LOCAL audit.aufraeumen = 'on'` gesetzt (Aufräum-Lauf, Kontolöschung).
    Geschrieben wird nur über `app/core/audit.py` — dort steht, welche Ereignisse es gibt und
    welche Felder nie hineingehören.

    Keine Inhalte: kein Chattext, kein Meldungstext, keine Tokens (ADR-010 §2.1).
    """
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    category: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    actor_pseudonym: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor_role: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    target_type: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    target_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    retention_class: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "category IN ('auth','admin','access','moderation','secret','system')",
            name="check_audit_log_category",
        ),
        CheckConstraint(
            "retention_class IN ('auth','admin','access','moderation','secret','system')",
            name="check_audit_log_retention_class",
        ),
        Index("audit_log_occurred_at_idx", text("occurred_at DESC")),
        Index("audit_log_category_idx", "category", text("occurred_at DESC")),
        Index("audit_log_actor_idx", "actor_pseudonym", text("occurred_at DESC")),
    )


# 9. jwt_revocations
class JwtRevocation(Base):
    __tablename__ = "jwt_revocations"

    jti: Mapped[str] = mapped_column(primary_key=True)
    pseudonym: Mapped[str] = mapped_column(nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    reason: Mapped[Optional[str]] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        Index("idx_jwt_revocations_pseudonym", "pseudonym"),
        Index("idx_jwt_revocations_expires_at", "expires_at"),
    )


class StepupConsumed(Base):
    """Verbrauchte Step-up-Token-`jti` (Einmalverwendung, Sicherheits-Audit #3 Teil C).

    Ein Step-up-Token ist an (sub, action, resource_id) gebunden und darf **nur einmal**
    eingelöst werden. Beim Einlösen wird die `jti` hier eingefügt; ein zweiter Versuch
    (Replay im TTL-Fenster) kollidiert am Primärschlüssel → abgelehnt. `expires_at`
    erlaubt das Aufräumen abgelaufener Einträge."""

    __tablename__ = "stepup_consumed"

    jti: Mapped[str] = mapped_column(Text, primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    consumed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        Index("idx_stepup_consumed_expires_at", "expires_at"),
    )


# 10. exchange_rates
class ExchangeRate(Base):
    __tablename__ = "exchange_rates"

    id: Mapped[int] = mapped_column(primary_key=True)
    eur_usd_rate: Mapped[float] = mapped_column(Numeric(10, 6), nullable=False)
    source: Mapped[str] = mapped_column(nullable=False)
    effective_from: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        Index("idx_exchange_rates_effective_from", "effective_from"),
        CheckConstraint(
            "source IN ('ECB', 'manual')",
            name="check_exchange_rate_source"
        ),
    )


# 11. site_config
class SiteConfig(Base):
    __tablename__ = "site_config"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False,
        server_default=text("now()")
    )
    updated_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


# Betreiber-Konfiguration (BY, Stufe B): eine Zeile je Bereich, geprüfter Wert als JSONB.
class BetreiberKonfiguration(Base):
    __tablename__ = "betreiber_konfiguration"

    bereich: Mapped[str] = mapped_column(Text, primary_key=True)
    inhalt: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


# 12. context_nodes
class ContextNode(Base):
    __tablename__ = "context_nodes"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    category: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    # Manuell gesperrter Titel: der BP-Import überschreibt ihn dann NICHT mehr, damit
    # Admin-Korrekturen an fehlerhaften Quell-Titeln einen Re-Import überleben (C1).
    title_locked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'")
    )
    # Vektorbreite aus den Settings (EMBEDDING_DIMENSIONS) — muss zur tatsächlich in der
    # DB angelegten Spalte passen. Ein Wechsel läuft über Migration + Re-Embedding, nicht
    # über die .env allein; siehe docs/runbooks/modellwechsel.md.
    embedding: Mapped[Optional[list]] = mapped_column(
        Vector(settings.embedding_dimensions), nullable=True
    )

    owner_pseudonym: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    read_scope: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'school'")
    )
    write_scope: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'private'")
    )
    read_scope_group_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )
    write_scope_group_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )
    assistant_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("assistants.id", ondelete="SET NULL"), nullable=True
    )
    subject_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True
    )
    min_grade: Mapped[Optional[int]] = mapped_column(nullable=True)
    max_grade: Mapped[Optional[int]] = mapped_column(nullable=True)
    niveau: Mapped[str] = mapped_column(server_default="regulär")
    # Bildungsplan-Edition als eigenes Feld (statt nur implizit im bp_id):
    # "" = Basis/V1, ".V2", ".V3" … Treibt die schuljahresabhängige Editionsauswahl.
    bp_version: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )

    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'active'")
    )
    valid_until: Mapped[Optional[date]] = mapped_column(nullable=True)
    archived_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    schuljahr: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    # `onupdate` statt Handarbeit an jeder Schreibstelle: Auf dem Kontextpfad blieb der
    # Zeitstempel bis 12.09.2026 stehen, weil die Endpunkte ihn schlicht nicht setzten —
    # eine geänderte Stunde sah von außen unverändert aus. Abgeleitete Schreibungen
    # nehmen `ohne_aenderungsstempel()` dazu.
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"),
        onupdate=_jetzt, nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "category IN ('document','knowledge','artifact','concept')",
            name="check_context_nodes_category",
        ),
        CheckConstraint(
            "read_scope IN ('global','school','subject','group','group_teachers','private')",
            name="check_context_nodes_read_scope",
        ),
        CheckConstraint(
            "write_scope IN ('global','school','subject','group','group_teachers','private')",
            name="check_context_nodes_write_scope",
        ),
        CheckConstraint(
            "status IN ('active','archived','deleted','draft','upcoming')",
            name="check_context_nodes_status",
        ),
        # Kommende Bildungsplan-Fassung (0.46, Alembic 0107) — nur an Bildungsplan-Typen.
        CheckConstraint(
            "status <> 'upcoming' OR content_type IN ('fachplan','leitidee','ik_kompetenz',"
            "'pk_gruppe','pk_kompetenz','leitperspektive','leitperspektive_aspekt','operator',"
            "'lfdb_baustein','lfdb_themenblock','lfdb_kompetenz')",
            name="check_context_nodes_upcoming_typ",
        ),
        # Entwürfe im Curriculum-Baum (0.45, Alembic 0106) und am Jahresverlaufsplan (BD, 0114).
        # Die Leseregel für Entwürfe (`pruefe_entwurf_lesen`) prüft den Status, nicht den Typ.
        CheckConstraint(
            "status <> 'draft' OR content_type IN ('curriculum','kapitel','lernsequenz','verlaufsplan')",
            name="check_context_nodes_draft_typ",
        ),
        CheckConstraint(
            "read_scope NOT IN ('subject','group','group_teachers') OR read_scope_group_id IS NOT NULL",
            name="check_context_nodes_read_group_id",
        ),
        CheckConstraint(
            "write_scope NOT IN ('subject','group','group_teachers') OR write_scope_group_id IS NOT NULL",
            name="check_context_nodes_write_group_id",
        ),
        CheckConstraint(
            """
            -- ⚠️ `group_teachers` rangiert **zwischen** `private` und `group`: Es ist
            -- enger als „alle Mitglieder“ und weiter als „nur ich“. Genau diese Ordnung hat
            -- am 24.09.2026 den Zuschnitt entschieden — `read=group_teachers` mit
            -- `write=group` verletzt die Bedingung, und zu Recht: Man dürfte schreiben,
            -- was man nicht lesen kann.
            CASE write_scope
              WHEN 'private' THEN 0 WHEN 'group_teachers' THEN 1 WHEN 'group' THEN 2
              WHEN 'subject' THEN 3 WHEN 'school' THEN 4 WHEN 'global' THEN 5
            END
            <=
            CASE read_scope
              WHEN 'private' THEN 0 WHEN 'group_teachers' THEN 1 WHEN 'group' THEN 2
              WHEN 'subject' THEN 3 WHEN 'school' THEN 4 WHEN 'global' THEN 5
            END
            """,
            name="check_context_nodes_scope_restrictivity",
        ),
        Index("idx_context_nodes_cat_type", "category", "content_type"),
        Index("idx_context_nodes_read", "read_scope", "read_scope_group_id"),
        Index(
            "idx_context_nodes_owner", "owner_pseudonym",
            postgresql_where=text("owner_pseudonym IS NOT NULL"),
        ),
        Index(
            "idx_context_nodes_assistant", "assistant_id",
            postgresql_where=text("assistant_id IS NOT NULL"),
        ),
        Index("idx_context_nodes_status", "status"),
        Index(
            "idx_context_nodes_valid_until", "valid_until",
            postgresql_where=text("valid_until IS NOT NULL"),
        ),
        Index(
            "idx_context_nodes_subject_id", "subject_id",
            postgresql_where=text("subject_id IS NOT NULL"),
        ),
        Index(
            "idx_context_nodes_grade", "min_grade", "max_grade",
            postgresql_where=text("min_grade IS NOT NULL"),
        ),
        Index(
            "idx_context_nodes_band", "subject_id", "min_grade", "max_grade", "niveau",
            postgresql_where=text("subject_id IS NOT NULL"),
        ),
        # Nachschlagen nach Titel (Migrationen 0053/0054, im Modell seit 0.34, `alembic check`):
        # exakter Treffer und Teiltreffer auf dem normalisierten Titel. Der Ausdruck kommt aus
        # derselben Quelle wie die Abfrage — weichen beide ab, bleibt der Index ungenutzt.
        # Jahresverlaufspläne (BD, Alembic 0114; Varianten BJ, Alembic 0125): je Fach, Stufe,
        # Schuljahr und Variante höchstens einer; je Fach, Stufe und Schuljahr höchstens eine
        # Standardvariante. Gelöschte und archivierte zählen nicht mit.
        Index(
            "uq_context_nodes_verlaufsplan", "subject_id", "min_grade",
            text("(metadata ->> 'schuljahr')"), text("(metadata ->> 'variante')"),
            unique=True,
            postgresql_where=text("content_type = 'verlaufsplan' AND status IN ('draft','active')"),
        ),
        Index(
            "uq_context_nodes_verlaufsplan_standard", "subject_id", "min_grade",
            text("(metadata ->> 'schuljahr')"),
            unique=True,
            postgresql_where=text(
                "content_type = 'verlaufsplan' AND status IN ('draft','active') "
                "AND metadata ->> 'standard' = 'true'"),
        ),
        Index("idx_context_nodes_titel_nachschlagen", text(titel_normalisiert_sql("title"))),
        Index("idx_context_nodes_titel_trigramm",
              literal_column(titel_normalisiert_sql("title")).label("titel_norm"),
              postgresql_using="gin", postgresql_ops={"titel_norm": "gin_trgm_ops"}),
        # ⚠️ **Kein Index auf `embedding`.** Die semantische Suche läuft absichtlich als
        # vollständiger Durchlauf. Der frühere HNSW-Index lieferte nur rund die Hälfte der
        # ähnlichsten Knoten und ließ sich weder durch Neuaufbau noch durch stärkere
        # Parameter darüber hinaus bringen — Begründung und Messwerte in Migration 0052.
        # Wer hier wieder einen Index einträgt, bekommt ihn beim nächsten `autogenerate`
        # zurück; der Prüfsatz (`scripts/search_eval.py`) schlägt dann an.
    )


@event.listens_for(ContextNode, "before_insert")
def _ablaufdatum_vorbelegen(mapper, connection, target: ContextNode) -> None:
    """Setzt `valid_until` aus der Taxonomie, wo der Erzeuger keins mitbringt.

    **Warum am Modell und nicht an den Aufrufern.** Knoten entstehen an fünf Stellen, und
    keine geht durch die andere: der allgemeine Anlege-Endpunkt, das Kopieren, die
    Unterrichtseinheit, die Stunde aus dem Planer und die Stunde aus dem
    Planungsassistenten. Bis 04.09.2026 wandte **keine** davon die Vorgabe an — sie stand
    in `taxonomy.yaml` und wirkte allein beim Reaktivieren. Gemessen: null von 19 134
    Knoten trugen ein Ablaufdatum, der nächtliche Lebenszyklus-Lauf archivierte also nie
    etwas. Die Regel fünfmal einzutragen hieße, fünf Gelegenheiten zu schaffen, sie beim
    sechsten Erzeuger zu vergessen.

    ⚠️ **Nur füllen, nie überschreiben.** Ein ausdrücklich gesetztes Datum — auch eines
    aus einem Import oder einer Migration — bleibt, wie es ist. Für die meisten Typen
    liefert die Taxonomie ohnehin `None`; dann tut die Regel nichts.
    """
    if target.valid_until is not None:
        return
    from app.context.ablauf import vorgeschlagenes_ablaufdatum

    target.valid_until = vorgeschlagenes_ablaufdatum(target.content_type)


class NodeAlias(Base):
    """Weitere Namen eines Bausteins — „Think-Pair-Share" neben „Ich-Du-Wir".

    **Warum eine Tabelle und nicht `metadata.aliase`.** Bis 09/2026 lagen Aliase als
    JSON-Liste in den Metadaten. Das trug für die zwei Typen, die sie pflegen
    (`methode`, `sozialform`), reichte aber nur fürs Embedding: Die Namenssuche sah sie
    nie. Ein Alias soll sich verhalten wie ein zweiter Titel — exakter Treffer **und**
    Ähnlichkeit —, und die Ähnlichkeitsstufe hängt am Trigramm-Index. Der greift nur auf
    einer Textspalte; über Elemente eines JSON-Arrays gibt es ihn nicht.

    ⚠️ **Die Reihenfolge trägt Bedeutung.** Für `methode` und `operator` gehen die Aliase
    in den Embedding-Input ein. Ändert sich ihre Reihenfolge, ändert sich der Eingabetext
    und damit der Vektor — bestehende Embeddings wären nicht mehr vergleichbar, ohne dass
    es jemandem auffiele. Deshalb ein aufsteigender `id` statt einer UUID: Er hält die
    Einfügereihenfolge fest, und danach wird gelesen.

    Die drei Indizes liegen auf **demselben** normalisierten Ausdruck wie bei den Titeln
    (`titel_normalisiert_sql`, Migrationen 0053/0054). Weicht die Abfrage davon ab,
    benutzt PostgreSQL sie stillschweigend nicht.
    """

    __tablename__ = "node_aliases"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    node_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), nullable=False
    )
    # Wie eingegeben — die Anzeige zeigt den Alias so, wie ihn jemand geschrieben hat.
    # Verglichen wird über den normalisierten Ausdruck, nicht über diese Spalte.
    alias: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        Index("idx_node_aliases_node", "node_id"),
        # Ausdrucksindizes aus Migration 0057 (im Modell seit 0.34, `alembic check`): exakter
        # Treffer, Teiltreffer (Trigramm) und ein Alias je Knoten nur einmal, normalisiert.
        Index("idx_node_aliases_norm", text(titel_normalisiert_sql("alias"))),
        Index("idx_node_aliases_trigramm",
              literal_column(titel_normalisiert_sql("alias")).label("alias_norm"),
              postgresql_using="gin", postgresql_ops={"alias_norm": "gin_trgm_ops"}),
        Index("uq_node_aliases_node_norm", "node_id", text(titel_normalisiert_sql("alias")),
              unique=True),
    )


# 13. context_edges
class ContextEdge(Base):
    __tablename__ = "context_edges"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    from_node_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), nullable=False
    )
    to_node_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), nullable=False
    )
    relation: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            # `reflects_on` fiel mit Migration 0056 weg — die Relation gehörte zum
            # in 0055 gestrichenen Knotentyp `reflexion`.
            # `is_a` seit Alembic 0078 (Paket 9): „ist ein(e)" als eigene Kantenart.
            # Hierarchie ist keine Spielart von `related_to` — Graphansicht und
            # Traversierung filtern nach Relationstyp (ADR-013), und `part_of` heißt
            # „Teil von", nicht „ist ein".
            "relation IN ('requires','used_with','part_of','develops',"
            "             'supersedes','references','follows','derived_from',"
            "             'related_to','is_a')",
            name="check_context_edges_relation",
        ),
        Index("idx_context_edges_from", "from_node_id"),
        Index("idx_context_edges_to", "to_node_id"),
        Index("idx_context_edges_relation", "relation"),
        Index(
            "idx_context_edges_unique",
            "from_node_id", "to_node_id", "relation",
            unique=True,
        ),
    )


# 14. node_engagement
class NodeEngagement(Base):
    __tablename__ = "node_engagement"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    pseudonym: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    group_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), nullable=True
    )
    node_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), nullable=False
    )
    relation: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    strength: Mapped[Optional[float]] = mapped_column(Numeric(3, 2), nullable=True)
    metadata_: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "relation IN ('introduced','knows','mastered','struggles_with')",
            name="check_node_engagement_relation",
        ),
        CheckConstraint(
            "(pseudonym IS NOT NULL) <> (group_id IS NOT NULL)",
            name="check_node_engagement_subject_xor",
        ),
        CheckConstraint(
            "group_id IS NULL OR relation = 'introduced'",
            name="check_node_engagement_group_relation",
        ),
        Index(
            "idx_engagement_pseudonym", "pseudonym",
            postgresql_where=text("pseudonym IS NOT NULL"),
        ),
        Index(
            "idx_engagement_group", "group_id",
            postgresql_where=text("group_id IS NOT NULL"),
        ),
        Index("idx_engagement_node", "node_id"),
        Index(
            "idx_engagement_unique_user",
            "pseudonym", "node_id", "relation",
            unique=True,
            postgresql_where=text("pseudonym IS NOT NULL"),
        ),
        Index(
            "idx_engagement_unique_group",
            "group_id", "node_id", "relation",
            unique=True,
            postgresql_where=text("group_id IS NOT NULL"),
        ),
    )


# 15. assistant_context_anchors
class AssistantContextAnchor(Base):
    __tablename__ = "assistant_context_anchors"

    assistant_id: Mapped[int] = mapped_column(
        ForeignKey("assistants.id", ondelete="CASCADE"), primary_key=True
    )
    node_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text, primary_key=True)

    __table_args__ = (
        CheckConstraint(
            "role IN ('always_include','retrieval_scope')",
            name="check_assistant_context_anchors_role",
        ),
    )


# 17. group_week_patterns — Wochenmuster einer Unterrichtsgruppe pro Halbjahr
class GroupWeekPattern(Base):
    __tablename__ = "group_week_patterns"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), nullable=False
    )
    halbjahr: Mapped[int] = mapped_column(nullable=False)
    weekday: Mapped[int] = mapped_column(nullable=False)   # 0=Montag … 4=Freitag
    start_period: Mapped[int] = mapped_column(nullable=False)
    periods: Mapped[int] = mapped_column(nullable=False, server_default=text("1"))
    # 'woechentlich' | 'a_woche' | 'b_woche'. Welche Wochen A sind, entscheidet
    # `ab_phasen()` in app/planning/calendar.py: Phase 0 ist die erste Unterrichtswoche des
    # Schuljahres, weitergezählt nach `ab_zaehlung`. Ein Ankerdatum gibt es bewusst nicht —
    # der Name ist gleichgültig, solange Ableitung und Slot-Generator dieselbe Regel
    # benutzen.
    rhythmus: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'woechentlich'")
    )

    __table_args__ = (
        CheckConstraint("halbjahr IN (1, 2)", name="check_gwp_halbjahr"),
        CheckConstraint("weekday BETWEEN 0 AND 4", name="check_gwp_weekday"),
        CheckConstraint("periods IN (1, 2)", name="check_gwp_periods"),
        CheckConstraint(
            "rhythmus IN ('woechentlich','a_woche','b_woche')", name="check_gwp_rhythmus"
        ),
        # Bewusst OHNE `rhythmus`: Eine Slot-Position gehört zu genau einem Rhythmus.
        # Sonst wäre „wöchentlich UND A-Woche" möglich — und erzeugte doppelte Slots.
        Index(
            "idx_gwp_unique",
            "group_id", "halbjahr", "weekday", "start_period",
            unique=True,
        ),
    )


# 18. lesson_slots — Unterrichtsstunden-Slots einer Gruppe
class LessonSlot(Base):
    __tablename__ = "lesson_slots"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(nullable=False)
    start_period: Mapped[Optional[int]] = mapped_column(nullable=True)
    periods: Mapped[int] = mapped_column(nullable=False, server_default=text("1"))
    halbjahr: Mapped[int] = mapped_column(nullable=False)
    kategorie: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'unterricht'")
    )
    ue_node_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="SET NULL"), nullable=True
    )
    stunde_node_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="SET NULL"), nullable=True
    )
    thema: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    anpassung_noetig: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # ── Ausfall: wer und was vorher (Alembic 0075) ───────────────────────────
    #
    # ⚠️ **Nur bedeutsam, solange `kategorie == 'ausfall'`.** Eine Datenbank-Bedingung
    # für diese Paarung gibt es bewusst nicht — der Snapshot-Restore schreibt `kategorie`
    # aus einem JSON, das die Spalten nicht kennt. Wer sie liest, prüft die Kategorie mit.
    #
    # `stundenplan | eigen | assistent`. Der Abgleich darf die **Kategorie** eines Slots
    # mit fremder Herkunft nicht überschreiben (dieselbe Regel wie bei
    # `group_memberships.herkunft`: Ein automatischer Lauf entfernt nur, was er selbst
    # gesetzt haben könnte). Die **Notiz** ist davon ausgenommen.
    ausfall_herkunft: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Die Kategorie davor — für den Rückweg. **Nicht `unterricht` annehmen:** Krankheit
    # am Klausurtag ist der Fall, in dem das die Prüfung verlöre.
    ausfall_vorher: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # ── Verlegung: Ziel des Ursprungs (Alembic 0126) ─────────────────────────
    #
    # Gesetzt nur am Ursprung einer Verlegung (`kategorie == 'verlegt'`). Der Zieltermin
    # trägt keine Gegenspalte; er wird über den Ursprung gefunden. Wird der Ziel-Termin
    # gelöscht, verliert der Ursprung den Verweis, bleibt aber `verlegt`.
    verlegt_auf_slot_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("lesson_slots.id", ondelete="SET NULL"), nullable=True
    )
    # Die Lehrkraft hat am Ursprung einer Verlegung geprüft: „Geprüft, passt so“. Solange
    # das nicht gesetzt ist, meldet der Hinweis „Verlegung offen“, sofern Inhalt geblieben
    # ist. Das ist eine eigene Entscheidung und nicht `anpassung_noetig`, das der Abgleich
    # bei Verlegungen selbst auf „nein“ setzt.
    verlegung_geprueft: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Am **Zieltermin** einer Verlegung, die der Stundenplan zurückgenommen hat, solange dort
    # noch Inhalt liegt: der Ursprung, wohin der Stoff zurückgehört (Alembic 0128). Beim Lösen
    # der Verlegung wird `verlegt_auf_slot_id` am Ursprung leer — ohne diese Spalte ginge die
    # Verbindung verloren. Leer, sobald zurückgeschoben oder „Geprüft, bleibt hier“.
    zurueckgenommen_von_slot_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("lesson_slots.id", ondelete="SET NULL"), nullable=True
    )
    nachbereitet_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    nachbereitet_auto: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Herkunft: 'pattern' (Generator aus dem Wochenmuster) | 'import' (Stundenplanquelle)
    # | 'manual' (von Hand). Ein Slot, der einmal 'manual' war, wird vom Sync nur noch
    # gemeldet, nie geändert (UP-8).
    source: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pattern'")
    )
    # Ein Termin, der noch nicht bestätigt ist: das zweite Halbjahr, vorläufig aus dem
    # Raster des ersten erzeugt, damit die Jahresplanung Termine hat. Kommt der echte
    # Stundenplan, wird das Halbjahr neu aufgebaut und die Planung umgehängt.
    #
    # **Unabhängig von `source`.** Dort steht, *woher* der Termin kommt; hier, ob er
    # *bestätigt* ist. Ein vorläufiger Slot ist weiterhin `source='pattern'`.
    vorlaeufig: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Hälfte einer geteilten Doppelstunde (Alembic 0087, 0.19). Unabhängig von `source`:
    # Die Herkunft bleibt, damit der Abgleich Ausfälle weiter einträgt. Der Neuaufbau aus
    # dem Wochenmuster verschont geteilte Termine wie importierte und von Hand gesetzte.
    geteilt: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # `lessonId` der Quelle — identifiziert die Unterrichts**reihe**, nicht diesen Slot.
    # Mehrere Slots teilen sie sich (belegt: 5 Perioden je lessonId). Zeilenidentität ist
    # und bleibt (group_id, date, start_period).
    external_uid: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    # Siehe ContextNode.updated_at. Der WebUntis-Sync schreibt Slots per rohem SQL, an
    # `onupdate` vorbei — er setzt den Zeitstempel selbst, und zwar bewusst nur bei
    # echten Änderungen (`app/calendar/sync.py`).
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"),
        onupdate=_jetzt, nullable=False
    )

    __table_args__ = (
        CheckConstraint("halbjahr IN (1, 2)", name="check_ls_halbjahr"),
        CheckConstraint(
            "kategorie IN ('unterricht','pruefung','ausfall','puffer','vertretung','verlegt')",
            name="check_ls_kategorie",
        ),
        CheckConstraint(
            "ausfall_herkunft IS NULL OR "
            "ausfall_herkunft IN ('stundenplan','eigen','assistent')",
            name="check_lesson_slots_ausfall_herkunft",
        ),
        CheckConstraint(
            "ausfall_vorher IS NULL OR ausfall_vorher IN "
            "('unterricht','pruefung','ausfall','puffer','vertretung')",
            name="check_lesson_slots_ausfall_vorher",
        ),
        CheckConstraint(
            "source IN ('pattern','import','manual')", name="check_ls_source"
        ),
        Index("idx_lesson_slots_group_date", "group_id", "date"),
        Index(
            "idx_lesson_slots_external",
            "group_id", "external_uid",
            postgresql_where=text("external_uid IS NOT NULL"),
        ),
        # Ein Entwurf hängt an höchstens einem Termin (0087) — `get_lesson` liest ihn mit
        # `scalar_one_or_none`. Erst beim Commit geprüft: Verschieben und Tauschen setzen
        # den Entwurf am Ziel, bevor sie ihn an der Quelle lösen.
        UniqueConstraint(
            "stunde_node_id",
            name="uq_lesson_slots_stunde_node_id",
            deferrable=True,
            initially="DEFERRED",
        ),
    )


# 19. slot_plan_snapshots — Append-only Undo-Verlauf pro Gruppe
class SlotPlanSnapshot(Base):
    __tablename__ = "slot_plan_snapshots"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "reason IN ('manual','edit','swap','regeneration','restore','assistant','reflow','mcp',"
            "'gruppe_beendet')",
            name="check_sps_reason",
        ),
        Index("idx_slot_snapshots_group", "group_id", "created_at"),
    )


# 15a. curriculum_snapshots (0.46, Päckchen AP Teil B, Schritt 3)
class CurriculumSnapshot(Base):
    """Ein Stand eines Curriculum-Baums vor dem Speichern — für „Rückgängig“.

    Angelegt vor jedem Speichern im Editor (`editor`) und vor jedem Schreibstapel des
    Assistenten (`assistant`). `payload`: Knoten (Curriculum, Kapitel, Lernsequenzen) und alle
    Kanten, die einen von ihnen berühren (`app/context/curriculum_verlauf.py`). Verschwindet mit
    dem Curriculum; je Curriculum höchstens `VERLAUF_LIMIT`.
    """

    __tablename__ = "curriculum_snapshots"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    curriculum_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint("reason IN ('editor','assistant')", name="check_cs_reason"),
        Index("idx_curriculum_snapshots_cur", "curriculum_id", "created_at"),
    )


# 15b. chat_artifacts (0.41, Päckchen AN, Schritt 10)
class ChatArtifact(Base):
    """Ein Produkt aus der eigenen Werkstatt, das an einer Konversation hängt (`@`).

    Gegenstück zu `ChatContextNode` für Produkte. Kaskade auf beiden Seiten: Verschwindet das
    Produkt, fällt der Anhang weg; die Konversation bleibt.
    """
    __tablename__ = "chat_artifacts"

    chat_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    artifact_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("artifacts.id", ondelete="CASCADE"), primary_key=True
    )
    added_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (Index("idx_chat_artifacts_artifact", "artifact_id"),)


# 16. chat_context_nodes
class ChatContextNode(Base):
    __tablename__ = "chat_context_nodes"

    chat_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    node_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), primary_key=True
    )
    added_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )


class MessageContextNode(Base):
    """Ein Baustein, der beim Antworten vorlag (0.14, Schritt 2).

    „Gefunden", nicht „verwendet" — was das Modell davon benutzt hat, weiß nur das Modell.
    ``herkunft`` ist `vorab` (die Grundschicht zur Frage) oder `werkzeug` (eine Suchrunde
    des Modells). ``position`` hält die Reihenfolge des ersten Auftretens; ``aehnlichkeit``
    gibt es nur für thematische Vorab-Treffer (1 − Kosinusdistanz).

    Löschkaskade auf **beiden** Seiten: Verschwindet die Nachricht (90-Tage-Regel,
    Löschen der Konversation) oder der Baustein, verschwindet der Verweis mit.
    """

    __tablename__ = "message_context_nodes"

    message_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    node_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    herkunft: Mapped[str] = mapped_column(Text, nullable=False)
    aehnlichkeit: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "herkunft IN ('vorab', 'werkzeug')", name="check_message_context_nodes_herkunft"
        ),
        Index("idx_message_context_nodes_node", "node_id"),
    )


# 23. calendar_sync_status — Ergebnis des Stundenplan-Abgleichs (UP-8, Schritt 10a)
class CalendarSyncStatus(Base):
    """Eine Zeile je Lehrkraft. Zugangsdaten stehen in der Umgebung, der Status hier —
    er ist veränderlicher Laufzeitzustand und lässt sich nicht in eine `.env` schreiben.
    """

    __tablename__ = "calendar_sync_status"

    pseudonym: Mapped[str] = mapped_column(Text, primary_key=True)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    # Kurzfassung für die Anzeige — OHNE Zugangsdaten (siehe CalendarSourceError).
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    changed: Mapped[int] = mapped_column(nullable=False, server_default=text("0"))
    conflicts: Mapped[int] = mapped_column(nullable=False, server_default=text("0"))
    shifts: Mapped[int] = mapped_column(nullable=False, server_default=text("0"))
    # Gruppen mit vorläufigem Halbjahr, die der Stundenplan nicht mehr trägt (Alembic 0118, BT):
    # `[{group_id, halbjahr, stunden, ab}]` aus dem letzten Abgleich. Jeder Lauf ersetzt die Liste.
    neu_erzeugen: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'")
    )
    # Eigene Gruppen, die der Stundenplan nach dem Halbjahreswechsel nicht mehr nennt (BT):
    # `[group_id, …]` — der Vorschlag, sie zum Halbjahr zu beenden.
    beenden_vorschlag: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'")
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('ok','kein_kuerzel','quelle_fehlt','nicht_erreichbar',"
            "'anmeldung_fehlgeschlagen','fehler')",
            name="check_css_status",
        ),
    )


# 23a. calendar_group_mapping — gespeicherte Zuordnung Stundenplan-Lerngruppe → Unterrichtsgruppe
# (Päckchen F, Schritt 3; Alembic 0127)
class CalendarGroupMapping(Base):
    """Eine bestätigte Zuordnung, je Lehrkraft und Lerngruppen-Kennung.

    Gilt nur für das Pseudonym, das sie angelegt hat. Die Zuordnung wird nicht gegen den
    Stundenplan geprüft, sobald sie steht — die Lehrkraft hat sie bestätigt. Ob die Gruppe
    noch der Lehrkraft gehört, prüft der Abgleich bei jedem Lauf (`match_groups`).
    """

    __tablename__ = "calendar_group_mapping"

    id: Mapped[int] = mapped_column(primary_key=True)
    pseudonym: Mapped[str] = mapped_column(Text, nullable=False)
    lerngruppen_kennung: Mapped[str] = mapped_column(Text, nullable=False)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), nullable=False
    )
    erstellt_am: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "pseudonym", "lerngruppen_kennung", name="uq_calendar_group_mapping"
        ),
        Index("idx_calendar_group_mapping_group", "group_id"),
    )


# 24. personal_access_tokens — Zugang für Clients außerhalb des Browsers
class PersonalAccessToken(Base):
    """Ein persönliches Zugangstoken, z. B. für den Unterrichtsplanungs-Sync.

    **Warum nicht das Session-JWT wiederverwenden.** Das Cookie ist an den Browser und
    an einen SSO-Login gebunden; ein Skript kann es weder holen noch erneuern. Ein Token
    ist außerdem *schmaler*: Es trägt Scopes, die eine Session nicht kennt, und lässt
    sich einzeln widerrufen, ohne jemanden auszuloggen.

    **Rollen stehen absichtlich nicht hier.** Sie kommen bei jeder Anfrage frisch aus
    `pseudonym_audit` — ein eingefrorener Rollensatz überlebte sonst den Entzug der
    Lehrkraft-Rolle. Aus demselben Grund gilt `revoked_all_before` auch für Token.
    """

    __tablename__ = "personal_access_tokens"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    pseudonym: Mapped[str] = mapped_column(Text, nullable=False)
    # Anzeigename, damit man in der Liste erkennt, welches Gerät man widerruft.
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # SHA-256 des Klartexts. Kein bcrypt/argon2: Das Token ist ein Zufallswert mit 256
    # Bit Entropie, kein Passwort — ein Wörterbuchangriff greift nicht, und der schnelle
    # Hash erlaubt den Abgleich über einen Index statt über einen Tabellendurchlauf.
    # Bei einer OAuth-Verbindung (0.55, AX) leer: Sie hat keinen eigenen Tokentext, ihre Token
    # stehen in `oauth_tokens`. Die Prüfung verlangt Hash oder Client.
    token_hash: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scopes: Mapped[list] = mapped_column(
        PGARRAY(Text), nullable=False, server_default=text("'{}'"), default=list
    )
    # Gesetzt = Verbindung eines KI-Programms per OAuth (0.55, AX, F7): ein Eintrag je Programm
    # im Profil; widerrufen beendet alle seine Token.
    oauth_client_id: Mapped[Optional[str]] = mapped_column(
        Text, ForeignKey("oauth_clients.client_id", ondelete="CASCADE"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    # Pflicht, nicht optional: Ein Token ohne Ablauf ist ein Passwort, das niemand ändert.
    expires_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    last_used_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    # Bestätigte Nutzungsvereinbarung bei Freigabe der Unterrichtsplanung (0.75, BC, F4; 0117):
    # Fassung = Stand des Site-Texts `nutzungsvereinbarung_mcp`.
    nutzungsvereinbarung_fassung: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    nutzungsvereinbarung_am: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)

    # Namen wie in Migration 0061 (seit 0.34 im Modell): `index=True`/`unique=True` an der
    # Spalte erzeugten `ix_…` bzw. eine Unique-Constraint — `alembic check` meldete beides
    # als abweichend. Der Abgleich läuft bei jeder Anfrage über den Hash.
    __table_args__ = (
        Index("uq_personal_access_tokens_hash", "token_hash", unique=True),
        Index("idx_personal_access_tokens_pseudonym", "pseudonym"),
        CheckConstraint("token_hash IS NOT NULL OR oauth_client_id IS NOT NULL",
                        name="ck_personal_access_tokens_hash_oder_client"),
    )


# OAuth für KI-Abos (0.55, Päckchen AX; Migration 0112). Die Endpunkte liefert das SDK `mcp`,
# hier steht nur der Speicher.
class OAuthClient(Base):
    """Ein per Dynamic Client Registration angelegtes Programm (etwa Claude).

    ``client_secret`` im Klartext: Das SDK vergleicht es so, und bei offener Registrierung
    schützt es wenig — PKCE, Redirect-URIs und die Zustimmung der Lehrkraft sichern den Zugang.
    """

    __tablename__ = "oauth_clients"

    client_id: Mapped[str] = mapped_column(Text, primary_key=True)
    client_secret: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # `OAuthClientInformationFull` ohne Secret: Name, Redirect-URIs, Grant-Typen, Auth-Methode.
    metadaten: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    # Für den Cron, der nie benutzte Registrierungen nach 30 Tagen löscht (F12).
    last_used_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)


class OAuthCode(Base):
    """Ein Autorisierungscode — nur sein SHA-256, einmalig, wenige Minuten gültig."""

    __tablename__ = "oauth_codes"

    code_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    client_id: Mapped[str] = mapped_column(
        Text, ForeignKey("oauth_clients.client_id", ondelete="CASCADE"), nullable=False
    )
    pseudonym: Mapped[str] = mapped_column(Text, nullable=False)
    scopes: Mapped[list] = mapped_column(
        PGARRAY(Text), nullable=False, server_default=text("'{}'"), default=list
    )
    code_challenge: Mapped[str] = mapped_column(Text, nullable=False)
    redirect_uri: Mapped[str] = mapped_column(Text, nullable=False)
    redirect_uri_explizit: Mapped[bool] = mapped_column(Boolean, nullable=False)
    resource: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    # Bis zur Verbindung mitgetragen (0117): bestätigte Nutzungsvereinbarung.
    nutzungsvereinbarung_fassung: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    nutzungsvereinbarung_am: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )


class OAuthToken(Base):
    """Ein ausgestellter Zugriffs- (1 h) oder Refresh-Token (90 Tage, F8) — nur der SHA-256.

    Hängt an seiner Verbindung (`personal_access_tokens` mit `oauth_client_id`); deren Widerruf,
    Ablauf und die frisch gelesenen Rollen gelten für ihn mit. ``rotiert_at``: eingelöster
    Refresh-Token — kommt er noch einmal, ist er gestohlen, und die Verbindung endet.
    """

    __tablename__ = "oauth_tokens"

    id: Mapped[UUIDType] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    art: Mapped[str] = mapped_column(Text, nullable=False)
    verbindung_id: Mapped[UUIDType] = mapped_column(
        ForeignKey("personal_access_tokens.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    rotiert_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (
        Index("uq_oauth_tokens_hash", "token_hash", unique=True),
        Index("idx_oauth_tokens_verbindung", "verbindung_id"),
        CheckConstraint("art IN ('zugriff', 'refresh')", name="ck_oauth_tokens_art"),
    )


# 25. feedback — Rückmeldungen aus der Anwendung heraus (ADR-020)
class Feedback(Base):
    """Eine Meldung: „etwas funktioniert nicht" oder „ich hätte gern …".

    **Warum der Chat als Kopie und nicht als Verweis.** Ein Fremdschlüssel auf
    `conversations.id` zeigte ins Leere, sobald die Konversation nach 90 Tagen oder
    durch die Person selbst verschwindet — und genau dann braucht die Sichtung den
    Inhalt noch. Der Snapshot hängt deshalb an der Frist der Meldung, nicht an der des
    Chats. Diese Verlängerung ist vom Opt-in gedeckt und wird im Formular benannt.

    **Warum `pseudonym` nullable ist.** Die Kontolöschung (ADR-011 §6.2) löscht den
    Eintrag nicht, sie nimmt ihm den Personenbezug: Ein Fehlerbericht bleibt für die
    Sichtung lesbar, „Meine Meldungen" braucht die Person dann nicht mehr. `contact`
    fällt aus demselben Grund mit.

    ⚠️ **Der Textkörper heißt `content`, nicht `text`.** Diese Datei importiert `text`
    aus SQLAlchemy und benutzt es in fast jeder Tabelle für `server_default`; ein
    Attribut dieses Namens verdeckte die Funktion im restlichen Klassenkörper
    (`TypeError: 'MappedColumn' object is not callable`). `content` ist ohnehin der
    Hausname für den Textkörper — `messages`, `context_nodes`, `assistant_documents`.
    """

    __tablename__ = "feedback"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # **Kein Fremdschlüssel auf `pseudonym_audit`.** Keine andere Tabelle im Projekt
    # führt einen; die Kontolöschung räumt jede Pseudonym-Spalte ausdrücklich ab. Ein
    # `ON DELETE SET NULL` erreichte zudem nur diese Spalte — `contact` muss ohnehin von
    # Hand fallen. Zwei halbe Mechanismen nebeneinander verwirren mehr, als sie sichern.
    pseudonym: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Die reale Rolle zum Zeitpunkt der Meldung. Eingefroren, nicht nachgeschlagen: Wer
    # heute Schüler:in ist, meldet als Schüler:in — auch wenn das Konto später wechselt.
    role: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Freiwillige Selbstauskunft, keine Verknüpfung durch das System (ADR-020). Die
    # einzige Spalte im Projekt, die Pseudonym und Klarnamen in einer Zeile tragen kann —
    # deshalb die eigene, kürzere Frist: genullt beim Abschluss der Meldung.
    contact: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    app_version: Mapped[str] = mapped_column(Text, nullable=False)
    route: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Ohne FK: Ein Assistent kann gelöscht werden, die Meldung über ihn bleibt gültig.
    assistant_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    viewport: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Modell der letzten Antwort im Chat, aus dem gemeldet wurde (0.28.1): Alias und
    # Anbietermodell dahinter. Vom Server aus der eigenen Konversation gelesen, nicht vom
    # Client behauptet; ohne Einwilligung, weil weder Inhalt noch Personenbezug.
    model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    provider_model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Aus der Vorschau gemeldet (0.29, ADR-020 `feedback.preview`).
    preview: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"), default=False)
    conversation_snapshot: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'open'"), default="open"
    )
    admin_reply: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_in_version: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    issue_ref: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    # Ab hier läuft die 180-Tage-Frist des Löschlaufs, und daran hängt die Spam-Sperre.
    # Nullable: Eine Meldung, die niemand angefasst hat, hat keinen Wechsel erlebt.
    status_changed_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    # Als „bekanntes Problem“ gezeigt (0.31, Päckchen T): öffentlich ist nur dieser Titel, den
    # der Admin formuliert — nie `content`. Zielgruppe `all` oder `teacher`, leer = nicht
    # öffentlich (Plan F1; ersetzt `visible_to_all` aus ADR-020).
    public_title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    public_audience: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "category IN ('bug', 'suggestion', 'other')", name="ck_feedback_category"
        ),
        CheckConstraint(
            "public_audience IS NULL OR public_audience IN ('all', 'teacher')",
            name="ck_feedback_public_audience",
        ),
        CheckConstraint(
            "public_audience IS NULL OR public_title IS NOT NULL",
            name="ck_feedback_public_title",
        ),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'done', 'declined', 'spam')",
            name="ck_feedback_status",
        ),
        # Ohne Richtungsangabe: Ein btree liest rückwärts genauso schnell, und keine
        # andere Tabelle im Projekt schreibt eine Sortierrichtung in einen Index.
        Index("idx_feedback_pseudonym_created", "pseudonym", "created_at"),
        Index("idx_feedback_status_created", "status", "created_at"),
    )


# 26. parked_lesson_content — Planungsinhalt ohne Termin (Jahresplanung/Stundenplanwechsel)
class ParkedLessonContent(Base):
    """Was beim Umhängen der Jahresplanung übrig bleibt.

    Ändert sich das Wochenmuster, wandert die Planung nach Reihenfolge auf die neuen
    Termine. Gibt es weniger Termine als Inhalte, bleibt etwas übrig — und das wird
    **geparkt, nicht verworfen**. Zurück kommt es auf zwei Wegen: umplanen (auf einen
    freien Termin ziehen) oder kürzen (Phasen in andere Stunden übernehmen).

    **Einen Eintrag zu verwerfen löscht den Stundenentwurf nicht.** Es nimmt nur die
    Zusage zurück, dass er in diesen Jahresplan gehört; der Knoten bleibt im
    Wissensgraphen.

    ⚠️ **Leere Einträge soll es nicht geben** — geparkt wird nur, was Inhalt trägt. Das
    steht bewusst **nicht** als CHECK in der Datenbank: `ue_node_id` wird beim Löschen
    des Knotens genullt, und eine Bedingung darüber ließe genau diese Löschung
    scheitern. Die Zusage hält der Dienst (`app/planning/umhaengen.py`).
    """

    __tablename__ = "parked_lesson_content"

    id: Mapped[UUIDType] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), nullable=False
    )
    halbjahr: Mapped[int] = mapped_column(nullable=False)
    # Sortierschlüssel und Auskunft zugleich: „war für den 12.03. geplant".
    herkunft_datum: Mapped[date] = mapped_column(nullable=False)
    ue_node_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="SET NULL"), nullable=True
    )
    # CASCADE, nicht SET NULL: Der Eintrag ist die Zusage, dass **dieser** Entwurf in den
    # Jahresplan gehört — ohne Entwurf gibt es nichts zuzusagen.
    stunde_node_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), nullable=True
    )
    thema: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint("halbjahr IN (1, 2)", name="check_plc_halbjahr"),
        Index(
            "idx_parked_group_halbjahr", "group_id", "halbjahr", "herkunft_datum"
        ),
    )



# 27. vorab_statistik — Zähler der Vorab-Suche, ohne Personenbezug (0.16, ADR-011 Teil 6.3)
class VorabStatistik(Base):
    """Wie oft die Vorab-Suche einen Baustein vorlegte — und ob ein Angebot nachgeschlagen wurde.

    **Zwei Zeilenarten in einer Tabelle**, unterschieden an ``node_id`` und ``stufe``:

    - *Knotenzeile* (beide gesetzt): ``vorgelegt`` und — nur bei ``stufe = 'angebot'`` —
      ``im_werkzeugergebnis``: Der angebotene Knoten stand im Werkzeugergebnis derselben
      Antwort. Das ist „nachgeschlagen", nicht „gezielt geholt": Eine Suche nach etwas
      anderem kann ihn ebenso mitbringen.
    - *Wochenzeile* (beide leer): die Nenner, die Knotenzeilen nicht liefern — eine Nachricht
      bietet bis zu fünf Knoten an. Die Zähler zählen **Nachrichten**.

    In Zeilen der anderen Art bleiben die fremden Zähler 0.

    ⚠️ **Der Schlüssel braucht ``NULLS NOT DISTINCT``.** Fach, Knoten und Stufe dürfen leer
    sein; ohne die Klausel gälten zwei leere Werte als verschieden, und jedes
    ``INSERT … ON CONFLICT`` legte für den Chat ohne Fach eine neue Zeile an, statt zu zählen.

    **Kein Pseudonym, kein Bezug zu Konversation oder Nachricht** — nur Zählerstände. Deshalb
    keine automatische Löschung; Zeilen eines gelöschten Knotens oder Fachs folgen ihm.
    """

    __tablename__ = "vorab_statistik"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    #: Montag der ISO-Kalenderwoche, Ortszeit der Schule.
    woche: Mapped[date] = mapped_column(nullable=False)
    node_id: Mapped[Optional[UUIDType]] = mapped_column(
        ForeignKey("context_nodes.id", ondelete="CASCADE"), nullable=True
    )
    stufe: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: Warum der Knoten in seiner Stufe stand (0.20, Alembic 0089): leer = Name oder Distanz,
    #: ``gruppe`` = sicher, weil die Unterrichtsgruppe ihn eingeführt hat, ``block`` = Titel in
    #: der Block-Zeile „bereits eingeführt". Nur an Knotenzeilen; gehört zum Schlüssel.
    grund: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: Fach des Chats (Unterrichtsgruppe, sonst Fachzuordnung) — nicht das Fach des Knotens.
    subject_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), nullable=True
    )
    #: Modell-Alias der Antwort (`chat-standard` …), nicht das Anbietermodell.
    modell: Mapped[str] = mapped_column(Text, nullable=False)

    vorgelegt: Mapped[int] = mapped_column(nullable=False, server_default="0")
    im_werkzeugergebnis: Mapped[int] = mapped_column(nullable=False, server_default="0")
    nachrichten: Mapped[int] = mapped_column(nullable=False, server_default="0")
    mit_sicher: Mapped[int] = mapped_column(nullable=False, server_default="0")
    mit_angebot: Mapped[int] = mapped_column(nullable=False, server_default="0")
    angebot_nachgeschlagen: Mapped[int] = mapped_column(nullable=False, server_default="0")
    suchen_ohne_angebot: Mapped[int] = mapped_column(nullable=False, server_default="0")
    #: Wie ``mit_angebot`` / ``angebot_nachgeschlagen``, nur Nachrichten **ohne** sicheren
    #: Treffer. Daneben liegt ein Angebot fast nie nachgeschlagen (3b-Lauf 14.10.2026: 0/36,
    #: ohne 8/13) — über alles gerechnet läse sich die Quote zu niedrig.
    angebot_ohne_sicher: Mapped[int] = mapped_column(nullable=False, server_default="0")
    angebot_ohne_sicher_nachgeschlagen: Mapped[int] = mapped_column(
        nullable=False, server_default="0"
    )

    __table_args__ = (
        UniqueConstraint(
            "woche", "node_id", "stufe", "grund", "subject_id", "modell",
            name="uq_vorab_statistik_schluessel", postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(
            "grund IS NULL OR (grund IN ('gruppe', 'block') AND node_id IS NOT NULL)",
            name="check_vorab_statistik_grund",
        ),
        CheckConstraint("stufe IN ('sicher', 'angebot')", name="check_vorab_statistik_stufe"),
        CheckConstraint(
            "(node_id IS NULL) = (stufe IS NULL)", name="check_vorab_statistik_zeilenart"
        ),
        # Für die Kaskade beim Löschen eines Knotens — sonst ein Durchlauf je Löschung.
        Index("idx_vorab_statistik_node", "node_id"),
    )


# 28. message_ratings — Daumen hoch/runter an einer Antwort (0.31, Päckchen T, ADR-020)
class MessageRating(Base):
    """Die Bewertung einer Modellantwort durch die Person, der der Chat gehört.

    **Kein Pseudonym.** Wem die Bewertung gehört, folgt aus Nachricht → Konversation; eine
    eigene Spalte wäre eine weitere, die mit dem Konto gehen muss (Päckchen U). Die Zeile geht
    mit der Nachricht — und damit mit dem Chat und dem Konto.

    ``rolle`` ist die Rolle beim ersten Bewerten und bestimmt, in welche Zeile von
    ``rating_counts`` die Bewertung zählt; Umentscheiden und Zurücknehmen korrigieren dieselbe
    Zeile (Woche aus ``created_at``).
    """

    __tablename__ = "message_ratings"

    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    rolle: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )

    __table_args__ = (
        CheckConstraint("rating IN (-1, 1)", name="ck_message_ratings_rating"),
        CheckConstraint("rolle IN ('student', 'teacher')", name="ck_message_ratings_rolle"),
    )


# 29. rating_counts — Bewertungen als Wochenzähler, ohne Personenbezug (0.31, Plan F5)
class RatingCount(Base):
    """Daumen hoch/runter je Woche, Assistent, Modell und Rolle.

    Gepflegt im selben Vorgang wie ``message_ratings``. Die Zähler **überdauern** das Löschen
    der Chats (93 Tage, Löschwunsch, Kontolöschung) — sonst sähe jede Auswertung höchstens drei
    Monate zurück. Kein Pseudonym, kein Bezug zu Konversation oder Nachricht, die Woche ist die
    feinste Einheit; deshalb keine automatische Löschung. Zeilen eines gelöschten Assistenten
    folgen ihm. ``assistant_id`` leer = Chat ohne Assistent.

    ⚠️ **Der Schlüssel braucht ``NULLS NOT DISTINCT``** — wie bei ``vorab_statistik``: Sonst
    legte jedes ``INSERT … ON CONFLICT`` für den Chat ohne Assistent eine neue Zeile an.
    """

    __tablename__ = "rating_counts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    #: Montag der ISO-Kalenderwoche der ersten Bewertung, Ortszeit der Schule.
    woche: Mapped[date] = mapped_column(nullable=False)
    assistant_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("assistants.id", ondelete="CASCADE"), nullable=True
    )
    #: Modell-Alias der Antwort (`messages.model`), wie in `vorab_statistik`.
    modell: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rolle: Mapped[str] = mapped_column(Text, nullable=False)
    plus: Mapped[int] = mapped_column(nullable=False, server_default="0")
    minus: Mapped[int] = mapped_column(nullable=False, server_default="0")

    __table_args__ = (
        UniqueConstraint(
            "woche", "assistant_id", "modell", "rolle",
            name="uq_rating_counts_schluessel", postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("rolle IN ('student', 'teacher')", name="ck_rating_counts_rolle"),
        CheckConstraint("plus >= 0 AND minus >= 0", name="ck_rating_counts_nicht_negativ"),
        Index("idx_rating_counts_assistant", "assistant_id"),
    )
