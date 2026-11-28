"""Unit-Tests fuer EMBEDDING_ENRICHMENT und Anreicherungslogik."""
import pytest
from datetime import date, datetime
from uuid import UUID, uuid4

from app.context.embedding import (
    EMBEDDING_CONTENT_TYPES,
    _build_embedding_input,
    _build_signature_line,
    _extract_metadata_field,
    braucht_aliase,
    traegt_substanz,
)
from app.context.taxonomy import EMBEDDING_ENRICHMENT, EMBEDDING_CONTENT_TYPES as TAXONOMY_EMBEDDING_CONTENT_TYPES, get_scope_defaults, validate_content_type


# ── Fixture: Mock ContextNode ────────────────────────────────────────────────

class MockContextNode:
    """Minimaler Mock fuer ContextNode mit den benoetigten Attributen."""
    def __init__(self, category=None, content_type=None, content=None, metadata_=None, title=None):
        self.category = category
        self.content_type = content_type
        self.content = content
        self.metadata_ = metadata_ or {}
        self.title = title


@pytest.fixture
def make_node():
    """Fixture zum Erstellen von Mock-Knoten."""
    def _make(category, content_type=None, content="", metadata=None, title="Test"):
        return MockContextNode(
            category=category,
            content_type=content_type,
            content=content,
            metadata_=metadata or {},
            title=title,
        )
    return _make


# ── Embedding-Ableitung aus taxonomy.yaml ───────────────────────────────────

# Die Liste ist eine **Entscheidung**, keine Ableitung — deshalb steht sie hier ausgeschrieben
# und nicht aus `taxonomy.yaml` gelesen. Kriterium und Begründung je Typ: ADR-017, Nachtrag
# 31.08./01.09.2026. Wer einen Typ hinzunimmt, ändert beides.
EXPECTED_EMBEDDING_TYPES = frozenset({
    # Bildungsplan und Struktur (Bestand bis 09/2026)
    'ik_kompetenz', 'pk_kompetenz', 'pk_gruppe', 'leitidee', 'leitperspektive_aspekt',
    'kapitel', 'themengebiet', 'funktion', 'bauteil', 'konvention',
    'operator',
    # LFDB (aus PDF): Themenblock + Kompetenz sind inhaltstragend; Baustein ist Container.
    'lfdb_themenblock', 'lfdb_kompetenz',
    # Leitlinien der Schule (0.50): der Aspekt trägt Text; die Leitlinie ist Behälter.
    'leitbild_aspekt',
    # Nutzererzeugte Inhalte. Ohne sie konnte thematisch nur der Bildungsplan gefunden
    # werden — und jede Gewichtung nach Rolle lief ins Leere, weil die gewichteten Typen
    # in der Ähnlichkeitssuche gar nicht vorkamen.
    'quelltext', 'methodenblatt', 'operatorenblatt', 'praesentation',
    'methode', 'pruefungsanforderung', 'unterrichtsstunde', 'unterrichtseinheit',
    'arbeitsblatt', 'aufgabe', 'klausur', 'code_beispiel', 'lerntext',
    # Fachbegriffe mit Definition. `abstrakt` ist mit AP3 hierin aufgegangen (V5),
    # `aufgabenblatt` in `arbeitsblatt` (V1), `reflexion` in `metadata.reflexion` der
    # Stunde (V3) — deshalb stehen die drei hier nicht mehr.
    'begriff',
    # Stoffsteckbriefe (Paket 9, 26.09.2026): „Was ist das weiße Pulver, das mit
    # Säure schäumt?“ soll den Stoff finden, ohne dass man ihn benennen kann.
    'stoffsteckbrief',
    # Hilfe-Abschnitte (0.69, BI): „Wie stoppe ich eine Antwort?“ fragt, wer die Seite nicht kennt.
    'hilfe_abschnitt',
})

# Typen, deren Embedding-Input ausdrücklich festgelegt ist, statt sich aus `content` plus
# Anreicherung zu ergeben. Nur hier lässt sich etwas gezielt **weglassen**.
EXPECTED_INPUT_KEYS = {
    ('knowledge', 'methode'),
    ('artifact', 'unterrichtsstunde'),
    ('artifact', 'unterrichtseinheit'),
    # Stoffsteckbrief: Alltagsnamen **hinein** („Kochsalz“, „Trockeneis“ —
    # danach fragen Schüler:innen), Eigenschaftstabelle **heraus**.
    ('concept', 'stoffsteckbrief'),
    # Hilfe-Abschnitt: Titel „Seite › Abschnitt“ immer davor, wie in der Messung (BI Schritt 1).
    # Der Standardaufbau ließe ihn weg, wo er im Text schon vorkommt.
    ('document', 'hilfe_abschnitt'),
}

