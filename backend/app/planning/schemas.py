"""Pydantic-Schemas für die Unterrichtsplanungs-API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional  # noqa: F401 — Any used in LessonRead
from uuid import UUID

from pydantic import BaseModel, Field, model_serializer


# ── Wochenmuster ──────────────────────────────────────────────────────────────

class WeekPatternItem(BaseModel):
    weekday: int = Field(..., ge=0, le=4, description="0=Montag, 4=Freitag")
    start_period: int = Field(..., ge=1, description="Schulstunde im Tagesraster (1-basiert)")
    periods: int = Field(1, ge=1, le=2, description="1=Einzelstunde, 2=Doppelstunde")
    # Vorgabe wöchentlich: Bestandsmuster kennen das Feld nicht und sind alle wöchentlich —
    # ein anderer Default änderte stillschweigend den Stundenplan aller Gruppen (UP-8).
    rhythmus: str = Field(
        "woechentlich",
        pattern="^(woechentlich|a_woche|b_woche)$",
        description="14-tägige Termine: a_woche | b_woche",
    )


class WeekPatternSet(BaseModel):
    halbjahr: int = Field(..., ge=1, le=2)
    patterns: list[WeekPatternItem]


class WeekPatternRead(BaseModel):
    id: int
    group_id: int
    halbjahr: int
    weekday: int
    start_period: int
    periods: int
    rhythmus: str = "woechentlich"

    class Config:
        from_attributes = True


# ── Slot ──────────────────────────────────────────────────────────────────────

class SlotGenerateRequest(BaseModel):
    halbjahr: int = Field(..., ge=1, le=2)
    regenerate: bool = False
    # Termine als Annahme kennzeichnen — für das zweite Halbjahr, das zu
    # Schuljahresbeginn aus dem Raster des ersten entsteht (siehe `LessonSlot.vorlaeufig`).
    vorlaeufig: bool = False
    # Nur rechnen, nichts schreiben. Für die Vorschau vor dem Neuaufbau: Wie viele
    # Stunden werden umgehängt, wie viele liegen danach auf dem Parkplatz?
    dry_run: bool = False


class SlotGenStatsRead(BaseModel):
    created: int
    halbjahr: int
    used_hj1_fallback: bool
    # Der Fallback trug ein 14-tägiges Muster ins 2. Halbjahr — die einzige Stelle, an der
    # die A-/B-Phase über den Halbjahreswechsel fortgeschrieben wird.
    fallback_vierzehntaegig: bool = False
    vorlaeufig: bool = False
    # Wie viele vorhandene Slots der Neuaufbau nicht angefasst hat (Quelle oder Handarbeit).
    verschont: int = 0
    # Was das Umhängen ergeben hat (bzw. ergäbe, bei `dry_run`).
    umgehaengt: int = 0
    geparkt: int = 0
    meldungen: list[str] = []


class AbWochenRead(BaseModel):
    """Die Schultage eines Halbjahres, nach A- und B-Woche getrennt.

    Bewusst die **Tage**, nicht die Wochenanfänge: Damit beantwortet ein Filter nach
    Wochentag die Frage „wann findet dieses Muster statt" vollständig — samt der Feiertage,
    die einzelne Termine herausnehmen. Die Oberfläche braucht dafür keinen eigenen
    Schulkalender, und zwei Kalenderrechnungen können nicht auseinanderlaufen.
    """

    halbjahr: int
    a_woche: list[date]
    b_woche: list[date]


class SlotRead(BaseModel):
    id: UUID
    group_id: int
    date: date
    start_period: Optional[int]
    periods: int
    halbjahr: int
    kategorie: str
    ue_node_id: Optional[UUID]
    stunde_node_id: Optional[UUID]
    thema: Optional[str]
    pinned: bool
    anpassung_noetig: bool
    vorlaeufig: bool = False
    geteilt: bool = False  # Hälfte einer geteilten Doppelstunde (0.19)
    note: Optional[str]
    nachbereitet_at: Optional[datetime]
    nachbereitet_auto: bool
    created_at: datetime
    updated_at: datetime
    # Ob der verknüpfte Stundenentwurf schon Phasen hat.
    #
    # ⚠️ **Kein Feld des Slots**, sondern eine Auskunft über den Knoten dahinter
    # (`context_nodes.metadata->'phasen'`) — deshalb setzt `get_overview` es
    # nachträglich und `from_attributes` füllt es nicht. Ohne diese Angabe sieht ein
    # angelegter, aber leerer Entwurf in der Jahresplanung genauso aus wie ein
    # ausgearbeiteter: Thema fett, verlinkt, fertig.
    #
    # `False` heißt „keine Phasen" **oder** „gar kein Entwurf" — welcher von beiden,
    # sagt `stunde_node_id`. Die Unterscheidung trifft das Frontend
    # (`entwurfsStand` in `lib/planner.js`), damit sie an einem Ort steht.
    hat_phasen: bool = False

    class Config:
        from_attributes = True


class SlotUpdate(BaseModel):
    kategorie: Optional[str] = None
    thema: Optional[str] = None
    note: Optional[str] = None
    pinned: Optional[bool] = None
    anpassung_noetig: Optional[bool] = None
    verlegung_geprueft: Optional[bool] = None
    ue_node_id: Optional[UUID] = None
    stunde_node_id: Optional[UUID] = None
    start_period: Optional[int] = None
    periods: Optional[int] = Field(None, ge=1, le=2)
    # Optimistisches Sperren (freiwillig): Steht hier der `updated_at`-Stand, den
    # der Client gelesen hat, und hat sich seither etwas geändert, antwortet der
    # Endpunkt mit 409 statt still zu überschreiben. Weglassen = bisheriges
    # Verhalten; die Oberfläche schickt es nicht.
    expected_updated_at: Optional[datetime] = None


class SlotSwapRequest(BaseModel):
    slot_a_id: UUID
    slot_b_id: UUID


# ── Unterrichtseinheit ────────────────────────────────────────────────────────

class UnitCreate(BaseModel):
    titel: str
    kapitel_node_id: Optional[UUID] = None
    farbe: Optional[int] = Field(None, ge=0, le=7)


class UnitUpdate(BaseModel):
    titel: Optional[str] = None
    kapitel_node_id: Optional[UUID] = None
    farbe: Optional[int] = Field(None, ge=0, le=7)


class UnitRead(BaseModel):
    id: UUID
    title: str
    metadata_: dict = Field(alias="metadata_")
    kapitel_node_id: Optional[UUID] = None
    kapitel_std: Optional[int] = None
    #: Das Kapitel gehört zu einem ersetzten (archivierten) Curriculum — Banner in der Planung (0.45).
    kapitel_archiviert: bool = False
    # Änderungssignal für Clients außerhalb des Browsers (Unterrichtsplanungs-Sync).
    updated_at: datetime

    class Config:
        from_attributes = True
        populate_by_name = True


# ── Curriculum-Kapitel-Auswahl (UE-Picker) ────────────────────────────────────

class CurriculumKapitelOption(BaseModel):
    id: UUID
    titel: str
    std: Optional[int] = None
    reihenfolge: Optional[int] = None
    ues: list[str] = []


class CurriculumOption(BaseModel):
    curriculum_id: UUID
    titel: str
    jahrgangsstufe: Optional[str] = None
    kapitel: list[CurriculumKapitelOption] = []


class GroupCurriculaRead(BaseModel):
    curricula: list[CurriculumOption] = []
    grade: Optional[int] = None
    grade_unbekannt: bool = False
    # ⚠️ **Drei Lagen, nicht eine leere Liste.** „Kein Fach an der Gruppe", „Stufe
    # unbekannt" und „Stufe bekannt, kein Curriculum hinterlegt" sahen bis zum
    # 24.09.2026 gleich aus. Die Oberfläche sagte dreimal „kein Curriculum gefunden"
    # und schickte die Lehrkraft zweimal auf die falsche Suche.
    fach_fehlt: bool = False


# ── Stunden-Knoten ────────────────────────────────────────────────────────────

class LessonCreate(BaseModel):
    titel: str
    slot_id: Optional[UUID] = None


VALID_PRIOS = {"kern", "uebung", "vertiefung"}


class LessonLinkedItem(BaseModel):
    typ: str  # "text" | "node"
    wert: Optional[str] = None
    node_id: Optional[UUID] = None
    titel: Optional[str] = None


class LessonPhaseItem(BaseModel):
    id: Optional[str] = None
    name: str = Field(..., min_length=1, max_length=200)
    # Optional seit 0.13 (P1): Eine Skizze aus dem Vault hat oft noch keine Minuten.
    # `None` heißt „noch nicht festgelegt"; `0` bleibt ungültig — es gibt keine Phase
    # mit null Minuten, nur eine ohne Angabe. Leser behandeln `null` und Fehlen gleich.
    dauer_min: Optional[int] = Field(None, ge=1, le=480)
    beschreibung: Optional[str] = None
    prio: str = Field("kern")
    sozialform: Optional[LessonLinkedItem] = None
    methode: Optional[LessonLinkedItem] = None
    material: list[LessonLinkedItem] = []

    def validate_prio(self) -> None:
        if self.prio not in VALID_PRIOS:
            raise ValueError(f"Ungültige Prio '{self.prio}'; erlaubt: {VALID_PRIOS}")


#: Was als Begriff der Stunde in `refs` stehen darf (`typ: "concept"`, 0.17). Nicht die
#: ganze Kategorie `concept`: Zu ihr gehören auch `bauteil` (läuft aus) und `funktion` — eine
#: Arduino-Funktion ist kein Fachbegriff. Der Stoffsteckbrief gehört dazu: Eine Stunde über
#: Aromaten führt Benzol ein, und das ist ein Steckbrief (Plan „Fachbegriffe der Stunde", F1).
BEGRIFF_TYPEN = ("begriff", "stoffsteckbrief")


class LessonRefItem(BaseModel):
    node_id: UUID
    typ: str  # "ik" | "pk" | "concept" (Knoten aus BEGRIFF_TYPEN)
    code: Optional[str] = None
    titel: Optional[str] = None
    partiell: bool = False
    # Nur bei Begriffen: welche Bausteinart — die Leiste zeigt danach das Symbol (Fachbegriff
    # oder Stoffsteckbrief). Ältere Einträge haben es nicht; dann gilt das Standardsymbol.
    content_type: Optional[str] = None
    # Nur bei Begriffen: die Aliase des Knotens, unter denen die Stunde ihn nennt — „σ-Komplex"
    # und „Arenium-Ion" bei „elektrophile Substitution" (Messung 9: Viele Aliase im Speicher
    # sind Unterbegriffe). Ein Eintrag je Knoten; die Leiste zeigt sie hinter dem Titel.
    aliase: list[str] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def _ohne_leeren_typ(self, handler):
        # Ohne Typ kein Schlüssel: Kompetenzen tragen ihn nie, und ein `"content_type": null`
        # an jedem gespeicherten Eintrag wäre nur Rauschen. Ebenso leere `aliase`.
        daten = handler(self)
        if daten.get("content_type") is None:
            daten.pop("content_type", None)
        if not daten.get("aliase"):
            daten.pop("aliase", None)
        return daten


class LessonUpdate(BaseModel):
    titel: Optional[str] = Field(None, min_length=1, max_length=500)
    stundenziel: Optional[str] = None
    phasen: Optional[list[LessonPhaseItem]] = None
    refs: Optional[list[LessonRefItem]] = None
    refs_dismissed: Optional[list[UUID]] = None
    # „Entfernen“ am Hinweis „Notiz aus der Vorlage“ (0.42, S1). Nur ``True`` wirkt.
    notiz_aus_vorlage_entfernen: bool = False
    # Optimistisches Sperren (freiwillig): Steht hier der `updated_at`-Stand, den
    # der Client gelesen hat, und hat sich seither etwas geändert, antwortet der
    # Endpunkt mit 409 statt still zu überschreiben. Weglassen = bisheriges
    # Verhalten; die Oberfläche schickt es nicht.
    expected_updated_at: Optional[datetime] = None


class LessonSlotContext(BaseModel):
    id: UUID
    date: date
    start_period: Optional[int]
    periods: int
    verfuegbare_min: int
    # Nachbereitung des Termins — der Stundenentwurf zeigt danach „✓ nachbereitet“ statt des Knopfs.
    nachbereitet_at: Optional[datetime] = None
    nachbereitet_auto: bool = False


class LessonUeContext(BaseModel):
    id: UUID
    titel: str
    farbe: int
    #: Kapitel aus einem ersetzten Curriculum (0.45) — Banner im Stundenentwurf.
    kapitel_ersetzt: bool = False


class TerminNachbar(BaseModel):
    """Voriger oder nächster Termin der Gruppe (0.48). Ohne `stunde_node_id`: noch kein Entwurf,
    die Oberfläche legt ihn über `slot_id` an."""
    slot_id: UUID
    datum: date
    start_period: Optional[int]
    kategorie: str
    thema: Optional[str]
    stunde_node_id: Optional[UUID]


class TerminNav(BaseModel):
    vorher: Optional[TerminNachbar] = None
    nachher: Optional[TerminNachbar] = None


class LessonNav(BaseModel):
    prev_node_id: Optional[UUID]
    next_node_id: Optional[UUID]
    position: int
    total: int


class LessonRead(BaseModel):
    id: UUID
    titel: str
    stundenziel: Optional[str]
    phasen: list[Any]
    refs: list[Any]
    refs_dismissed: list[str]
    ue: Optional[LessonUeContext]
    slot: Optional[LessonSlotContext]
    nav: LessonNav
    # Nach Terminen der Gruppe, unabhängig von der Einheit (0.48). `None`: Stunde ohne Termin.
    termine: Optional[TerminNav] = None
    group_id: int
    subject_id: Optional[int]
    grade: Optional[int] = None  # Jahrgang der Gruppe (für editionsbewusste Kompetenz-Auswahl)
    # `False` heißt: gelesen wird über das Eigentum, nicht über die Mitgliedschaft —
    # der Archiv-Fall. Die Oberfläche schaltet dann in den Lesezustand, statt einen
    # Editor anzubieten, dessen Speichern mit 403 endet.
    darf_bearbeiten: bool = True
    # Änderungssignal für Clients außerhalb des Browsers (Unterrichtsplanungs-Sync).
    updated_at: datetime
    # Begriffe aus den Phasentexten (0.18): der abgelegte Vorschlag samt `aktuell` — ohne, was
    # inzwischen eingetragen oder verworfen ist —, oder None (`begriffe.vorschlag_zur_anzeige`).
    begriffe_vorschlag: Optional[dict] = None
    # Ob „Begriffe vorschlagen" geht: Modell konfiguriert, Stunde mit Fach, bearbeitbar.
    begriffe_vorschlagen: bool = False
    # Kopie (0.42): Kennung der Quelle und deren Nachbereitungsnotiz als Hinweis (S1) —
    # `{text, kopie_von, datum}`. Keine Nachbereitung dieser Stunde.
    kopie_von: Optional[str] = None
    notiz_aus_vorlage: Optional[dict] = None
    # Über ein KI-Programm geändert (0.75, BC F3): `{programm, am}`, bis die Lehrkraft speichert.
    geaendert_ueber: Optional[dict] = None
    # Löschen (0.42.4): nur die Eigentümerin, nur änderbar, nicht nachbereitet.
    darf_loeschen: bool = False


# ── Nachbereitung ────────────────────────────────────────────────────────────

class ReviewCreate(BaseModel):
    phasen_status: dict[str, str] = Field(
        default_factory=dict,
        description="phase_id → 'erledigt'|'offen'|'gestrichen'",
    )
    reflexion: Optional[str] = None
    refs_offen: list[UUID] = []


class ReviewResultRead(BaseModel):
    engagements_written: int
    engagements_skipped: int
    refs_offen: list[str]
    open_phases: list[str]


class ReviewStatusItem(BaseModel):
    slot_id: UUID
    date: date
    stunde_node_id: UUID
    titel: Optional[str]
    nachbereitet_auto: bool = False


# ── Bilanz ───────────────────────────────────────────────────────────────────

class UnitBalanceItem(BaseModel):
    ue_node_id: UUID
    titel: str
    soll_std: Optional[int]
    zugewiesen: int
    puffer: int


class BalanceRead(BaseModel):
    items: list[UnitBalanceItem]
    #: Termine (eine Doppelstunde ist ein Termin) — für den Jahresplan-Assistenten.
    total_slots: int
    unzugewiesen: int
    #: Dieselben Zahlen in Stunden (Doppelstunde = 2), wie `zugewiesen` je Einheit — für die
    #: Legende im Planer (Hilfe-Durchsicht D, Fund 08.12.2026: dort stand „Stunden“ über Terminen).
    stunden_gesamt: int = 0
    stunden_unzugewiesen: int = 0


# ── Snapshot ──────────────────────────────────────────────────────────────────

class SnapshotCreate(BaseModel):
    label: Optional[str] = None


class SnapshotRead(BaseModel):
    id: UUID
    group_id: int
    reason: str
    label: Optional[str]
    created_by: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


# ── Overview ──────────────────────────────────────────────────────────────────

class FerienItem(BaseModel):
    name: str
    von: date
    bis: date


class SondertagItem(BaseModel):
    """Feiertag oder unterrichtsfreier Tag (Einzeltag, optional benannt)."""
    name: Optional[str] = None
    datum: date


class OverviewRead(BaseModel):
    slots: list[SlotRead]
    patterns: list[WeekPatternRead]
    units: list[UnitRead]
    balance: BalanceRead
    schuljahr: str
    # Das letzte frühere Schuljahr mit Terminen der Gruppe (Kursstufe, Q) — sonst None.
    vorjahr: Optional[str] = None
    # Das kommende Schuljahr, wenn sein Kalender ab Juni noch fehlt (Q, F8) — sonst None.
    kalender_fehlt: Optional[str] = None
    beginn: date
    ende: date
    halbjahreswechsel: date
    ferien: list[FerienItem] = []
    feiertage: list[SondertagItem] = []
    unterrichtsfreie_tage: list[SondertagItem] = []


# ── Jetzt (Gruppenübersicht, AP5) ─────────────────────────────────────────────

class JetztStunde(BaseModel):
    slot_id: UUID
    datum: date
    thema: Optional[str] = None
    kategorie: str
    hat_entwurf: bool
    nachbereitet: bool
    ist_heute: bool
    stunde_node_id: Optional[UUID] = None
    ue_node_id: Optional[UUID] = None


class JetztEinheit(BaseModel):
    node_id: UUID
    titel: str
    stunden_gesamt: int
    stunden_gehalten: int


class JetztRead(BaseModel):
    """Wo die Gruppe gerade steht — der erste Block der Übersicht.

    `hat_plan` unterscheidet „noch nichts geplant" von „geplant, aber gerade nichts
    anstehend": Ohne die Angabe sähe eine Gruppe ohne Wochenmuster genauso aus wie
    eine am Schuljahresende, und der Weg zur Planung fehlte genau dort, wo er
    gebraucht wird.
    """
    hat_plan: bool
    laufende_einheit: Optional[JetztEinheit] = None
    naechste_einheit: Optional[JetztEinheit] = None
    zuletzt: Optional[JetztStunde] = None
    kommende: list[JetztStunde] = []


# ── Kopieren (0.42, Päckchen AO) ─────────────────────────────────────────────


class StundeKopieren(BaseModel):
    """Ziel einer Stundenkopie: Gruppe und genau eins von Einheit oder neuer Einheit (F6)."""

    gruppe_id: int
    einheit_id: Optional[UUID] = None
    neue_einheit: Optional[str] = Field(None, max_length=500)


class KopieMeldung(BaseModel):
    art: str     # "kompetenz" | "begriff" | "material"
    titel: str
    was: str     # "weggelassen" | "umgestellt"
    grund: str
    phase: Optional[str] = None
    stunde: Optional[str] = None


class StundeKopiertRead(BaseModel):
    id: UUID
    titel: str
    gruppe_id: int
    einheit_id: UUID
    einheit_neu: bool
    meldungen: list[KopieMeldung]


class EinheitKopieren(BaseModel):
    gruppe_id: int


class EinheitKopiertRead(BaseModel):
    id: UUID
    titel: str
    gruppe_id: int
    stunden: int
    meldungen: list[KopieMeldung]
