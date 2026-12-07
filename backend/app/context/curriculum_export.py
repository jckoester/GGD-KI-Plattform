"""Curriculum-Export: YAML und PDF."""

import re
import logging
from datetime import date
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.absprachen import export_zeilen, fuer_yaml
from app.context.curriculum_begriffe import FELDER, namen_fuer_export, namen_fuer_yaml
from app.context.curriculum_rahmen import rahmen_abschnitte
from app.context.editions import BP_STATUS_CURRICULUM
from app.context.querverweise import faecher_je_kompetenz
from app.db.models import ContextNode
from app.export.lokal import lokaler_fetcher

logger = logging.getLogger(__name__)

# ── Token-Regex (spiegelt Frontend hinweise.js / material.js) ─────────────────

_LP_TOKEN   = re.compile(r'@\[([^\]]*)\]\(lp:([0-9a-f-]{36})\)')
_LPA_TOKEN  = re.compile(r'@\[([^\]]*)\]\(lpa:([0-9a-f-]{36})\)')
# Leitlinien der Schule (0.50, AT): Behälter und Aspekt, portabel über ihr Kürzel.
_LB_TOKEN   = re.compile(r'@\[([^\]]*)\]\(lb:([0-9a-f-]{36})\)')
_LBA_TOKEN  = re.compile(r'@\[([^\]]*)\]\(lba:([0-9a-f-]{36})\)')
_IK_TOKEN   = re.compile(r'#\[([^\]]*)\]\(ik:([0-9a-f-]{36})\)')
_NODE_TOKEN = re.compile(r'@\[([^\]]*)\]\(node:([0-9a-f-]{36})\)')


async def _resolve_node_meta(db: AsyncSession, node_id: str, *fields: str) -> dict | None:
    """Lädt ausgewählte metadata_-Felder eines Knotens per UUID."""
    try:
        uid = UUID(node_id)
    except ValueError:
        return None
    result = await db.execute(
        sa.select(ContextNode).where(ContextNode.id == uid, ContextNode.status.in_(BP_STATUS_CURRICULUM))
    )
    node = result.scalar_one_or_none()
    if not node:
        return None
    meta = node.metadata_ or {}
    return {f: meta.get(f) for f in fields}


