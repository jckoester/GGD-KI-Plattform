// Ganze Kompetenzbereiche an einem Curriculum-Eintrag (0.74, Päckchen BR).
// `eintrag.bereiche`: [{node_id, nr, art}] mit art "ik" (BP-Kapitel) oder "pk" (PK-Gruppe).
// Der Editor zeigt und entfernt sie, fügt aber keine hinzu — sie kommen über den YAML-Import.

/** Bereiche einer Art mit vollem Titel aus `ls.bereich_refs` (Tooltip). */
export function bereicheVon(eintrag, ls, art) {
    const refs = new Map((ls?.bereich_refs || []).map((r) => [r.node_id, r]));
    return (Array.isArray(eintrag?.bereiche) ? eintrag.bereiche : [])
        .filter((b) => b && (b.art || "ik") === art)
        .map((b) => {
            const ref = refs.get(b.node_id) || {};
            return { ...b, art, nr: ref.nr || b.nr || "", title: ref.title || b.nr || "" };
        });
}

/** Entfernt den Bereich `nodeId` aus `eintrag.bereiche` (am Eintrag selbst, wie der Editor die
 * anderen Spalten ändert); ohne Bereiche fällt das Feld weg. */
export function bereichEntfernen(eintrag, nodeId) {
    const rest = (eintrag.bereiche || []).filter((b) => b.node_id !== nodeId);
    if (rest.length) eintrag.bereiche = rest;
    else delete eintrag.bereiche;
}
