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
 * Wo die Leselinie steht, an der `aktiveGruppe` misst. Normalerweise ein Viertel unter der
 * Navigation. Auf der letzten Bildschirmhöhe wandert sie mit dem Scrollen bis an den unteren
 * Rand — so kommt jede Gruppe einmal dran, auch kurze am Ende, die nie bis nach oben scrollen
 * (BU-Durchgang 05.12.: „Chat“ wurde nie markiert, weil vorher schon „ganz unten“ galt).
 * `grenze`: Unterkante der Navigation, `unten`: Unterkante des Rahmens, `rest`: wie weit sich
 * noch scrollen lässt.
 */
export function leseLinie(grenze, unten, rest) {
    const hoehe = Math.max(unten - grenze, 0)
    const ruhe = grenze + hoehe / 4
    if (rest >= hoehe) return ruhe
    return Math.max(ruhe, unten - rest)
}

/**
 * Welche Gruppe ist gerade dran? Die letzte, deren Anfang die Leselinie erreicht hat (Liste
 * `{ id, top }` in Seitenreihenfolge), oben auf der Seite die erste.
 */
export function aktiveGruppe(oben, linie) {
    if (!oben.length) return ''
    let id = oben[0].id
    for (const g of oben) {
        if (g.top > linie) break
        id = g.id
    }
    return id
}