async def hinweise_uuid_to_code(text: str, db: AsyncSession) -> str:
    """Übersetzt UUID-Token im Hinweise-Feld in Code-Token (für portables YAML).

    lp:<uuid>  → lp:<code>
    lpa:<uuid> → lpa:<bp_id>
    lb:<uuid>  → lb:<kuerzel>   (Leitlinie der Schule, 0.50)
    lba:<uuid> → lba:<kuerzel>  (ihr Aspekt)
    ik:<uuid>  → ik:<fach_code>:<nr>
    node:<uuid> bleibt unverändert (Material, nicht portabel).
    """
    if not text:
        return text

    from app.context.service import leitperspektive_code

    async def replace_lp(m: re.Match) -> str:
        label, uid = m.group(1), m.group(2)
        # `code` ist in echten Daten nie gesetzt — das Kürzel wird deshalb aus der
        # `bp_id` abgeleitet (BP2016BW_ALLG_LP_PG → PG). Vorher blieb JEDER LP-Verweis
        # als UUID im Export stehen und zeigte in einer anderen Instanz ins Leere.
        meta = await _resolve_node_meta(db, uid, "code", "bp_id")
        kuerzel = leitperspektive_code(meta) if meta else ""
        if kuerzel:
            return f"@[{label}](lp:{kuerzel})"
        logger.warning(
            "LP-Knoten %s: Kürzel weder in 'code' noch aus 'bp_id' ableitbar – "
            "Token bleibt als UUID", uid,
        )
        return m.group(0)

    async def replace_lpa(m: re.Match) -> str:
        label, uid = m.group(1), m.group(2)
        meta = await _resolve_node_meta(db, uid, "bp_id")
        if meta and meta.get("bp_id"):
            return f"@[{label}](lpa:{meta['bp_id']})"
        logger.warning("LPA-Knoten %s hat kein 'bp_id'-Feld – Token bleibt als UUID", uid)
        return m.group(0)

    async def replace_lb(m: re.Match, art: str) -> str:
        # Das Kürzel ist Pflicht (AT F8); fehlt der Knoten, bleibt die UUID — wie bei LP.
        label, uid = m.group(1), m.group(2)
        try:
            node = await db.get(ContextNode, UUID(uid))
        except ValueError:
            node = None
        kuerzel = (node.metadata_ or {}).get("kuerzel") if node and node.status != "deleted" else None
        if kuerzel:
            return f"@[{label}]({art}:{kuerzel})"
        logger.warning("Leitlinien-Knoten %s ohne Kürzel – Token bleibt als UUID", uid)
        return m.group(0)

    async def replace_ik(m: re.Match) -> str:
        label, uid = m.group(1), m.group(2)
        result = await db.execute(
            sa.select(ContextNode).where(
                ContextNode.id == UUID(uid), ContextNode.status.in_(BP_STATUS_CURRICULUM)
            )
        )
        node = result.scalar_one_or_none()
        if node:
            meta = node.metadata_ or {}
            # Wie bei den Resolvern: Vom Scraper importierte Knoten führen die Nummer
            # als `kompetenz_nr`, `nr` benutzen nur Test- und Altbestände. Wurde hier
            # nur `nr` gelesen, blieben Cross-Fach-Verweise als UUID im Export — und
            # tauchten beim Import als „Knoten gibt es nicht" wieder auf.
            nr = meta.get("nr") or meta.get("kompetenz_nr")
            if not nr and node.content_type == "leitidee":     # ganzer Bereich (0.74.2)
                from app.context.service import bereich_nr
                nr = bereich_nr(meta, node.title)
            # fach_code aus subject_id ableiten
            if nr and node.subject_id:
                subj_result = await db.execute(
                    sa.text("SELECT fach_code FROM subjects WHERE id = :sid"),
                    {"sid": node.subject_id},
                )
                row = subj_result.fetchone()
                fach_code = row[0] if row else None
                if fach_code:
                    return f"#[{label}](ik:{fach_code}:{nr})"
        logger.warning("IK-Knoten %s nicht auflösbar – Token bleibt als UUID", uid)
        return m.group(0)

    # Sequenziell ersetzen (kein paralleler async replace in Python)
    result_parts = []
    last = 0
    # Alle Matches aller Patterns sammeln und nach Position sortieren
    all_matches = []
    for pattern in (_LP_TOKEN, _LPA_TOKEN, _LB_TOKEN, _LBA_TOKEN, _IK_TOKEN):
        for m in pattern.finditer(text):
            all_matches.append(m)
    all_matches.sort(key=lambda m: m.start())

    for m in all_matches:
        result_parts.append(text[last:m.start()])
        if m.re is _LP_TOKEN:
            result_parts.append(await replace_lp(m))
        elif m.re is _LPA_TOKEN:
            result_parts.append(await replace_lpa(m))
        elif m.re is _LB_TOKEN:
            result_parts.append(await replace_lb(m, "lb"))
        elif m.re is _LBA_TOKEN:
            result_parts.append(await replace_lb(m, "lba"))
        elif m.re is _IK_TOKEN:
            result_parts.append(await replace_ik(m))
        last = m.end()
    result_parts.append(text[last:])
    return "".join(result_parts)


def bereiche_des_eintrags(e: dict, ls: dict) -> list[dict]:
    """Ganze Kompetenzbereiche eines Eintrags (0.74, BR) mit Titel und Nummer aus dem Knoten
    (`ls["bereich_refs"]` aus `load_curriculum_tree`), sonst aus dem Eintrag."""
    refs = {r["node_id"]: r for r in ls.get("bereich_refs", [])}
    aus = []
    for b in e.get("bereiche") or []:
        if not isinstance(b, dict):
            continue
        ref = refs.get(b.get("node_id"), {})
        nr = ref.get("nr") or b.get("nr")
        if nr:
            aus.append({"node_id": b.get("node_id"), "nr": nr, "art": ref.get("art") or b.get("art") or "ik",
                        "title": ref.get("title") or nr})
    return aus


