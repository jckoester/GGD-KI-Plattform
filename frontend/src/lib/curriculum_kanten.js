// Soll-Kanten einer Lernsequenz aus ihren Einträgen — der Editor gleicht die Kanten beim
// Speichern damit ab (aus `curriculum/[id]/edit/+page.svelte`, seit 0.74 eigene Datei, damit
// sie testbar ist).
import { extractNodeTargets } from "$lib/material.js";

// Leitet IK/PK/LP-Refs aus den Einträgen einer Lernsequenz ab.
// eintrag.ik: Array<{node_id, nr, partiell}> (neues Format nach E.1.b)
// eintrag.pk: Array<{node_id, pk_id}>
// eintrag.bereiche: Array<{node_id, nr, art}> — ganze Bereiche (0.74, BR): art "ik" → 'references'
//   zum BP-Kapitel, art "pk" → 'develops' zur PK-Gruppe
// eintrag.hinweise: Text mit @[Label](lp:uuid) und #[Label](ik:uuid) Tokens
export function deriveRefsFromEntries(eintraege) {
    const ikMap = new Map(); // node_id → {node_id, partiell}
    const pkSet = new Set(); // node_id
    const lpSet = new Set(); // node_id (Leitperspektive aus hinweise)
    const crossIkSet = new Set(); // node_id (Cross-Fach-IK aus hinweise)
    const usedWithSet = new Set(); // node_id (Knoten aus material)
    const bereichSet = new Set(); // node_id (ganzer IK-Bereich)

    for (const eintrag of eintraege || []) {
        // IK-Array (neues Format: Array<{node_id, nr, partiell}>)
        const ikArray = Array.isArray(eintrag.ik) ? eintrag.ik : [];
        for (const ik of ikArray) {
            if (!ik.node_id) continue;
            const existing = ikMap.get(ik.node_id);
            // "partiell=false" gewinnt über "partiell=true" (volle Referenz schlägt partielle)
            if (!existing || (!ik.partiell && existing.partiell)) {
                ikMap.set(ik.node_id, {
                    node_id: ik.node_id,
                    partiell: !!ik.partiell,
                });
            }
        }

        // PK-Array (neues Format: Array<{node_id, pk_id}>)
        const pkArray = Array.isArray(eintrag.pk) ? eintrag.pk : [];
        for (const pk of pkArray) {
            if (pk.node_id) pkSet.add(pk.node_id);
        }

        // Ganze Bereiche (0.74, BR)
        for (const b of Array.isArray(eintrag.bereiche) ? eintrag.bereiche : []) {
            if (!b?.node_id) continue;
            (b.art === "pk" ? pkSet : bereichSet).add(b.node_id);
        }

        // Hinweise: Token-Notation @[Label](lp:uuid), @[Label](lpa:uuid), #[Label](ik:uuid);
        // Leitlinien der Schule (lb/lba, 0.50) werden wie Leitperspektiven `references`.
        const hinweiseText = eintrag.hinweise || "";
        for (const m of hinweiseText.matchAll(
            /@\[[^\]]*\]\((?:lpa|lba|lb):([0-9a-f-]{36})\)/g,
        )) {
            lpSet.add(m[1]);
        }
        for (const m of hinweiseText.matchAll(
            /@\[[^\]]*\]\(lp:([0-9a-f-]{36})\)/g,
        )) {
            lpSet.add(m[1]);
        }
        for (const m of hinweiseText.matchAll(
            /#\[[^\]]*\]\(ik:([0-9a-f-]{36})\)/g,
        )) {
            crossIkSet.add(m[1]);
        }

        // Material: @[Label](node:uuid) → used_with-Kanten
        for (const nodeId of extractNodeTargets(eintrag.material || "")) {
            usedWithSet.add(nodeId);
        }
    }

    return {
        ik: Array.from(ikMap.values()),
        pk: Array.from(pkSet).map((id) => ({ node_id: id })),
        // LP und cross-IK landen beide als 'references'-Kanten
        references: [
            ...Array.from(lpSet).map((id) => ({ node_id: id })),
            ...Array.from(crossIkSet).map((id) => ({ node_id: id })),
            ...Array.from(bereichSet).map((id) => ({ node_id: id })),
        ],
        // Material-Knoten → 'used_with'-Kanten mit via:'material'
        usedWith: Array.from(usedWithSet).map((id) => ({ node_id: id })),
    };
}