EXPECTED_ENRICHMENT_KEYS = {
    ('concept', 'funktion'),
    ('concept', 'bauteil'),
    ('knowledge', 'ik_kompetenz'),
    ('knowledge', 'pk_kompetenz'),
    ('knowledge', 'kapitel'),
}


class TestEmbeddingDerivation:
    def test_embedding_content_types_exact(self):
        assert TAXONOMY_EMBEDDING_CONTENT_TYPES == EXPECTED_EMBEDDING_TYPES

    def test_embedding_input_nur_wo_beabsichtigt(self):
        """`embedding_input` ersetzt den Standardaufbau und ist damit die einzige Stelle,
        an der etwas aus dem Vektor **herausgehalten** wird. Ein versehentlicher Eintrag
        würde `content` stillschweigend ausschließen."""
        from app.context.taxonomy import EMBEDDING_INPUT

        assert set(EMBEDDING_INPUT) == EXPECTED_INPUT_KEYS

    def test_verlaufsplan_bleibt_draussen(self):
        """⚠️ Das Thema, nicht der Ablauf (ADR-017, Nachtrag 01.09.2026).

        „Einstieg, Erarbeitung, Sicherung" steht in jedem Stundenentwurf und machte alle
        einander ähnlich statt ihrem Gegenstand — dieselbe Falle wie das dominierende
        Wort „Operator" bei den Operator-Knoten.
        """
        from app.context.taxonomy import EMBEDDING_INPUT

        for schluessel in (("artifact", "unterrichtsstunde"), ("artifact", "unterrichtseinheit")):
            quellen = EMBEDDING_INPUT[schluessel]
            assert not any("phasen" in q for q in quellen), quellen
            assert "title" in quellen

    #: Eigenschaften, die in **jedem** Steckbrief stehen und deshalb nicht
    #: unterscheiden: Zahlen mit Einheit. Sie zögen alle Stoffe zueinander.
    MESSWERTE = (
        "schmelztemperatur", "siedetemperatur", "dichte", "molare_masse",
        "loeslichkeit_wasser", "elektrische_leitfaehigkeit", "konzentration",
    )

    def test_messwerte_bleiben_aus_dem_vektor(self):
        """Dieselbe Regel für den Stoffsteckbrief — aber genauer gefasst.

        ⚠️ **Die erste Fassung hielt `eigenschaften` als Ganzes heraus** und war damit
        zu grob. Gemessen am 26.09.2026 (AP7) trägt `eigenschaften.aussehen` sehr wohl:
        „raucht an feuchter Luft“, „silbrig glänzendes Leichtmetall“ — das
        unterscheidet Stoffe und ist das, wonach Schüler:innen fragen. Chlorwasserstoff
        stieg dadurch im Prüfsatz von Rang 9 auf 3.

        Die **Zahlen** bleiben draußen, und dafür steht dieser Wächter: Eine
        Schmelztemperatur hat jeder Stoff, ein „g/mol“ steht in jedem Steckbrief.
        Wer die Tabelle als Ganzes einträgt, macht alle Stoffe einander ähnlich.
        """
        from app.context.taxonomy import EMBEDDING_INPUT

        quellen = EMBEDDING_INPUT[("concept", "stoffsteckbrief")]
        assert "metadata.eigenschaften" not in quellen, (
            "Die Eigenschaftstabelle als Ganzes gehört nicht in den Vektor — "
            f"einzelne Felder daraus schon: {quellen}"
        )
        for feld in self.MESSWERTE:
            assert not any(feld in q for q in quellen), (
                f"`{feld}` ist ein Messwert und steht in jedem Steckbrief: {quellen}"
            )
        # Was drin sein **muss** — sonst ist der Vektor eine Titelsuche.
        assert "metadata.trivialnamen" in quellen
        assert "metadata.eigenschaften.aussehen" in quellen
        assert "title" in quellen and "content" in quellen

    def test_nachweis_bleibt_draussen(self):
        """Gemessen und verworfen (AP7): Er bewegt seinen Zielfall um einen Rang.

        Sein eigener Prüfsatzfall („Womit weist man Chloridionen nach?“) war schon
        ohne ihn grün, und die Notiz dort hatte das vorab zur Bedingung gemacht. Wer
        ihn aufnimmt, tut es also gegen eine Messung — dann bitte mit einer neuen.
        """
        from app.context.taxonomy import EMBEDDING_INPUT

        quellen = EMBEDDING_INPUT[("concept", "stoffsteckbrief")]
        assert not any("nachweis" in q for q in quellen), quellen

    def test_embedding_re_export_matches_taxonomy(self):
        assert EMBEDDING_CONTENT_TYPES == TAXONOMY_EMBEDDING_CONTENT_TYPES

    def test_embedding_enrichment_keys_exact(self):
        assert set(EMBEDDING_ENRICHMENT.keys()) == EXPECTED_ENRICHMENT_KEYS

    def test_consistency_guard_enrichment_implies_embedding(self):
        """Jeder Typ mit embedding_enrichment muss auch embedding: true tragen."""
        for cat, ct_key in EMBEDDING_ENRICHMENT:
            assert ct_key in TAXONOMY_EMBEDDING_CONTENT_TYPES, (
                f"({cat}, {ct_key}) hat embedding_enrichment aber kein embedding: true"
            )

    def test_enrichment_count(self):
        assert len(EMBEDDING_ENRICHMENT) == 5


