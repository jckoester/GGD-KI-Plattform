"""Die Werkzeuge des MCP-Servers — nur lesend (0.54, Päckchen AW Schritt 4, F2).

Elf Werkzeuge über dieselben Lesefunktionen wie Oberfläche und Curriculum-Assistent;
gelesen wird mit den Rechten der Person hinter dem Token (`principal`), also wie im Browser:
Entwürfe für Lehrkräfte sichtbar (seit 0.52), private Curricula nur die eigenen.

**Keine Personen in den Ausgaben (F6).** Weder Pseudonyme noch Namen; `_ohne_personen` nimmt
die bekannten Felder heraus, bevor eine Antwort das Haus verlässt. Kennungen von Curricula,
Kapiteln und Bausteinen bleiben — ein Programm braucht sie für Folgeaufrufe.

**Fehler** fürs Programm als `ToolError` mit lesbarer Meldung, nie als Stacktrace.

**Curricula entwerfen (0.56, BA):** `curriculum_yaml` liefert ein Curriculum als YAML (der
Export), `curriculum_yaml_pruefen` prüft einen Entwurf mit derselben Logik wie der Import in der
Oberfläche — der echte Import in einem Savepoint, der **immer** verworfen wird
(`curriculum_yaml.durchlauf(…, speichern=False)`; der Wächter `test_mcp_nur_lesend` hält das
fest). Anlegen tut die Lehrkraft selbst, in der Plattform, nach der Vorschau.

**Jahresverlaufspläne (0.60, BD Teil B Schritt 6):** `verlaufsplaene_finden` und
`verlaufsplan_lesen` — die Pläne der Fachschaften, wie sie Lehrkräfte in der Bibliothek lesen
(auch Entwürfe und frühere Schuljahre), kompakt über `verlaufsplan.kompakt`.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp.auth import principal

LESEND = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                         open_world_hint=False)

#: Felder, die eine Person bezeichnen — fliegen aus jeder Antwort (F6).
PERSONENFELDER = frozenset({
    "owner_pseudonym", "pseudonym", "created_by", "updated_by", "geaendert_von", "autor",
    "author", "von_mir", "sub",
})


def _ohne_personen(wert: Any) -> Any:
    if isinstance(wert, dict):
        return {k: _ohne_personen(v) for k, v in wert.items() if k not in PERSONENFELDER}
    if isinstance(wert, list):
        return [_ohne_personen(v) for v in wert]
    if isinstance(wert, UUID):
        return str(wert)
    return wert


def _uuid(roh: str, was: str) -> UUID:
    try:
        return UUID(str(roh).strip())
    except ValueError:
        raise ToolError(f"Ungültige Kennung für {was}: „{roh}“.") from None


# ── Die Lesefunktionen `lies_…(db, user, …)` — ohne MCP, einzeln testbar ───────


async def lies_leitlinien(db: AsyncSession, user) -> dict:
    from app.context.leitlinien import alle_leitlinien

    return {"leitlinien": [
        {"kuerzel": l.kuerzel, "titel": l.titel,
         "aspekte": [{"kuerzel": a.kuerzel, "titel": a.titel} for a in l.aspekte]}
        for l in await alle_leitlinien(db)],
        "hinweis": "Wo eine Leitlinie im Unterricht vorkommt: leitlinie_uebersicht mit ihrem Kürzel."}


async def lies_leitperspektiven(db: AsyncSession, user, kuerzel: str | None) -> dict:
    from app.context.curriculum_assistent import leitperspektiven_lesen as lesen

    aus = await lesen(db, kuerzel)
    aus["hinweis"] = ("Wo eine Leitperspektive im Unterricht vorkommt: leitlinie_uebersicht mit "
                      "ihrem Kürzel (etwa BNE oder LFDB).")
    return aus


async def _leitlinie_oder_leitperspektive(db: AsyncSession, kuerzel: str) -> UUID:
    """Kürzel einer Leitlinie der Schule oder einer Leitperspektive → Knoten-ID."""
    from app.context.leitlinien import alle_leitlinien
    from app.context.service import leitperspektive_code, normalize_lp_code
    from app.db.models import ContextNode

    k = kuerzel.strip()
    for l in await alle_leitlinien(db):
        if l.kuerzel.casefold() == k.casefold():
            return l.id
    code = normalize_lp_code(k)
    for knoten in (await db.execute(sa.select(ContextNode).where(
            ContextNode.content_type == "leitperspektive", ContextNode.status == "active"))).scalars():
        if leitperspektive_code(knoten.metadata_) == code:
            return knoten.id
    raise ToolError(f"Keine Leitlinie und keine Leitperspektive mit dem Kürzel „{kuerzel}“. "
                    "Die Kürzel nennen leitlinien und leitperspektiven.")


async def lies_uebersicht(db: AsyncSession, user, kuerzel: str, nur_veroeffentlicht: bool) -> dict:
    from app.context.leitlinien_uebersicht import leitlinien_uebersicht

    aus = await leitlinien_uebersicht(db, await _leitlinie_oder_leitperspektive(db, kuerzel), user,
                                      nur_veroeffentlicht=nur_veroeffentlicht)
    faecher = {str(f["id"]): f["name"] for f in aus.pop("alle_faecher")}
    for a in aus["aspekte"]:  # Fach-ID → Fachname, damit das Programm nicht nachschlagen muss
        a["je_fach"] = {faecher.get(i, i): n for i, n in a["je_fach"].items()}
    aus["faecher_ohne_fundstelle"] = [n for i, n in faecher.items()
                                     if n not in {f["name"] for f in aus["faecher"]}]
    aus["faecher"] = [f["name"] for f in aus["faecher"]]
    return aus


async def lies_curricula(db: AsyncSession, user, fach: str | None, jahrgangsstufe: str | None) -> dict:
    from app.auth.vorschau import eigenes_zaehlt
    from app.context.curriculum_entwurf import ENTWURF, darf_entwurf_lesen
    from app.context.grades import parse_grade_band
    from app.db.models import ContextNode, Subject

    status = ["active", ENTWURF] if darf_entwurf_lesen(user) else ["active"]
    abfrage = (
        sa.select(ContextNode, Subject.name).outerjoin(Subject, Subject.id == ContextNode.subject_id)
        .where(ContextNode.content_type == "curriculum", ContextNode.status.in_(status),
               sa.or_(ContextNode.read_scope.in_(["global", "school", "subject"]),
                      sa.and_(sa.literal(eigenes_zaehlt(user.sub)), ContextNode.owner_pseudonym == user.sub)))
        .order_by(Subject.sort_order, Subject.name, ContextNode.min_grade, ContextNode.title))
    if f := (fach or "").strip():
        # Erst genau, dann als Teil (0.60): „M“ traf sonst auch Musik, Chemie und Informatik
        abfrage = abfrage.where(Subject.id.in_(await _faecher(db, f)))
    if j := (jahrgangsstufe or "").strip():
        lo, hi = parse_grade_band(j)
        if lo is None:
            raise ToolError(f"Unbekannte Jahrgangsstufe „{jahrgangsstufe}“ — etwa '7' oder '7/8'.")
        abfrage = abfrage.where(sa.or_(ContextNode.max_grade.is_(None), ContextNode.max_grade >= lo),
                                sa.or_(ContextNode.min_grade.is_(None), ContextNode.min_grade <= (hi or lo)))
    zeilen = (await db.execute(abfrage)).all()
    return {"curricula": [{
        "curriculum_id": str(c.id), "titel": c.title, "fach": name,
        "jahrgangsstufe": (c.metadata_ or {}).get("jahrgangsstufe"),
        "bp_version": (c.metadata_ or {}).get("bp_version") or c.bp_version,
        "status": "entwurf" if c.status == ENTWURF else "veröffentlicht",
        **({"ersetzt_curriculum_id": (c.metadata_ or {})["kopie_von"]}
           if c.status == ENTWURF and (c.metadata_ or {}).get("kopie_von") else {}),
    } for c, name in zeilen],
        "hinweis": "Ein Entwurf mit ersetzt_curriculum_id soll das veröffentlichte Curriculum ablösen."}


async def _curriculum_fuer_werkzeug(db: AsyncSession, user, curriculum_id: str):
    from app.context.router import _lesbares_curriculum

    try:
        return await _lesbares_curriculum(db, _uuid(curriculum_id, "das Curriculum"), user)
    except HTTPException as e:
        raise ToolError(e.detail if isinstance(e.detail, str) else "Kein Zugriff auf dieses Curriculum.") from None


async def lies_curriculum(db: AsyncSession, user, curriculum_id: str) -> dict:
    from app.context.curriculum_assistent import entwurf_lesen

    from app.context.querverweise import ik_ids_im_baum, quellen_des_eintrags, querverweise, verweise_kompakt
    from app.context.service import load_curriculum_tree

    cur = await _curriculum_fuer_werkzeug(db, user, curriculum_id)
    aus = await entwurf_lesen(db, user, cur)
    aus["status"] = "entwurf" if aus.get("status") == "draft" else "veröffentlicht"
    # Querverweise des Bildungsplans in andere Fächer (AY Teil 1, F7) — nur hier, nicht im
    # Curriculum-Assistenten: Dort wären sie eine neue Bedingung für den gemessenen Prompt.
    tree = await load_curriculum_tree(db, cur.id)
    nr_je_id = {kennung: nr
                for kap in tree.get("kapitel") or [] for ls in kap.get("lernsequenzen") or []
                for e in (ls.get("metadata") or {}).get("eintraege") or []
                for kennung, nr in quellen_des_eintrags(e)}      # mit ganzen Bereichen (0.74)
    qv = await querverweise(db, ik_ids_im_baum(tree), user)
    if qv:
        aus["querverweise"] = [{"ik": nr_je_id.get(kid), "verweise": verweise_kompakt(liste)}
                               for kid, liste in qv.items()]
    # Absprachen mit anderen Fächern (seit 0.63) stehen seit 0.65 je Kapitel (`absprachen`) und als
    # `absprachen_an_das_fach` schon in `entwurf_lesen`.
    return aus


async def lies_abdeckung(db: AsyncSession, user, curriculum_id: str) -> dict:
    from app.context.curriculum_assistent import abdeckung_kompakt

    return await abdeckung_kompakt(db, await _curriculum_fuer_werkzeug(db, user, curriculum_id))


async def lies_verlaufsplaene(db: AsyncSession, user, fach: str | None, jahrgangsstufe: str | None,
                              schuljahr: str | None) -> dict:
    from app.context import verlaufsplan as vp
    from app.context.grades import parse_grade_band
    from app.db.models import ContextNode, Subject

    _nur_lehrkraefte(user)
    abfrage = (sa.select(ContextNode, Subject).join(Subject, Subject.id == ContextNode.subject_id)
               .where(ContextNode.content_type == vp.TYP, ContextNode.status.in_(vp.LESBAR))
               .order_by(Subject.sort_order, Subject.name, ContextNode.min_grade,
                         ContextNode.metadata_["schuljahr"].as_string().desc()))
    if f := (fach or "").strip():
        abfrage = abfrage.where(Subject.id.in_(await _faecher(db, f)))
    if j := (jahrgangsstufe or "").strip():
        lo, hi = parse_grade_band(j)
        if lo is None:
            raise ToolError(f"Unbekannte Jahrgangsstufe „{jahrgangsstufe}“ — etwa '7' oder '7/8'.")
        abfrage = abfrage.where(ContextNode.min_grade >= lo, ContextNode.min_grade <= (hi or lo))
    if sj := (schuljahr or "").strip():
        abfrage = abfrage.where(ContextNode.metadata_["schuljahr"].as_string() == sj)
    zeilen = (await db.execute(abfrage)).all()
    return {"verlaufsplaene": [{
        "verlaufsplan_id": str(p.id), "titel": k["titel"], "fach": k["fach"], "stufe": k["stufe"],
        "schuljahr": k["schuljahr"], "status": "entwurf" if p.status == "draft" else "beschlossen",
        "variante": k["variante"], "standard": k["standard"],
        "beschlossen_am": k["beschlossen_am"], "wochen": k["wochen"],
        "planungsart": "sequenzgenau" if k["planungsart"] == vp.SEQUENZ else "kapitelgenau",
        "archiviert": k["archiviert"],
    } for p, fachzeile in zeilen for k in [vp.kurz(p, fachzeile)]],
        "laufendes_schuljahr": vp.aktuelles_schuljahr()}


async def _faecher(db: AsyncSession, f: str) -> list[int]:
    """Fächer zu einer Angabe: erst genau (Name, Slug, Kürzel), nur ohne Treffer als Teil des Namens
    oder Slugs — sonst träfe das Kürzel „M“ auch Musik und Chemie (wie `lies_kompetenzen`)."""
    from app.db.models import Subject

    genau = (await db.execute(sa.select(Subject.id).where(sa.or_(
        Subject.name.ilike(f), Subject.slug.ilike(f), Subject.fach_code.ilike(f))))).scalars().all()
    if genau:
        return list(genau)
    muster = f"%{f}%"
    return list((await db.execute(sa.select(Subject.id).where(sa.or_(
        Subject.name.ilike(muster), Subject.slug.ilike(muster))))).scalars().all())


async def lies_verlaufsplan(db: AsyncSession, user, verlaufsplan_id: str) -> dict:
    from app.context import verlaufsplan as vp

    _nur_lehrkraefte(user)
    plan = await vp.lade(db, _uuid(verlaufsplan_id, "den Jahresverlaufsplan"))
    if plan is None:
        raise ToolError("Diesen Jahresverlaufsplan gibt es nicht.")
    voll = await vp.voll(db, plan, user)
    titel_alt, kapitel_alt = await vp.alte_titel(db, voll)
    return vp.kompakt(voll, titel_alt=titel_alt, kapitel_alt=kapitel_alt)


def _nur_lehrkraefte(user) -> None:
    """Pläne lesen Lehrkräfte und Admins (wie `/context/verlaufsplaene`). Zugangstoken gibt es nur
    für sie (`tokens.ERLAUBTE_ROLLEN`); die Prüfung steht trotzdem hier, falls sich das ändert."""
    if not {"teacher", "admin"} & set(user.roles or []):
        raise ToolError("Jahresverlaufspläne lesen nur Lehrkräfte.")


#: Das Format für `curriculum_yaml_pruefen` — kurz, das Programm hat die Vorlage aus `curriculum_yaml`.
YAML_FORMAT = (
    "Oben: schule, fach_code (Kürzel, etwa 'M'), fach, schulart, jahrgangsstufe (etwa '7/8'), bp_version, "
    "bp_id, vorwort, quelle, rahmen, kapitel. quelle: eine Zeile, woraus der Entwurf entstand, wenn er auf "
    "einer Vorlage beruht (etwa 'Beispielcurriculum Physik Gymnasium Klassen 7–8 (ZSL, Fassung V3.0 vom "
    "08.04.2026)'), höchstens 300 Zeichen; Erläuterungen gehören ins vorwort. Kapitel: titel, reihenfolge, std, hinweis, konkretisierung (Liste), "
    "lernsequenzen, absprachen (Liste von {fach_code, kapitel, jahrgangsstufe, art, text}: Absprachen mit "
    "anderen Fächern; art vorher = das Kapitel des anderen Fachs kommt zuerst, gleichzeitig, nachher, "
    "abgestimmt = inhaltlich ohne Zeit; vorher/gleichzeitig/nachher brauchen kapitel, abgestimmt braucht "
    "text; kapitel = Titel eines Kapitels im Curriculum des anderen Fachs). Lernsequenz: bp_titel, bp_leitidee, reihenfolge, std, eintraege. Eintrag: ik (Liste "
    "von {nr, partiell}), pk (Liste von {id}), bereiche (ganze Kompetenzbereiche statt einzelner Kompetenzen: "
    "Liste von {nr, art}, art ik = BP-Kapitel wie 3.2.1.1, pk = PK-Gruppe wie 2.1, Nummer ohne Klammer, nicht "
    "auffächern; nur wenn wirklich der ganze Bereich gemeint ist; die Nummern nennt bildungsplan_kompetenzen), konkretisierung, hinweise, material, begriffe, fachmethoden. "
    "Verweise in hinweise: @[Text](lp:BNE), @[Text](lb:<Kürzel der Leitlinie>), @[Text](lba:<Kürzel des "
    "Aspekts>), #[Text](ik:<Fachkürzel>:<Nr>) für eine Kompetenz oder einen ganzen Bereich eines anderen "
    "Fachs (Bereich ohne Klammer, etwa #[Biologie 3.2.3](ik:BIO:3.2.3)); bereiche am Eintrag gilt nur für das "
    "eigene Fach. Keine YAML-Anker (&, *)."
)


async def lies_curriculum_yaml(db: AsyncSession, user, curriculum_id: str) -> dict:
    import yaml

    from app.context.curriculum_export import build_curriculum_export_dict
    from app.context.service import load_curriculum_tree

    node = await _curriculum_fuer_werkzeug(db, user, curriculum_id)
    daten = await build_curriculum_export_dict(db, await load_curriculum_tree(db, node.id))
    return {"yaml": yaml.safe_dump(daten, allow_unicode=True, sort_keys=False),
            "hinweis": "Vorlage für einen Entwurf. Geändertes YAML mit curriculum_yaml_pruefen prüfen; "
                       "importieren kann es die Lehrkraft in der Plattform (Curricula des Fachs → "
                       "„Aus YAML importieren“). Es entsteht immer ein Entwurf. Ein ganzer "
                       "Kompetenzbereich statt einzelner Kompetenzen gehört an den Eintrag unter "
                       "bereiche: [{nr: '3.2.1.1', art: ik}] (BP-Kapitel) bzw. [{nr: '2.1', art: pk}] "
                       "(PK-Gruppe), auch wenn die Vorlage das Feld noch nicht zeigt."}


async def lies_yaml_pruefung(db: AsyncSession, user, text: str, ersetzen: str | None) -> dict:
    from app.context.curriculum_yaml import KeinRecht, durchlauf

    ziel = _uuid(ersetzen, "das zu ersetzende Curriculum") if ersetzen else None
    try:
        # Nur lesend: Der Import läuft im Savepoint und wird verworfen (speichern=False, Wächter).
        aus = await durchlauf(db, text, user, ersetzen=ziel, speichern=False)
    except KeinRecht as e:
        aus = {"ok": False, "fehler": [str(e) + " Die Datei kann eine Lehrkraft dieser Fachschaft importieren."],
               "warnungen": [], "hinweise": []}
    aus["hinweis"] = ("Geprüft, nichts gespeichert. Ohne Fehler kann die Lehrkraft die Datei in der Plattform "
                      "importieren; es entsteht ein Entwurf.")
    return aus


async def lies_kompetenzen(db: AsyncSession, user, fach: str, jahrgangsstufe: str, bp_version: str | None,
                            bereich: str | None, typ: str) -> dict:
    """IK/PK eines Fachs für ein Band — dieselbe Auswahl wie im Curriculum-Assistenten, nur ohne
    Curriculum: ein ungespeicherter Knoten trägt Fach, Fassung und Stufen."""
    from app.context.curriculum_assistent import kompetenzen_lesen as lesen
    from app.context.editions import BP_STATUS_CURRICULUM, KUENFTIG, aktive_bp_version, gilt_ab_schuljahr
    from app.context.grades import parse_grade_band
    from app.db.models import ContextNode, Subject

    f = fach.strip()
    faecher = (await db.execute(sa.select(Subject).where(sa.or_(
        Subject.name.ilike(f), Subject.slug.ilike(f), Subject.fach_code.ilike(f))))).scalars().all() or \
        (await db.execute(sa.select(Subject).where(Subject.name.ilike(f"%{f}%")))).scalars().all()
    if len(faecher) != 1:
        namen = ", ".join(s.name for s in faecher)
        raise ToolError(f"Fach „{fach}“ nicht eindeutig: {namen}." if faecher else f"Fach „{fach}“ unbekannt.")
    s = faecher[0]
    lo, hi = parse_grade_band(jahrgangsstufe)
    if lo is None:
        raise ToolError(f"Unbekannte Jahrgangsstufe „{jahrgangsstufe}“ — etwa '7' oder '7/8'.")
    # Geltende und kommende Fassungen (0.74.1): Eine Fassung, die erst im nächsten Schuljahr in Kraft
    # tritt (`upcoming`), ist für die Planung schon nötig. Ohne Angabe gilt weiter die geltende.
    zeilen = (await db.execute(sa.select(ContextNode.bp_version, ContextNode.status).where(
        ContextNode.subject_id == s.id, ContextNode.content_type == "ik_kompetenz",
        ContextNode.status.in_(BP_STATUS_CURRICULUM), ContextNode.bp_version.isnot(None)).distinct())).all()
    geltend = {v for v, st in zeilen if st == "active"}
    kommend = {v for v, st in zeilen if st == KUENFTIG} - geltend
    fassungen = geltend | kommend
    bp = ((bp_version or "").strip() or aktive_bp_version(lo, geltend) or aktive_bp_version(lo, fassungen)
          or (min(kommend) if kommend else None))
    if not bp or bp not in fassungen:
        raise ToolError(f"Keine Kompetenzen für {s.name} in der Fassung „{bp or '?'}“. "
                        f"Vorhanden: {', '.join(sorted(geltend)) or 'keine'}"
                        + (f"; kommend: {', '.join(sorted(kommend))}" if kommend else "") + ".")
    band = ContextNode(subject_id=s.id, min_grade=lo, max_grade=hi or lo, bp_version=bp,
                       metadata_={"fach": s.name, "bp_version": bp, "jahrgangsstufe": jahrgangsstufe.strip()})
    aus = await lesen(db, band, bereich, "pk" if typ == "pk" else "ik")
    aus["fassungen"] = sorted(fassungen)
    if kommend:
        aus["kommende_fassungen"] = sorted(kommend)
    if bp in kommend:
        ab = gilt_ab_schuljahr(bp, lo, hi or lo)
        aus["fassung_gilt_ab"] = f"{ab}/{str(ab + 1)[-2:]}" if ab else "kommendes Schuljahr"
    await _bereichsnummern(db, band, aus)
    if typ != "pk" and aus.get("bereiche"):
        await _querverweise_an_kompetenzen(db, user, band, aus)
    return aus


async def _bereichsnummern(db: AsyncSession, band, aus: dict) -> None:
    """An jeden Bereich der Antwort seine Nummer (`nr`, 0.74.1) — für `bereiche: [{nr, art}]` im YAML.

    Der Bereich ist der Knoten, unter dem die Kompetenzen hängen (`part_of` zu `leitidee` bzw.
    `pk_gruppe`). Nur hier im MCP-Server, nicht im Curriculum-Assistenten (gemessener Prompt).
    """
    from app.context.curriculum_assistent import _gruppen, kompetenzen_des_bands
    from app.context.service import bereich_nr
    from app.db.models import ContextEdge, ContextNode

    iks, pks = await kompetenzen_des_bands(db, band)
    eltern = dict((await db.execute(
        sa.select(ContextEdge.from_node_id, ContextNode.id)
        .join(ContextNode, ContextNode.id == ContextEdge.to_node_id)
        .where(ContextEdge.relation == "part_of", ContextEdge.from_node_id.in_([k.id for k in iks + pks]),
               ContextNode.content_type.in_(("leitidee", "pk_gruppe"))))).all())
    knoten = {n.id: n for n in (await db.execute(sa.select(ContextNode).where(
        ContextNode.id.in_(set(eltern.values()))))).scalars()} if eltern else {}

    def nummer(ks) -> str | None:
        nrs = {bereich_nr(knoten[eltern[k.id]].metadata_, knoten[eltern[k.id]].title)
               for k in ks if k.id in eltern and eltern[k.id] in knoten}
        nrs.discard("")
        return nrs.pop() if len(nrs) == 1 else None

    je_name = {**{("pk", g): nummer(ks) for g, ks in _gruppen(pks).items()},
               **{("ik", g): nummer(ks) for g, ks in _gruppen(iks).items()}}
    for art in ("ik", "pk"):
        for b in (aus.get(art) or {}).get("bereiche") or []:
            if nr := je_name.get((art, b.get("bereich"))):
                b["nr"] = nr
    art = aus.get("typ", "ik")
    for b in aus.get("bereiche") or []:
        if nr := je_name.get((art, b.get("bereich"))):
            b["nr"] = nr


async def _querverweise_an_kompetenzen(db: AsyncSession, user, band, aus: dict) -> None:
    """An jede gezeigte Kompetenz ihre Querverweise in andere Fächer (AY Teil 1, F7)."""
    from app.context.curriculum_assistent import kompetenzen_des_bands
    from app.context.querverweise import querverweise, verweise_kompakt

    iks, _ = await kompetenzen_des_bands(db, band)
    id_je_nr = {(k.metadata_ or {}).get("kompetenz_nr"): k.id for k in iks}
    gezeigt = [k for b in aus["bereiche"] for k in b.get("kompetenzen") or []]
    qv = await querverweise(db, [id_je_nr[k["nr"]] for k in gezeigt if k.get("nr") in id_je_nr], user)
    for k in gezeigt:
        if liste := qv.get(str(id_je_nr.get(k.get("nr")))):
            k["querverweise"] = verweise_kompakt(liste)


#: Chat-Funktion → Werkzeug dieser Schnittstelle, für Regeln, die eine andere Funktion nennen.
CHAT_ZU_MCP = {"get_lesson_detail": "stunde_lesen", "apply_plan_operations": "plan_umbauen",
               "update_lesson_phases": "stunde_schreiben", "get_lesson_slots": "planung_lesen"}


def regeln_wie_im_chat(funktion: str) -> str:
    """Die Beschreibung der Chat-Funktion selbst — dort stehen Regeln, die nicht an einem Feld hängen
    (etwa Sozialform und Methode aus dem Vokabular). Namen der Chat-Funktionen werden zu Werkzeugen."""
    import app.planning.assistant_tools  # noqa: F401 — registriert die Chat-Funktionen
    from app.chat.tools import TOOL_REGISTRY

    text = TOOL_REGISTRY[funktion].definition["function"]["description"]
    for chat, mcp in CHAT_ZU_MCP.items():
        text = text.replace(chat, mcp)
    return text


def wie_im_chat(funktion: str, feld: str) -> str:
    """Beschreibung eines Felds aus dem Schema der Chat-Funktion (0.75, BC) — eine Quelle für beide
    Wege; bei Listen von Objekten mit deren Aufbau. Auf Modulebene, weil die Annotationen der
    Werkzeuge (`from __future__ import annotations`) in diesem Namensraum ausgewertet werden."""
    import json

    import app.planning.assistant_tools  # noqa: F401 — registriert die Chat-Funktionen
    from app.chat.tools import TOOL_REGISTRY

    p = TOOL_REGISTRY[funktion].definition["function"]["parameters"]["properties"][feld]
    text = p.get("description") or ""
    if p.get("type") == "array" and isinstance(p.get("items"), dict) and p["items"].get("properties"):
        text += " Aufbau je Eintrag: " + json.dumps(p["items"]["properties"], ensure_ascii=False)
    return text


# ── Registrierung ─────────────────────────────────────────────────────────────


def registrieren(server: MCPServer, sitzung: Callable[[], AsyncSession] | None = None) -> None:
    """Registriert alle Werkzeuge; ``sitzung`` ist die Fabrik für Datenbanksitzungen."""
    if sitzung is None:
        from app.db.session import AsyncSessionLocal

        sitzung = AsyncSessionLocal

    async def ausfuehren(lesen, *args) -> dict:
        user = principal()
        async with sitzung() as db:  # ohne commit: Die Sitzung schließt, nichts bleibt
            aus = await lesen(db, user, *args)
        return _ohne_personen(aus)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Die Leitlinien der Schule (etwa Nachhaltigkeitsziele, Weltethos) mit Kürzeln und Aspekten."))
    async def leitlinien() -> dict:
        return await ausfuehren(lies_leitlinien)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Die Leitperspektiven des Bildungsplans Baden-Württemberg (BNE, BTV, PG, BO, MB, VB) und der "
        "Leitfaden Demokratiebildung (LFDB) mit ihren Aspekten bzw. Bausteinen, Themenblöcken und "
        "Kompetenzen."))
    async def leitperspektiven(
        kuerzel: Annotated[str | None, Field(description="Nur diese, etwa 'BNE' oder 'LFDB'; leer = alle.")] = None,
    ) -> dict:
        return await ausfuehren(lies_leitperspektiven, kuerzel)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Wo eine Leitlinie der Schule oder eine Leitperspektive in den Curricula vorkommt: je Aspekt die "
        "Fundstellen (Fach, Klassenstufen, Curriculum, Kapitel, Lernsequenz; Entwürfe gekennzeichnet), "
        "die Zahl je Fach und die Aspekte ohne Fundstelle."))
    async def leitlinie_uebersicht(
        kuerzel: Annotated[str, Field(description="Kürzel der Leitlinie oder Leitperspektive, etwa 'BNE', 'LFDB' oder 'SDG'.")],
        nur_veroeffentlicht: Annotated[bool, Field(description="Nur veröffentlichte Curricula; sonst zählen Entwürfe mit.")] = False,
    ) -> dict:
        return await ausfuehren(lies_uebersicht, kuerzel, nur_veroeffentlicht)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Die Curricula der Schule mit Kennung, Fach, Jahrgangsstufe, Bildungsplan-Fassung und Status "
        "(veröffentlicht oder Entwurf)."))
    async def curricula_finden(
        fach: Annotated[str | None, Field(description="Fachname oder Kürzel; ein Teil genügt.")] = None,
        jahrgangsstufe: Annotated[str | None, Field(description="Stufe oder Band, etwa '7' oder '7/8'.")] = None,
    ) -> dict:
        return await ausfuehren(lies_curricula, fach, jahrgangsstufe)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Ein Curriculum mit Rahmenangaben, Kapiteln, Lernsequenzen und Einträgen: Kompetenzen als Nummern "
        "(ik, ik_teilweise, pk), ganze Bereiche als bereiche, Begriffe, Hinweise mit Verweisen auf Leitperspektiven und Leitlinien als "
        "Kürzel. Die Texte der Kompetenzen liefert bildungsplan_kompetenzen. Unter querverweise: wo der "
        "Bildungsplan an den verknüpften Kompetenzen auf ein anderes Fach verweist (Kompetenz oder Bereich) "
        "und in welchem Curriculum dieses Fach die Stelle behandelt. Je Kapitel unter absprachen: was die "
        "Fachschaft mit anderen Fächern vereinbart hat (eigene und von anderen Fächern eingetragene; art aus "
        "Sicht dieses Kapitels: vorher = das andere Kapitel kommt zuerst), absprachen_an_das_fach ohne Kapitel."))
    async def curriculum_lesen(
        curriculum_id: Annotated[str, Field(description="Kennung aus curricula_finden.")],
    ) -> dict:
        return await ausfuehren(lies_curriculum, curriculum_id)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Abdeckung eines Curriculums: wie viele inhaltsbezogene Kompetenzen des Bands verknüpft, nur "
        "teilweise oder gar nicht sind (fehlende mit Hinweis auf andere Curricula), welche nur über einen "
        "ganzen Bereich genannt sind (nur_ueber_bereich, zählen nicht als verknüpft), ungenutzte "
        "prozessbezogene Kompetenzen und welche Aspekte der Leitlinien vorkommen."))
    async def curriculum_abdeckung(
        curriculum_id: Annotated[str, Field(description="Kennung aus curricula_finden.")],
    ) -> dict:
        return await ausfuehren(lies_abdeckung, curriculum_id)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Ein Curriculum als YAML — die Vorlage, um einen Entwurf zu schreiben (Format der Plattform). "
        "Speichern kann das Programm nichts; die Lehrkraft importiert das YAML selbst."))
    async def curriculum_yaml(
        curriculum_id: Annotated[str, Field(description="Kennung aus curricula_finden.")],
    ) -> dict:
        return await ausfuehren(lies_curriculum_yaml, curriculum_id)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Prüft einen Curriculum-Entwurf als YAML mit derselben Logik wie der Import der Plattform, ohne "
        "zu speichern: Fehler und Warnungen mit Stelle, Gliederung mit Stunden, vorhandene Curricula "
        "gleichen Fachs, Jahrgangs und Fassung. Format: " + YAML_FORMAT))
    async def curriculum_yaml_pruefen(
        yaml: Annotated[str, Field(description="Der YAML-Text, höchstens 200 000 Zeichen.", max_length=200_000)],
        ersetzen: Annotated[str | None, Field(description="Kennung eines veröffentlichten Curriculums aus "
                                                           "'vorhanden', das der Entwurf ersetzen soll.")] = None,
    ) -> dict:
        return await ausfuehren(lies_yaml_pruefung, yaml, ersetzen)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Die Jahresverlaufspläne der Fachschaften: je Fach, Klassenstufe und Schuljahr höchstens einer, mit "
        "Kennung, Status (beschlossen oder Entwurf), verplanten Wochen und Planungsart. Frühere Schuljahre "
        "sind archiviert. laufendes_schuljahr nennt das aktuelle."))
    async def verlaufsplaene_finden(
        fach: Annotated[str | None, Field(description="Fachname oder Kürzel; ein Teil genügt.")] = None,
        jahrgangsstufe: Annotated[str | None, Field(description="Klassenstufe oder Band, etwa '9' oder '7/8'.")] = None,
        schuljahr: Annotated[str | None, Field(description="Etwa '2026/27'; leer = alle.")] = None,
    ) -> dict:
        return await ausfuehren(lies_verlaufsplaene, fach, jahrgangsstufe, schuljahr)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Ein Jahresverlaufsplan: die Abschnitte in Reihenfolge mit Dauer in Unterrichtswochen, Woche von–bis, "
        "erstem und letztem Schultag, Ferien darin, Thema, Notiz und den Kapiteln bzw. Lernsequenzen des "
        "Curriculums (Titel mit Kennung; puffer = bewusst freie Wochen). Dazu die Ferien des Schuljahrs, "
        "freie Wochen, die Stundenbilanz je Kapitel (Soll aus dem Curriculum, geplant = Wochen × "
        "Wochenstunden) und Kapitel ohne Abschnitt. Gibt es für Fach, Stufe und Schuljahr mehrere Varianten, "
        "nennt die Antwort die Variante dieses Plans (variante, standard) und alle übrigen (varianten)."))
    async def verlaufsplan_lesen(
        verlaufsplan_id: Annotated[str, Field(description="Kennung aus verlaufsplaene_finden.")],
    ) -> dict:
        return await ausfuehren(lies_verlaufsplan, verlaufsplan_id)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Kompetenzen des Bildungsplans für ein Fach und eine Jahrgangsstufe. Ohne bereich: Übersicht der "
        "Bereiche mit Anzahl und Nummern; nr ist die Nummer des Bereichs selbst, für bereiche: [{nr, art}] im "
        "YAML. Mit bereich: die Kompetenzen mit Nummer und Text, dazu "
        "querverweise, wo der Bildungsplan auf ein anderes Fach verweist."))
    async def bildungsplan_kompetenzen(
        fach: Annotated[str, Field(description="Fachname oder Kürzel, etwa 'Mathematik' oder 'M'.")],
        jahrgangsstufe: Annotated[str, Field(description="Stufe oder Band, etwa '7' oder '7/8'.")],
        bereich: Annotated[str | None, Field(description="Name eines Bereichs aus der Übersicht, ein Nummernpräfix wie '3.2.1' oder 'alle'.")] = None,
        typ: Annotated[str, Field(description="ik = inhaltsbezogen (Vorgabe), pk = prozessbezogen.")] = "ik",
        bp_version: Annotated[str | None, Field(description="Fassung des Bildungsplans, auch eine kommende (siehe fassungen); leer = die für die Stufe geltende.")] = None,
    ) -> dict:
        return await ausfuehren(lies_kompetenzen, fach, jahrgangsstufe, bp_version, bereich, typ)

    # ── Eigene Unterrichtsplanung lesen (0.75, BC Stufe 1; Scope planning:read) ────────────
    from app.mcp import planung

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Unterrichtsplanung (nur mit der Berechtigung „Unterrichtsplanung lesen“): die eigenen "
        "Unterrichtsgruppen des laufenden Schuljahrs mit gruppe_id, Fach und Jahrgang. Einstieg für "
        "planung_lesen."))
    async def gruppen_finden() -> dict:
        return await ausfuehren(planung.gruppen_finden)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Der Plan einer eigenen Unterrichtsgruppe: termine (Datum, KW, Stunden, Kategorie, Einheit, Thema) "
        "und bilanz (Soll und Ist je Einheit mit ue_node_id, dazu der Jahresverlaufsplan der Fachschaft). "
        "Eine Einheit liest einheit_lesen. Keine Nachbereitung."))
    async def planung_lesen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        halbjahr: Annotated[int | None, Field(description="1 oder 2; leer = beide.")] = None,
        von: Annotated[str | None, Field(description="Erstes Datum, ISO 8601 (optional).")] = None,
        bis: Annotated[str | None, Field(description="Letztes Datum, ISO 8601 (optional).")] = None,
    ) -> dict:
        return await ausfuehren(planung.planung_lesen, gruppe_id, halbjahr, von, bis)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Eine Unterrichtseinheit einer eigenen Gruppe: Kapitel des Curriculums mit Lernsequenzen und "
        "Kompetenzen, die Termine der Einheit und ihre Stunden (stunde_node_id für stunde_lesen). Keine "
        "Nachbereitung."))
    async def einheit_lesen(
        einheit_id: Annotated[str, Field(description="ue_node_id aus planung_lesen (bilanz).")],
    ) -> dict:
        return await ausfuehren(planung.einheit_lesen, einheit_id)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Ein Stundenentwurf einer eigenen Gruppe: Titel, Stundenziel, Phasen (mit Dauer, Sozialform, Methode, "
        "Material und dem Stand erledigt/offen/gestrichen), Kompetenzen und Begriffe, Termin und Zusammenhang "
        "in der Einheit, dazu das vokabular der Sozialformen und Methoden für stunde_schreiben. Keine Nachbereitung (Reflexion und Notizen bleiben in der Plattform)."))
    async def stunde_lesen(
        stunde_id: Annotated[str, Field(description="stunde_node_id aus einheit_lesen.")],
    ) -> dict:
        return await ausfuehren(planung.stunde_lesen, stunde_id)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Unterrichtsplanung lesen: die Kapitel der Curricula, die zur Gruppe gehören (Kennung id), mit Stunden "
        "und den Einheiten, die schon darauf verweisen — für einheit_anlegen."))
    async def kapitel_lesen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
    ) -> dict:
        return await ausfuehren(planung.kapitel_lesen, gruppe_id)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Unterrichtsplanung lesen: Grundlage für plan_umbauen — betroffene Termine, freie Termine, Bilanz der "
        "Einheiten, bei anlass='open_phases' die offenen Phasen."))
    async def umplanung_lesen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        anlass: Annotated[str, Field(description="ausfall, drag_drop, open_phases, regeneration oder manual.")],
        termin_ids: Annotated[list[str] | None, Field(description="Auslösende Termine (id aus planung_lesen), je nach Anlass.")] = None,
    ) -> dict:
        return await ausfuehren(planung.umplanung_lesen, gruppe_id, anlass, termin_ids)

    @server.tool(annotations=LESEND, structured_output=False, description=(
        "Stundenplan-Abgleich lesen: was der Stundenplan in dieser Gruppe geändert hat und in der Planung noch "
        "offen ist (Ausfall mit Inhalt, Verlegung mit Inhalt am Ursprung, Rücknahme mit Inhalt). Nur lesen."))
    async def abgleich_lesen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
    ) -> dict:
        return await ausfuehren(planung.abgleich_lesen, gruppe_id)

    # ── Eigene Unterrichtsplanung ändern (0.75, BC Stufe 2; Scope planning:write) ───────────
    from app.mcp import planung_schreiben as ps

    SCHREIBEND_ANNOTATION = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False,
                                            open_world_hint=False)
    VORSPANN = ("Unterrichtsplanung ändern (nur mit der Berechtigung „Unterrichtsplanung ändern“; nur eigene "
                "Gruppen des laufenden Schuljahrs; vorher sichert die Plattform den Stand, die Lehrkraft sieht die "
                "Änderung als „über KI-Programm“). ")

    def _schreib(fn, beschreibung):
        return server.tool(annotations=SCHREIBEND_ANNOTATION, structured_output=False,
                           description=VORSPANN + beschreibung)(fn)

    async def einheit_anlegen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        titel: Annotated[str, Field(description="Titel der Unterrichtseinheit.")],
        kapitel_id: Annotated[str | None, Field(description="Kapitel des Curriculums (kapitel_lesen).")] = None,
        farbe: Annotated[int | None, Field(description="Farbe 0–7 (optional).")] = None,
    ) -> dict:
        return await ausfuehren(ps.einheit_anlegen, gruppe_id, titel, kapitel_id, farbe)
    _schreib(einheit_anlegen, "Legt eine Unterrichtseinheit an, optional verknüpft mit einem Kapitel des Curriculums.")

    async def termine_zuordnen(
        einheit_id: Annotated[str, Field(description="ue_node_id aus planung_lesen.")],
        termin_ids: Annotated[list[str], Field(description="Kennungen (id) der Termine aus planung_lesen.")],
    ) -> dict:
        return await ausfuehren(ps.termine_zuordnen, einheit_id, termin_ids)
    _schreib(termine_zuordnen, "Ordnet Termine einer Einheit zu.")

    async def themen_setzen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        themen: Annotated[list[dict], Field(description=wie_im_chat("set_slot_topics", "items"))],
    ) -> dict:
        return await ausfuehren(ps.themen_setzen, gruppe_id, themen)
    _schreib(themen_setzen, "Setzt das Thema einzelner Termine (slot_id = id aus planung_lesen).")

    async def kategorie_setzen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        termin_id: Annotated[str, Field(description="Kennung (id) des Termins aus planung_lesen.")],
        kategorie: Annotated[str, Field(description="unterricht, pruefung, puffer oder vertretung.")],
    ) -> dict:
        return await ausfuehren(ps.kategorie_setzen, gruppe_id, termin_id, kategorie)
    _schreib(kategorie_setzen, "Setzt die Kategorie eines Termins. Für Ausfall und Verlegen: plan_umbauen.")

    async def stunden_anlegen(
        einheit_id: Annotated[str, Field(description="ue_node_id aus planung_lesen.")],
        stunden: Annotated[list[dict], Field(description=wie_im_chat("create_lessons", "items"))],
    ) -> dict:
        return await ausfuehren(ps.stunden_anlegen, einheit_id, stunden)
    _schreib(stunden_anlegen, "Legt Stundenentwürfe in einer Einheit an, optional je mit Termin (slot_id).")

    async def stunde_einplanen(
        stunde_id: Annotated[str, Field(description="stunde_node_id aus einheit_lesen (eine Stunde ohne Termin).")],
        termin_id: Annotated[str, Field(description="Kennung (id) des Termins aus planung_lesen.")],
    ) -> dict:
        return await ausfuehren(ps.stunde_einplanen, stunde_id, termin_id)
    _schreib(stunde_einplanen, regeln_wie_im_chat("stunde_einplanen"))

    async def stunde_schreiben(
        stunde_id: Annotated[str, Field(description="stunde_node_id aus einheit_lesen.")],
        phasen: Annotated[list[dict], Field(description=wie_im_chat("update_lesson_phases", "phasen"))],
        stundenziel: Annotated[str | None, Field(description="Stundenziel (optional).")] = None,
        refs: Annotated[list[dict] | None, Field(description=wie_im_chat("update_lesson_phases", "refs"))] = None,
    ) -> dict:
        return await ausfuehren(ps.stunde_schreiben, stunde_id, phasen, stundenziel, refs)
    _schreib(stunde_schreiben, "Schreibt die Phasen eines Stundenentwurfs, dazu Stundenziel und Kompetenzen. "
                               + regeln_wie_im_chat("update_lesson_phases"))

    async def plan_umbauen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        operationen: Annotated[list[dict], Field(description=wie_im_chat("apply_plan_operations", "operations"))],
        zusammenfassung: Annotated[str, Field(description="Kurzlabel für den Verlauf im Planer.")],
    ) -> dict:
        return await ausfuehren(ps.plan_umbauen, gruppe_id, operationen, zusammenfassung)
    _schreib(plan_umbauen, "Baut den Plan um: verlegen, tauschen, Ausfall mit Nachrücken, Phasen kürzen oder "
                           "streichen. Die Grundlage liefert umplanung_lesen. " + regeln_wie_im_chat("apply_plan_operations"))

    async def einheiten_aus_verlaufsplan(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        auslassen: Annotated[list[int] | None, Field(description=wie_im_chat("verlaufsplan_einheiten_anlegen", "auslassen"))] = None,
        umbenennen: Annotated[list[dict] | None, Field(description=wie_im_chat("verlaufsplan_einheiten_anlegen", "umbenennen"))] = None,
    ) -> dict:
        return await ausfuehren(ps.einheiten_aus_verlaufsplan, gruppe_id, auslassen, umbenennen)
    _schreib(einheiten_aus_verlaufsplan, "Legt die Einheiten aus dem Jahresverlaufsplan der Fachschaft an und ordnet "
                                         "ihnen Termine zu.")

    async def verlaufsplan_anlegen_zuruecknehmen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        lauf_id: Annotated[str | None, Field(description="lauf_id aus einheiten_aus_verlaufsplan.")] = None,
    ) -> dict:
        return await ausfuehren(ps.verlaufsplan_anlegen_zuruecknehmen, gruppe_id, lauf_id)
    _schreib(verlaufsplan_anlegen_zuruecknehmen, "Nimmt das Anlegen aus dem Jahresverlaufsplan zurück.")

    async def rueckgaengig(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
    ) -> dict:
        return await ausfuehren(ps.rueckgaengig, gruppe_id)
    _schreib(rueckgaengig, "Nimmt die letzte Änderung zurück, beim nächsten Aufruf die davor — nur Änderungen über ein "
                           "KI-Programm; Änderungen in der Plattform nimmt die Lehrkraft im Planer zurück.")

    async def ausfall_eintragen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        datum: Annotated[str, Field(description="Datum des Ausfalls, JJJJ-MM-TT.")],
        reichweite: Annotated[str, Field(description="gruppe = diese Unterrichtsgruppe, tag = alle eigenen Gruppen an diesem Tag.")] = "gruppe",
        notiz: Annotated[str | None, Field(description="Grund, Freitext (z. B. Fortbildung, Krankheit).")] = None,
    ) -> dict:
        return await ausfuehren(ps.ausfall_eintragen, gruppe_id, datum, reichweite, notiz)
    _schreib(ausfall_eintragen, "Trägt einen eigenen Ausfall ein. Er markiert nur; was aus ihm folgt, entscheidet die "
                                "Lehrkraft. Aus dem Stundenplan kommende Ausfälle ändert diese Funktion nicht.")

    async def ausfall_zuruecknehmen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        datum: Annotated[str, Field(description="Datum, JJJJ-MM-TT.")],
        reichweite: Annotated[str, Field(description="gruppe oder tag, wie beim Eintragen.")] = "gruppe",
    ) -> dict:
        return await ausfuehren(ps.ausfall_zuruecknehmen, gruppe_id, datum, reichweite)
    _schreib(ausfall_zuruecknehmen, "Nimmt die eigenen Ausfälle dieses Tages zurück — auch einzeln gesetzte. "
                                    "Ausfälle aus dem Stundenplan bleiben.")

    async def verlegung_eintragen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        termin_id: Annotated[str, Field(description="Kennung (id) des Ursprungs aus planung_lesen.")],
        ziel_datum: Annotated[str, Field(description="Zieltermin, JJJJ-MM-TT.")],
        ziel_stunde: Annotated[int, Field(description="Stunde des Zieltermins (1 = erste Stunde).")],
        notiz: Annotated[str | None, Field(description="Notiz zur Verlegung (optional).")] = None,
    ) -> dict:
        return await ausfuehren(ps.verlegung_eintragen, gruppe_id, termin_id, ziel_datum, ziel_stunde, notiz)
    _schreib(verlegung_eintragen, "Verlegt eine Stunde auf einen anderen Termin der Gruppe. Der Ursprung wird "
                                  "„verlegt“ und zeigt auf den Ziel-Termin; der Inhalt bleibt, wo er ist. Den "
                                  "Inhalt zieht plan_umbauen um.")

    async def zusatztermin_anlegen(
        gruppe_id: Annotated[int, Field(description="Kennung aus gruppen_finden.")],
        datum: Annotated[str, Field(description="Datum, JJJJ-MM-TT.")],
        stunde: Annotated[int, Field(description="Stunde (1 = erste Stunde).")],
        notiz: Annotated[str | None, Field(description="Notiz (optional).")] = None,
    ) -> dict:
        return await ausfuehren(ps.zusatztermin_anlegen, gruppe_id, datum, stunde, notiz)
    _schreib(zusatztermin_anlegen, "Legt eine zusätzliche, leere Stunde an, z. B. bei einer Vertretung. Den Inhalt "
                                   "plant die Lehrkraft selbst (stunden_anlegen, plan_umbauen).")

    async def nachbereitung_eintragen(
        termin_id: Annotated[str, Field(description="Kennung (id) des Termins aus planung_lesen.")],
        phasen_status: Annotated[dict[str, str], Field(description="Phasen-id → erledigt, offen oder gestrichen.")],
        reflexion: Annotated[str | None, Field(description="Reflexion der Lehrkraft, wie sie sie diktiert (optional).")] = None,
        offene_kompetenzen: Annotated[list[str] | None, Field(description="Kennungen der Kompetenzen, die offen blieben.")] = None,
    ) -> dict:
        return await ausfuehren(ps.nachbereitung_eintragen, termin_id, phasen_status, reflexion, offene_kompetenzen)
    _schreib(nachbereitung_eintragen, "Trägt die Nachbereitung einer gehaltenen Stunde ein (wie „Nachbereiten“ im "
                                      "Planer). Lesen lässt sich die Nachbereitung über diese Schnittstelle nicht.")
