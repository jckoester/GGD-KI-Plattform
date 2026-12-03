/**
 * Hilfe-Links aus dem Chat tragen ihre Herkunft (Päckchen BN, Schritt 5, Variante a).
 *
 * Sie öffnen in einem neuen Tab (seit 0.69, `markdown.js`); der Chat bleibt im alten offen.
 * Die Hilfe erkennt am Parameter `von=chat`, dass sie das sagen soll — nicht an
 * `document.referrer`, den `noreferrer` ohnehin leert.
 */
const HILFE = /^(\/help(?:\/[^?#]*)?)(\?[^#]*)?(#.*)?$/

/** `/help/profil#budget` → `/help/profil?von=chat#budget`; andere Adressen bleiben. */
export function hilfeAusChat(href) {
    const m = HILFE.exec(String(href ?? ''))
    if (!m) return href
    const [, pfad, suche = '', anker = ''] = m
    const p = new URLSearchParams(suche.slice(1))
    p.set('von', 'chat')
    return `${pfad}?${p}${anker}`
}