class TestReflexionImStundenvektor:
    """V3-Folge (AP3): Der Typ `reflexion` ist entfallen, die Notiz lebt an der Stunde.

    ⚠️ **Sie musste in `embedding_input`, nicht in `embedding_enrichment`.** Wo eine
    Input-Liste gesetzt ist — und die Stunde hat eine —, ersetzt sie den Standardaufbau,
    und `EMBEDDING_ENRICHMENT` wird gar nicht erst gelesen (`_build_embedding_input`).
    Ein Eintrag dort wäre wirkungslos gewesen, ohne Fehlermeldung: genau die stumme
    Falle, gegen die dieser Test steht.
    """

    def _stunde(self, make_node, **meta):
        return make_node(
            "artifact", "unterrichtsstunde",
            content="Einstieg, Erarbeitung, Sicherung",
            metadata={"refs": [{"titel": "Kernbausteine benennen"}], **meta},
            title="Bindungsenergie im Atomkern",
        )

    def test_reflexion_landet_im_vektor(self, make_node):
        notiz = "Die Rechnung mit dem Massendefekt hat zu lange gedauert."
        eingabe = _build_embedding_input(self._stunde(make_node, reflexion=notiz), [])
        assert notiz in eingabe

    def test_ohne_reflexion_bleibt_der_input_unveraendert(self, make_node):
        """Der Grund, warum die Migration nur Stunden **mit** Reflexion neu einbettet:
        Bei den übrigen fällt die leere Quelle heraus, der Input ist Zeichen für Zeichen
        derselbe — ein Re-Embedding wäre ein bezahlter Modellaufruf ohne Wirkung."""
        assert _build_embedding_input(self._stunde(make_node), []) == (
            "Bindungsenergie im Atomkern\nKernbausteine benennen"
        )

    def test_verlaufsplan_bleibt_auch_mit_reflexion_draussen(self, make_node):
        eingabe = _build_embedding_input(self._stunde(make_node, reflexion="Notiz"), [])
        assert "Erarbeitung" not in eingabe


# ── Taxonomie-Tests ─────────────────────────────────────────────────────────

class TestTaxonomyThemengebiet:
    def test_themengebiet_valid(self):
        validate_content_type("knowledge", "themengebiet")  # darf nicht werfen

    def test_themengebiet_scope_default(self):
        """Seit AP2 (02.09.2026) pflegt die Fachschaft die Wurzeln, nicht der Admin —
        lesbar bleibt es schulweit (ADR-019 K3)."""
        read, write = get_scope_defaults("themengebiet")
        assert read == "school"
        assert write == "subject"


# ── Embedding Enrichment Config ──────────────────────────────────────────────