async def build_curriculum_export_dict(db: AsyncSession, tree: dict) -> dict:
    """Baut das code-basierte Export-Dict für YAML-Serialisierung.

    Verwendet den vorberechneten `tree`-Dict aus `load_curriculum_tree`.
    """
    from app.config import settings

    meta = tree.get("metadata", {})
    # Schulname: EXPORT_SCHOOL_NAME hat Vorrang, sonst Curriculum-Metadaten
    schule = settings.export_school_name or meta.get("schule", "")

    kapitel_out = []
    for kap in tree.get("kapitel", []):
        kap_meta = kap.get("metadata", {})
        lernsequenzen_out = []

        for ls in kap.get("lernsequenzen", []):
            ls_meta = ls.get("metadata", {})
            eintraege_raw = ls_meta.get("eintraege", [])

            ik_refs_by_id = {r["node_id"]: r for r in ls.get("ik_refs", [])}
            pk_refs_by_id = {r["node_id"]: r for r in ls.get("pk_refs", [])}

            eintraege_out = []
            for e in eintraege_raw:
                # IK — intern Liste von {node_id, nr, partiell} oder Legacy-String
                ik_raw = e.get("ik") or []
                ik_list_out = []
                if isinstance(ik_raw, list):
                    for ik_item in ik_raw:
                        if isinstance(ik_item, dict):
                            node_id = ik_item.get("node_id")
                            ref = ik_refs_by_id.get(node_id, {})
                            nr = ref.get("nr") or ik_item.get("nr")
                            partiell = ik_item.get("partiell", False)
                            if nr:
                                ik_list_out.append({"nr": nr, "partiell": bool(partiell)})
                        elif isinstance(ik_item, str) and ik_item:
                            ik_list_out.append({"nr": ik_item, "partiell": False})
                elif isinstance(ik_raw, str) and ik_raw:
                    ik_list_out.append({"nr": ik_raw, "partiell": e.get("ik_partiell", False)})

                # PK
                pk_raw = e.get("pk") or []
                pk_list_out = []
                if isinstance(pk_raw, list):
                    for pk_item in pk_raw:
                        if isinstance(pk_item, dict):
                            node_id = pk_item.get("node_id")
                            ref = pk_refs_by_id.get(node_id, {})
                            pk_id = ref.get("pk_id") or pk_item.get("pk_id")
                            if pk_id:
                                pk_list_out.append({"id": pk_id})
                        elif isinstance(pk_item, str) and pk_item:
                            pk_list_out.append({"id": pk_item})

                hinweise_text = e.get("hinweise") or ""
                hinweise_coded = await hinweise_uuid_to_code(hinweise_text, db)

                eintrag_out = {
                    "ik": ik_list_out,
                    "pk": pk_list_out,
                    **({"bereiche": [{"nr": b["nr"], "art": b["art"]} for b in bereiche]}
                       if (bereiche := bereiche_des_eintrags(e, ls)) else {}),
                    "konkretisierung": e.get("konkretisierung") or "",
                    "hinweise": hinweise_coded,
                    "material": e.get("material") or "",
                }
                # Begriffe und Fachmethoden (0.44, AQ): Namen, keine Verweise — die Zielinstanz
                # löst sie gegen ihre eigene Bibliothek auf. Nur, was belegt ist.
                for feld in FELDER:
                    if namen := namen_fuer_yaml(e, feld):
                        eintrag_out[feld] = namen
                eintraege_out.append(eintrag_out)

            lernsequenzen_out.append({
                "bp_titel": ls.get("title") or "",
                "bp_leitidee": ls_meta.get("bp_leitidee") or "",
                "reihenfolge": ls_meta.get("reihenfolge", 0),
                "std": ls_meta.get("std"),
                "eintraege": eintraege_out,
            })

        # Kapitel-Konkretisierung steht (joined) im content; als Liste re-serialisieren,
        # damit der Re-Import sie wieder zusammenfügt (Listengranularität geht verloren).
        kap_konkretisierung = [kap["content"]] if kap.get("content") else []

        kapitel_out.append({
            "titel": kap.get("title") or "",
            "reihenfolge": kap_meta.get("reihenfolge", 0),
            "std": kap_meta.get("std"),
            "hinweis": kap_meta.get("einleitung") or "",
            "konkretisierung": kap_konkretisierung,
            # Absprachen mit anderen Fächern (0.63, AY Teil 2): Fach und Kapiteltitel, keine Kennungen.
            **({"absprachen": a} if (a := await fuer_yaml(db, kap_meta.get("absprachen"))) else {}),
            "lernsequenzen": lernsequenzen_out,
        })

    return {
        "schule": schule,
        "fach_code": meta.get("fach_code", ""),
        "fach": meta.get("fach", ""),
        "schulart": meta.get("schulart", ""),
        "jahrgangsstufe": meta.get("jahrgangsstufe", ""),
        "fachplan_id": meta.get("fachplan_id", ""),
        # Der Bezeichner, mit dem sich der Fachplan in einer **anderen** Instanz
        # wiederfinden lässt. `fachplan_id` ist bei echten Daten leer — gescrapte
        # Fachplan-Knoten tragen `bp_id`. Ohne dieses Feld war ein Export nicht
        # wieder importierbar.
        "bp_id": await _fachplan_bp_id(db, tree),
        "bp_version": meta.get("bp_version", ""),
        "vorwort": tree.get("content") or "",
        # Woraus der Entwurf entstand (0.62, BH) — nur, wenn angegeben.
        **({"quelle": meta["quelle"]} if meta.get("quelle") else {}),
        # Rahmenangaben (0.46, E20) — nur, wenn welche da sind.
        **({"rahmen": meta["rahmen"]} if meta.get("rahmen") else {}),
        "kapitel": kapitel_out,
    }


