/**
 * Die Gruppen der Profilseite (Profilseite aufräumen, 04.12.2026): Anker, Titel, für wen.
 *
 * Eine Quelle für die Sprunglinks oben (`ProfilNavigation`) und den Wächter
 * `profil_gruppen.test.js`, der prüft, dass jede Gruppe hier auch auf der Seite steht.
 * Die Icons stehen an der Seite selbst (`ProfilGruppe icon=…`), damit dieses Modul ohne
 * Svelte-Komponenten auskommt; die Navigation zeigt nur Text.
 */
export const PROFIL_GRUPPEN = [
    { id: 'budget', titel: 'Budget und Kosten' },
    { id: 'darstellung', titel: 'Darstellung' },
    { id: 'chat', titel: 'Chat' },
    { id: 'verbindungen', titel: 'Verbindungen', nurLehrkraefte: true },
    { id: 'daten', titel: 'Daten und Konto' },
]

/** Die Gruppen, die diese Rollen sehen. Admins zählen als Lehrkräfte. */
export function sichtbareGruppen(rollen) {
    const lehrkraft = (rollen ?? []).some((r) => r === 'teacher' || r === 'admin')
    return PROFIL_GRUPPEN.filter((g) => !g.nurLehrkraefte || lehrkraft)
}

/**
 * Welche Gruppe ist gerade dran? Die letzte, deren Anfang die `grenze` (Unterkante der
 * Navigation) erreicht hat. Ganz unten die letzte, auch wenn sie zu kurz ist, um nach oben zu
 * kommen. `oben`: Liste `{ id, top }` in Seitenreihenfolge.
 */
export function aktiveGruppe(oben, grenze, ganzUnten) {
    if (!oben.length) return ''
    if (ganzUnten) return oben.at(-1).id
    let id = oben[0].id
    for (const g of oben) {
        if (g.top > grenze) break
        id = g.id
    }
    return id
}