class TestEmbeddingEnrichmentConfig:
    def test_contains_expected_entries(self):
        assert ("concept", "bauteil") in EMBEDDING_ENRICHMENT
        assert ("concept", "funktion") in EMBEDDING_ENRICHMENT
        assert ("knowledge", "ik_kompetenz") in EMBEDDING_ENRICHMENT
        assert ("knowledge", "pk_kompetenz") in EMBEDDING_ENRICHMENT

    def test_bauteil_enrichment_field(self):
        fields = EMBEDDING_ENRICHMENT[("concept", "bauteil")]
        assert "metadata.schaltzeichen.beschreibung" in fields

    def test_funktion_enrichment_field(self):
        fields = EMBEDDING_ENRICHMENT[("concept", "funktion")]
        assert "metadata.signatur" in fields

    def test_ik_kompetenz_enrichment_field(self):
        fields = EMBEDDING_ENRICHMENT[("knowledge", "ik_kompetenz")]
        assert "metadata.breadcrumb" in fields


# ── Signature Line ───────────────────────────────────────────────────────────

class TestBuildSignatureLine:
    def test_signature_line_full(self):
        sig = {
            "name": "digitalWrite",
            "sprache": "arduino_cpp",
            "parameter": [
                {"name": "pin", "typ": "int", "beschreibung": "Pin-Nummer"},
                {"name": "value", "typ": "int", "beschreibung": "HIGH oder LOW"},
            ],
            "rueckgabe": {"typ": "void", "beschreibung": ""},
        }
        assert _build_signature_line(sig) == "digitalWrite(pin: int, value: int) -> void"

    def test_signature_line_no_params(self):
        sig = {"name": "millis", "parameter": [], "rueckgabe": {"typ": "unsigned long"}}
        assert _build_signature_line(sig) == "millis() -> unsigned long"

    def test_signature_line_no_return(self):
        sig = {"name": "setup", "parameter": [], "rueckgabe": {}}
        assert _build_signature_line(sig) == "setup()"

    def test_signature_line_empty(self):
        assert _build_signature_line({}) == ""

    def test_signature_line_missing_name(self):
        sig = {"parameter": [{"name": "x", "typ": "int"}]}
        assert _build_signature_line(sig) == ""


# ── Extract Metadata Field ───────────────────────────────────────────────────

class TestExtractMetadataField:
    def test_extract_nested_field(self):
        meta = {"schaltzeichen": {"beschreibung": "Rechteck mit Anschluessen"}}
        result = _extract_metadata_field(meta, "metadata.schaltzeichen.beschreibung")
        assert result == "Rechteck mit Anschluessen"

    def test_extract_top_level_field(self):
        meta = {"beschreibung": "Test"}
        result = _extract_metadata_field(meta, "metadata.beschreibung")
        assert result == "Test"

    def test_extract_missing_field(self):
        assert _extract_metadata_field({}, "metadata.schaltzeichen.beschreibung") == ""

    def test_extract_nested_missing_intermediate(self):
        meta = {"schaltzeichen": {}}
        assert _extract_metadata_field(meta, "metadata.schaltzeichen.beschreibung") == ""

    def test_extract_signatur_field(self):
        meta = {
            "signatur": {
                "name": "func",
                "parameter": [{"name": "a", "typ": "int"}],
                "rueckgabe": {"typ": "bool"},
            }
        }
        result = _extract_metadata_field(meta, "metadata.signatur")
        assert result == "func(a: int) -> bool"


# ── Build Embedding Input ───────────────────────────────────────────────────