async def _fachplan_bp_id(db: AsyncSession, tree: dict) -> str:
    """`bp_id` des Fachplans, an dem dieses Curriculum hängt.

    Über die `part_of`-Kante, nicht über die Metadaten: Die Kante ist die tatsächliche
    Verknüpfung, das Metadatenfeld `fachplan_id` ist bei echten Daten leer.
    """
    from app.db.models import ContextEdge, ContextNode

    row = (
        await db.execute(
            sa.select(ContextNode.metadata_["bp_id"].astext)
            .join(ContextEdge, ContextEdge.to_node_id == ContextNode.id)
            .where(
                ContextEdge.from_node_id == tree["id"],
                ContextEdge.relation == "part_of",
                ContextNode.content_type == "fachplan",
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    return row or ""


# ── PDF-Export ────────────────────────────────────────────────────────────────

def _parse_hinweise_for_pdf(text: str) -> list[dict]:
    """Zerlegt Hinweise-Text in Segmente für PDF-Rendering."""
    if not text:
        return []
    parts = []
    last = 0
    all_matches = []
    for pattern, kind in [(_LP_TOKEN, "lp"), (_LPA_TOKEN, "lpa"), (_LB_TOKEN, "lb"),
                          (_LBA_TOKEN, "lba"), (_IK_TOKEN, "ik")]:
        for m in pattern.finditer(text):
            all_matches.append((m, kind))
    all_matches.sort(key=lambda x: x[0].start())
    for m, kind in all_matches:
        if m.start() > last:
            parts.append({"kind": "text", "text": text[last:m.start()]})
        parts.append({"kind": kind, "label": m.group(1)})
        last = m.end()
    if last < len(text):
        parts.append({"kind": "text", "text": text[last:]})
    return parts


def _parse_material_for_pdf(text: str) -> list[dict]:
    """Zerlegt Material-Text in Segmente für PDF-Rendering."""
    if not text:
        return []
    parts = []
    last = 0
    for m in _NODE_TOKEN.finditer(text):
        if m.start() > last:
            parts.append({"kind": "text", "text": text[last:m.start()]})
        parts.append({"kind": "node", "label": m.group(1)})
        last = m.end()
    if last < len(text):
        parts.append({"kind": "text", "text": text[last:]})
    return parts


def _hat_formel(text: str) -> bool:
    """Steht im Text eine Formel (`$…$`, `\\(…\\)`, `\\[…\\]`)? Nur solche Stücke laufen durch
    den Prärenderer — der übrige Text der Hinweise bleibt, wie er im PDF immer stand."""
    return "$" in text or "\\(" in text or "\\[" in text


async def _formeln_in_teilen(teile: list[dict]) -> list[dict]:
    """Textteile mit Formel bekommen `html` (Formel als SVG, 0.44): vorher stand TeX im PDF."""
    from app.render.export import render_markdown_inline_for_pdf

    for teil in teile:
        if teil["kind"] == "text" and _hat_formel(teil["text"]):
            teil["html"] = await render_markdown_inline_for_pdf(teil["text"])
    return teile


async def _build_pdf_kapitel(tree: dict, querverweise: dict[str, str] | None = None,
                             absprachen: dict[str, list[str]] | None = None) -> list[dict]:
    """Reichert die Curriculum-Struktur fürs PDF-Template an.

    - IK/PK als Volltext (Knoten-Titel aus ik_refs/pk_refs), Fallback nr/pk_id
    - Konkretisierung als gerendertes Markdown **inkl. server-gerenderter Formeln/Diagramme**
      (Phase 17, D5): `$…$`/```circuitikz/```plot → eingebettetes SVG
    - Hinweise/Material als vorgeparste Segment-Listen
    """
    from app.render.export import render_markdown_for_pdf, render_markdown_inline_for_pdf

    kapitel_out = []
    for kap in tree.get("kapitel", []):
        kap_meta = kap.get("metadata", {})
        ls_out = []
        for ls in kap.get("lernsequenzen", []):
            ls_meta = ls.get("metadata", {})
            ik_title_by_id = {r["node_id"]: r.get("title") for r in ls.get("ik_refs", [])}
            pk_title_by_id = {r["node_id"]: r.get("title") for r in ls.get("pk_refs", [])}

            eintraege_out = []
            for e in ls_meta.get("eintraege", []):
                # Kompetenztitel tragen im Bildungsplan Formeln (`… die Zahl \(\pi\) …`),
                # deshalb durch denselben Prärenderer wie die Konkretisierung — sonst
                # steht die TeX-Quelle im PDF.
                ik_items = []
                for ik in (e.get("ik") or []):
                    if isinstance(ik, dict):
                        text = ik_title_by_id.get(ik.get("node_id")) or ik.get("nr") or ""
                        if text:
                            item = {
                                "html": await render_markdown_inline_for_pdf(text),
                                "partiell": bool(ik.get("partiell")),
                            }
                            # AY Teil 1 (F7): kompakt die Fächer der Querverweise
                            if qv := (querverweise or {}).get(str(ik.get("node_id"))):
                                item["querverweise"] = qv
                            ik_items.append(item)
                    elif isinstance(ik, str) and ik:
                        ik_items.append({
                            "html": await render_markdown_inline_for_pdf(ik),
                            "partiell": False,
                        })

                pk_items = []
                for pk in (e.get("pk") or []):
                    if isinstance(pk, dict):
                        text = pk_title_by_id.get(pk.get("node_id")) or pk.get("pk_id") or ""
                        if text:
                            pk_items.append({"html": await render_markdown_inline_for_pdf(text)})
                    elif isinstance(pk, str) and pk:
                        pk_items.append({"html": await render_markdown_inline_for_pdf(pk)})

                # Ganze Bereiche (0.74, BR) in derselben Spalte, mit Marke „Bereich“.
                for b in bereiche_des_eintrags(e, ls):
                    item = {"html": await render_markdown_inline_for_pdf(b["title"]), "bereich": True}
                    if qv := (querverweise or {}).get(str(b.get("node_id"))):
                        item["querverweise"] = qv
                    (ik_items if b["art"] == "ik" else pk_items).append(item)

                eintraege_out.append({
                    "ik_items": ik_items,
                    "pk_items": pk_items,
                    "konkretisierung_html": await render_markdown_for_pdf(e.get("konkretisierung") or ""),
                    "begriffe": namen_fuer_export(e, "begriffe"),
                    "fachmethoden": namen_fuer_export(e, "fachmethoden"),
                    "hinweise_parts": await _formeln_in_teilen(_parse_hinweise_for_pdf(e.get("hinweise") or "")),
                    "material_parts": await _formeln_in_teilen(_parse_material_for_pdf(e.get("material") or "")),
                })

            ls_out.append({
                "title": ls.get("title"),
                "std": ls_meta.get("std"),
                "eintraege": eintraege_out,
            })
        kapitel_out.append({
            "titel": kap.get("title"),
            "std": kap_meta.get("std"),
            "absprachen": (absprachen or {}).get(str(kap.get("id")), []),
            "lernsequenzen": ls_out,
        })
    return kapitel_out


async def _build_pdf_rahmen(meta: dict) -> list[dict]:
    """Abschnitt „Rahmen" (0.46, E20): Wochenstunden als Text, die übrigen Felder als Markdown."""
    from app.render.export import render_markdown_for_pdf

    aus = []
    for label, text in rahmen_abschnitte(meta.get("rahmen"), meta.get("jahrgangsstufe")):
        aus.append({"label": label, "text": text} if label == "Wochenstunden"
                   else {"label": label, "html": await render_markdown_for_pdf(text)})
    return aus


def entwurf_vermerk(tree: dict, heute: date | None = None) -> str | None:
    """„Entwurf, Stand 15.11.2026“ für Entwürfe (0.45), sonst None — PDF und DOCX/ODT.

    Stand ist der Tag des Exports: Ein ausgedruckter Entwurf soll zeigen, wie alt er ist.
    """
    if tree.get("status") != "draft":
        return None
    return f"Entwurf, Stand {(heute or date.today()):%d.%m.%Y}"


async def render_curriculum_pdf(db: AsyncSession, tree: dict) -> bytes:
    """Rendert das Curriculum als PDF via weasyprint + Jinja2."""
    try:
        import weasyprint
        from jinja2 import Environment, FileSystemLoader, select_autoescape
    except ImportError as e:
        raise RuntimeError(
            f"PDF-Export benötigt 'weasyprint' und 'jinja2' ({e}). "
            "Bitte in requirements.txt ergänzen und installieren."
        ) from e

    import os
    from app.config import settings

    templates_dir = os.path.join(os.path.dirname(__file__), "templates")
    env = Environment(
        loader=FileSystemLoader(templates_dir),
        autoescape=select_autoescape(["html"]),
    )

    template = env.get_template("curriculum_pdf.html")
    meta = tree.get("metadata", {})
    school_name = settings.export_school_name or meta.get("schule", "")
    html_str = template.render(
        title=tree.get("title", ""),
        school_name=school_name,
        meta=meta,
        entwurf=entwurf_vermerk(tree),
        rahmen=await _build_pdf_rahmen(meta),
        kapitel=await _build_pdf_kapitel(tree, await faecher_je_kompetenz(db, tree), await export_zeilen(db, tree)),
    )
    pdf_bytes = weasyprint.HTML(string=html_str, base_url=templates_dir, url_fetcher=lokaler_fetcher()).write_pdf()
    return pdf_bytes


# ── DOCX/ODT-Export (0.39, Päckchen K) ────────────────────────────────────────

#: Spaltenanteile wie im PDF (`curriculum_pdf.html`: PK 24 · IK 28 · Konkretisierung 26 · H&M 22).
_SPALTEN_ANTEILE = (0.24, 0.28, 0.26, 0.22)
_KOPF = ["PK", "IK", "Konkretisierung", "Hinweise & Material"]


def _ik_pk_texte(e: dict, ls: dict, querverweise: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    """IK- und PK-Volltexte wie im PDF (`_build_pdf_kapitel`); teilweise IK mit „(T)",
    Querverweise kompakt mit ihren Fächern („↔ PH, CH“, AY Teil 1)."""
    ik_titel = {r["node_id"]: r.get("title") for r in ls.get("ik_refs", [])}
    pk_titel = {r["node_id"]: r.get("title") for r in ls.get("pk_refs", [])}
    iks, pks = [], []
    for ik in e.get("ik") or []:
        if isinstance(ik, dict):
            t = ik_titel.get(ik.get("node_id")) or ik.get("nr") or ""
            if t:
                qv = (querverweise or {}).get(str(ik.get("node_id")))
                iks.append(t + (" (T)" if ik.get("partiell") else "") + (f" {qv}" if qv else ""))
        elif isinstance(ik, str) and ik:
            iks.append(ik)
    for pk in e.get("pk") or []:
        t = (pk_titel.get(pk.get("node_id")) or pk.get("pk_id") or "") if isinstance(pk, dict) else pk
        if t:
            pks.append(t)
    for b in bereiche_des_eintrags(e, ls):      # 0.74 (BR): ganze Bereiche
        qv = (querverweise or {}).get(str(b.get("node_id")))
        (iks if b["art"] == "ik" else pks).append(f"{b['title']} (Bereich)" + (f" {qv}" if qv else ""))
    return iks, pks


def _liste(texte: list[str]) -> str:
    # Ein Eintrag je Punkt; Zeilenumbrüche im Titel würden die Liste zerreißen.
    return "\n".join("- " + " ".join(t.split()) for t in texte)


def _formel_inlines(bloecke: list[dict], roh: str) -> list[dict]:
    """Inlines aus den Pandoc-Blöcken eines Textstücks — Leerraum an den Rändern bleibt,
    sonst klebte die Formel am folgenden Verweis."""
    inlines: list[dict] = [{"t": "Space"}] if roh[:1].isspace() else []
    for b in bloecke:
        if b.get("t") in ("Para", "Plain"):
            inlines += b["c"]
    if roh[-1:].isspace():
        inlines.append({"t": "Space"})
    return inlines


def _hinweise_bloecke(hinweise: str, material: str, formeln: dict | None = None) -> list[dict]:
    """Hinweise und Material als Klartext wie im PDF: Verweise mit ihrer Beschriftung —
    Leitperspektive, Leitlinie und Kompetenz fett, Aspekte kursiv, Material fett. Kein Markdown —
    außer in Textstücken mit Formel (`formeln`: Text → Inlines, 0.44): Die gehen durch Pandoc,
    damit die Formel als Formel ankommt statt als TeX."""
    from app.export import office as o

    formeln = formeln or {}
    bloecke = []
    teile = []
    for teil in _parse_hinweise_for_pdf(hinweise):
        if teil["kind"] == "text":
            teile += formeln.get(teil["text"]) or o.text(teil["text"])
        elif teil["kind"] in ("lpa", "lba"):
            teile.append({"t": "Emph", "c": o.text(teil["label"])})
        else:
            teile.append(o.fett(o.text(teil["label"])))
    if teile:
        bloecke.append(o.schlicht(teile))
    teile = []
    for teil in _parse_material_for_pdf(material):
        teile += ((formeln.get(teil["text"]) or o.text(teil["text"])) if teil["kind"] == "text"
                  else [o.fett(o.text(teil["label"]))])
    if teile:
        bloecke.append(o.schlicht(teile))
    return bloecke


async def render_curriculum_office(
    db: AsyncSession, tree: dict, fmt: str, reference_doc: str | None = None
) -> bytes:
    """Curriculum als DOCX oder ODT, im Querformat — zum Weiterbearbeiten außerhalb der Plattform.

    Zurück kommt eine solche Fassung nicht: Der Import liest YAML. Aufbau wie im PDF; IK, PK und
    Konkretisierung sind Markdown (Formeln in Kompetenztiteln, Listen in der Konkretisierung).
    """
    from app.config import settings
    from app.export import office as o

    qv_faecher = await faecher_je_kompetenz(db, tree)  # AY Teil 1 (F7)
    abspr_zeilen = await export_zeilen(db, tree)  # AY Teil 2 (F7)
    teile: dict[str, str] = {}
    gerueste = []  # (kapitel, [(ls, [eintrag-Schlüssel])])
    for k, kap in enumerate(tree.get("kapitel", [])):
        lss = []
        for l, ls in enumerate(kap.get("lernsequenzen", [])):
            schluessel = []
            for i, e in enumerate((ls.get("metadata") or {}).get("eintraege", [])):
                s = f"{k}.{l}.{i}"
                iks, pks = _ik_pk_texte(e, ls, qv_faecher)
                teile[f"pk{s}"] = _liste(pks)
                teile[f"ik{s}"] = _liste(iks)
                teile[f"ko{s}"] = e.get("konkretisierung") or ""
                # Textstücke mit Formel aus Hinweisen und Material (0.44): mit durch Pandoc.
                stuecke = [t["text"] for t in (*_parse_hinweise_for_pdf(e.get("hinweise") or ""),
                                               *_parse_material_for_pdf(e.get("material") or ""))
                           if t["kind"] == "text" and _hat_formel(t["text"])]
                for j, stueck in enumerate(stuecke):
                    teile[f"hf{s}.{j}"] = stueck
                schluessel.append((s, e))
            lss.append((ls, schluessel))
        gerueste.append((kap, lss))
    meta = tree.get("metadata", {})
    # Rahmen (0.46, E20): die Textfelder als Markdown mit durch Pandoc.
    rahmen = rahmen_abschnitte(meta.get("rahmen"), meta.get("jahrgangsstufe"))
    for j, (label, text) in enumerate(rahmen):
        if label != "Wochenstunden":
            teile[f"ra{j}"] = text
    bloecke, api = await o.markdown_zu_bloecken(db, teile)
    formeln = {teile[k]: _formel_inlines(v, teile[k]) for k, v in bloecke.items() if k.startswith("hf")}

    def konkretisierung(s: str, e: dict) -> list:
        """Konkretisierung, darunter die Zeilen Begriffe und Fachmethoden (0.44, AQ, E5)."""
        aus = list(bloecke[f"ko{s}"])
        for feld, label in (("begriffe", "Begriffe:"), ("fachmethoden", "Fachmethoden:")):
            if namen := namen_fuer_export(e, feld):
                aus.append(o.schlicht([o.fett(o.text(label)), {"t": "Space"}, *o.text(", ".join(namen))]))
        return aus

    dok = []
    schule = settings.export_school_name or meta.get("schule", "")
    if schule:
        dok.append(o.absatz(o.text(schule)))
    dok.append(o.ueberschrift(1, o.text(tree.get("title", ""))))
    if vermerk := entwurf_vermerk(tree):
        dok.append(o.absatz([o.fett(o.text(vermerk))]))
    dok.append(o.absatz(o.text(
        f"{meta.get('schulart', '')} | Kl. {meta.get('jahrgangsstufe', '')} | BP {meta.get('bp_version', '')}"
    )))
    if rahmen:
        dok.append(o.ueberschrift(2, o.text("Rahmen")))
        for j, (label, text) in enumerate(rahmen):
            if label == "Wochenstunden":
                dok.append(o.absatz([o.fett(o.text(label + ":")), {"t": "Space"}, *o.text(text)]))
            else:
                dok.append(o.absatz([o.fett(o.text(label))]))
                dok += bloecke[f"ra{j}"]
    for kap, lss in gerueste:
        std = (kap.get("metadata") or {}).get("std")
        dok.append(o.ueberschrift(2, o.text(f"{kap.get('title') or ''}" + (f" ({std} Std.)" if std else ""))))
        for zeile in abspr_zeilen.get(str(kap.get("id")), []):
            dok.append(o.absatz([o.fett(o.text("Absprache:")), {"t": "Space"}, *o.text(zeile)]))
        for ls, schluessel in lss:
            std = (ls.get("metadata") or {}).get("std")
            dok.append(o.ueberschrift(3, o.text(f"{ls.get('title') or '–'}" + (f" ({std} Std.)" if std else ""))))
            if schluessel:
                zeilen = [[
                    bloecke[f"pk{s}"], bloecke[f"ik{s}"], konkretisierung(s, e),
                    _hinweise_bloecke(e.get("hinweise") or "", e.get("material") or "", formeln),
                ] for s, e in schluessel]
            else:
                zeilen = [[[o.schlicht(o.text("(keine Einträge)"))], [], [], []]]
            dok.append(o.tabelle(_KOPF, zeilen, list(_SPALTEN_ANTEILE)))
    # Querformat: vier Spalten Volltext (Jan, 11.11.2026).
    return await o.dokument_zu_office(
        dok, api_version=api, fmt=fmt, reference_doc=reference_doc, quer=True,
    )