class TestBuildEmbeddingInput:
    def test_build_embedding_input_bauteil(self, make_node):
        """Bauteil-Node: schaltzeichen.beschreibung wird vorangestellt."""
        node = make_node(
            category="concept",
            content_type="bauteil",
            content="LED - Leuchtdiode.",
            metadata={"schaltzeichen": {"beschreibung": "Diodensymbol mit Pfeilen"}},
        )
        result = _build_embedding_input(node, [])
        # Der Titel steht vorn, weil er weder im Inhalt noch in der Anreicherung vorkommt;
        # die Anreicherung folgt direkt danach.
        assert result == "Test\nDiodensymbol mit Pfeilen\nLED - Leuchtdiode."

    def test_build_embedding_input_funktion(self, make_node):
        """Funktion-Node: Signaturzeile wird vorangestellt."""
        node = make_node(
            category="concept",
            content_type="funktion",
            content="Setzt einen digitalen Pin auf HIGH oder LOW.",
            metadata={
                "signatur": {
                    "name": "digitalWrite",
                    "parameter": [{"name": "pin", "typ": "int"}, {"name": "value", "typ": "int"}],
                    "rueckgabe": {"typ": "void"},
                }
            },
        )
        result = _build_embedding_input(node, [])
        assert "digitalWrite(pin: int, value: int) -> void" in result
        assert result.startswith("Test\n")  # Titel trägt eigene Information

    def test_build_embedding_input_fallback(self, make_node):
        """Knoten ohne EMBEDDING_ENRICHMENT-Eintrag: Titel + content."""
        node = make_node(category="concept", content_type="abstrakt",
                         content="PWM simuliert analoge Spannung.", metadata={})
        assert _build_embedding_input(node, []) == "Test\nPWM simuliert analoge Spannung."

    def test_build_embedding_input_titel_im_content_nicht_doppelt(self, make_node):
        """Steht der Titel schon im Inhalt, bleibt der Input unveraendert.

        Das ist der Regelfall bei Bildungsplan-Kompetenzen (Titel = Inhalt + Nummer) und
        der Grund, warum die Titel-Aufnahme kein Re-Embedding des Bestands erzwingt.
        """
        node = make_node(category="concept", content_type="abstrakt",
                         content="Ein Test der Signalform.", metadata={})
        assert _build_embedding_input(node, []) == "Ein Test der Signalform."

    def test_build_embedding_input_no_content(self, make_node):
        """Knoten ohne content: der Titel allein — frueher wurde er uebersprungen."""
        node = make_node(category="concept", content_type="abstrakt", content="")
        assert _build_embedding_input(node, []) == "Test"

    def test_build_embedding_input_bp_ik_kompetenz(self, make_node):
        """Bildungsplan IK-Kompetenz: breadcrumb wird vorangestellt."""
        node = make_node(
            category="knowledge",
            content_type="ik_kompetenz",
            content="Die Schuelerinnen und Schueler koennen...",
            metadata={"breadcrumb": ["Gymnasium", "Mathematik", "Klasse 7/8", "Algebra"]},
        )
        result = _build_embedding_input(node, [])
        assert "Gymnasium | Mathematik | Klasse 7/8 | Algebra" in result
        assert "Die Schuelerinnen und Schueler koennen..." in result

    def test_build_embedding_input_operator(self, make_node):
        """Operator: Titel (Verb) + Synonyme werden dem content (Definition) vorangestellt."""
        node = make_node(
            category="knowledge",
            content_type="operator",
            content="Sachverhalte auf Regeln zurueckfuehren",
            metadata={"afb": ["III"]},
            title="begründen",
        )
        result = _build_embedding_input(node, ["begruenden"])
        assert result.startswith("begründen, begruenden")
        assert "Sachverhalte auf Regeln zurueckfuehren" in result

    def test_build_embedding_input_operator_no_aliase(self, make_node):
        """Operator ohne Synonyme: nur der Titel wird vorangestellt."""
        node = make_node(
            category="knowledge",
            content_type="operator",
            content="Elemente ohne Erlaeuterung wiedergeben",
            metadata={"afb": ["I"]},
            title="nennen",
        )
        result = _build_embedding_input(node, [])
        assert result == "nennen\nElemente ohne Erlaeuterung wiedergeben"


class TestAliasQuelle:
    """Die Quelle `aliases` (Migration 0057) — vorher `metadata.aliase`.

    Der Umzug in eine eigene Tabelle darf den **Eingabetext** nicht verändern: Bestehende
    Vektoren wurden aus dem alten Text gebildet und wären mit neuen nicht mehr
    vergleichbar. Das fiele nirgends auf — nur die Treffer würden schlechter.
    """

    def test_mehrere_aliase_werden_mit_pipe_verbunden(self, make_node):
        """`" | "`, nicht `", "` — so verband `_extract_metadata_field` eine Liste.

        Beim Umstellen war `", "` der naheliegende Griff und wäre eine stille
        Entwertung aller Methoden-Vektoren gewesen.
        """
        node = make_node(
            "knowledge", "methode", content="Zuerst allein, dann zu zweit.",
            metadata={}, title="Think-Pair-Share",
        )
        assert _build_embedding_input(node, ["Ich-Du-Wir", "Murmelphase"]) == (
            "Think-Pair-Share\nIch-Du-Wir | Murmelphase\nZuerst allein, dann zu zweit."
        )

    def test_operator_verbindet_mit_komma(self, make_node):
        """Der Operator-Sonderweg baut seine Zeile selbst — dort war es immer `", "`."""
        node = make_node(
            "knowledge", "operator", content="Sachverhalte zurückführen.",
            metadata={"afb": ["III"]}, title="begründen",
        )
        assert _build_embedding_input(node, ["begruenden", "erklären"]).startswith(
            "begründen, begruenden, erklären\n"
        )

    def test_leere_aliase_erzeugen_keine_leerzeile(self, make_node):
        node = make_node(
            "knowledge", "methode", content="Zuerst allein.",
            metadata={}, title="Think-Pair-Share",
        )
        assert _build_embedding_input(node, []) == "Think-Pair-Share\nZuerst allein."


class TestBrauchtAliase:
    """Wer die Aliase gar nicht verwendet, soll sie auch nicht laden."""

    def test_methode_und_operator_brauchen_sie(self, make_node):
        assert braucht_aliase(make_node("knowledge", "methode", title="x"))
        assert braucht_aliase(make_node("knowledge", "operator", title="x"))

    def test_ein_arbeitsblatt_nicht(self, make_node):
        assert not braucht_aliase(make_node("artifact", "arbeitsblatt", title="x"))

    def test_folgt_der_taxonomie_nicht_einer_liste(self, make_node):
        """Ein Typ, der `aliases` in seinen `embedding_input` aufnimmt, ist damit
        versorgt — ohne dass jemand eine zweite Liste im Code nachzieht."""
        from app.context.embedding import EMBEDDING_INPUT

        typen = {
            key for (_cat, key), quellen in EMBEDDING_INPUT.items()
            if any(t.strip() == "aliases" for q in quellen for t in q.split("|"))
        }
        assert "methode" in typen


class TestEmbeddingInputJeTyp:
    """`embedding_input` aus `taxonomy.yaml` — der Weg, etwas gezielt wegzulassen."""

    def test_methode_traegt_titel_aliase_und_content(self, make_node):
        """Beschluss vom 01.09.2026: Methoden sollen über Titel, Aliase **und** Inhalt
        gefunden werden. Der Inhalt fehlt im Dev-Bestand noch — die Reihenfolge steht."""
        node = make_node(
            "knowledge", "methode", content="Zuerst allein, dann zu zweit, dann im Plenum.",
            metadata={}, title="Think-Pair-Share",
        )
        assert _build_embedding_input(node, ["Ich-Du-Wir"]) == (
            "Think-Pair-Share\nIch-Du-Wir\nZuerst allein, dann zu zweit, dann im Plenum."
        )

    def test_ablaufsatz_verdraengt_die_kurzbeschreibung(self, make_node):
        """Der Vektor einer Methode bildet sich aus dem Ablaufsatz, nicht aus allem.

        Gemessen am 04.09.2026: Ein ergaenzter Variantensatz beim Galeriegang („ein
        Gruppenmitglied bleibt stehen und erklaert es den Besuchern") zog den Knoten zu
        den Operatoren *praesentieren*/*demonstrieren* — von Rang 1 auf 7. Was den
        Eintrag fuer Lesende reicher macht, macht seinen Vektor unschaerfer.
        """
        node = make_node(
            "knowledge", "methode",
            content="Die Ergebnisse haengen aus. Als Variante erklaert jemand sie den Besuchern.",
            metadata={"ablauf": "Die Ergebnisse haengen im Raum aus."},
            title="Galeriegang",
        )
        eingabe = _build_embedding_input(node, ["Gallery Walk"])
        assert eingabe == "Galeriegang\nGallery Walk\nDie Ergebnisse haengen im Raum aus."
        assert "Variante" not in eingabe

    def test_ohne_ablaufsatz_zaehlt_die_kurzbeschreibung(self, make_node):
        """Die Ausweichquelle (`metadata.ablauf|content`).

        Ohne sie haette das Nachruesten des Suchfelds jeden Bestandsknoten still
        entwertet: Sein Vektor bestuende ploetzlich nur noch aus Titel und Aliasen.
        """
        node = make_node(
            "knowledge", "methode", content="Zuerst allein, dann zu zweit.",
            metadata={}, title="Think-Pair-Share",
        )
        assert _build_embedding_input(node, ["Ich-Du-Wir"]) == (
            "Think-Pair-Share\nIch-Du-Wir\nZuerst allein, dann zu zweit."
        )

    def test_leerer_ablaufsatz_zaehlt_wie_ein_fehlender(self, make_node):
        """Ein im Editor geleertes Feld ist ein leerer String, kein fehlender Schluessel."""
        node = make_node(
            "knowledge", "methode", content="Zuerst allein, dann zu zweit.",
            metadata={"ablauf": "   "}, title="Think-Pair-Share",
        )
        assert _build_embedding_input(node, []).endswith("Zuerst allein, dann zu zweit.")

    def test_stunde_traegt_kompetenztitel_statt_verlaufsplan(self, make_node):
        node = make_node(
            "artifact", "unterrichtsstunde", content="",
            metadata={
                "refs": [
                    {"node_id": "x", "titel": "Bruchteile von Größen bestimmen", "code": "3.1"},
                    {"node_id": "y", "titel": "Anteile vergleichen", "code": "3.2"},
                ],
                "phasen": [{"name": "Einstieg"}, {"name": "Erarbeitung"}, {"name": "Sicherung"}],
            },
            title="Brüche einführen",
        )
        eingabe = _build_embedding_input(node, [])
        assert eingabe == (
            "Brüche einführen\nBruchteile von Größen bestimmen, Anteile vergleichen"
        )
        for wort in ("Einstieg", "Erarbeitung", "Sicherung"):
            assert wort not in eingabe

    def test_leere_refs_lassen_nur_den_titel(self, make_node):
        node = make_node("artifact", "unterrichtsstunde", metadata={"refs": []},
                         title="Projektauftrag")
        assert _build_embedding_input(node, []) == "Projektauftrag"


class TestBackfillRegel:
    """Kein Vektor, der nur aus dem Titel besteht — aber nur, wo das gemeint ist."""

    def test_stunde_ohne_kompetenzen_wird_vertagt(self, make_node):
        node = make_node("artifact", "unterrichtsstunde", metadata={"refs": []},
                         title="Projektauftrag")
        assert traegt_substanz(node, []) is False

    def test_stunde_mit_kompetenzen_wird_eingebettet(self, make_node):
        node = make_node(
            "artifact", "unterrichtsstunde",
            metadata={"refs": [{"titel": "Anteile vergleichen"}]}, title="Brüche",
        )
        assert traegt_substanz(node, []) is True

    def test_bildungsplan_knoten_bleiben_unberuehrt(self, make_node):
        """⚠️ Der Fall, der die Regel begrenzt: Bei `leitidee`, `pk_gruppe` und `kapitel`
        ist der Titel als alleiniger Input **Absicht** — er benennt das Thema, das im
        Inhalt oft gar nicht vorkommt. Griffe die Regel dort, verlören Tausende
        Bildungsplan-Knoten ihr Embedding."""
        node = make_node("knowledge", "leitidee", content="", title="3.1.2 Malerei")
        assert traegt_substanz(node, []) is True
        assert _build_embedding_input(node, []) == "3.1.2 Malerei"

    def test_methode_ohne_alles_wird_vertagt(self, make_node):
        node = make_node("knowledge", "methode", content="", metadata={},
                         title="Placemat")
        assert traegt_substanz(node, []) is False

    def test_methode_mit_aliasen_genuegt(self, make_node):
        node = make_node("knowledge", "methode", content="",
                         metadata={}, title="Think-Pair-Share")
        assert traegt_substanz(node, ["Ich-Du-Wir"]) is True


class TestStubBekommtKeinenVektor:
    """Ein Stub aus dem Verknüpfen-Dialog bleibt ohne Embedding (UI-Notiz A8).

    ⚠️ Ohne diese Regel greift die Ausnahme in `traegt_substanz` nicht: `begriff` hat
    keinen erklärten `embedding_input`, also läuft er über den Standardaufbau — und der
    hätte aus dem blanken Titel einen Vektor gebildet. Genau die unscharfe Titelsuche im
    Vektorraum, die die Funktion verhindern soll. Im Live-Test am 03.09.2026 zunächst so
    passiert.
    """

    def test_stub_traegt_keine_substanz(self, make_node):
        stub = make_node("concept", "begriff", content="", title="Reduktion",
                         metadata={"unvollstaendig": True})
        assert traegt_substanz(stub, []) is False

    def test_nach_dem_nachtragen_wieder_ja(self, make_node):
        fertig = make_node("concept", "begriff", content="Aufnahme von Elektronen.",
                           title="Reduktion", metadata={})
        assert traegt_substanz(fertig, []) is True
