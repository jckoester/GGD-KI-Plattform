/**
 * Beschriftung der Hinweis-Chips (`components/HinweisChip.svelte`).
 *
 * Bis 0.88.5 kannte die Komponente Farben für die Leitlinien der Schule (`leitlinie`,
 * `leitlinie_aspekt`, seit 0.50), aber keine Beschriftung: Der Name kam in `lp_code`, gezeigt
 * wurde `text` — der Chip blieb leer. Deshalb hier eine Regel für alle Typen statt einer
 * Liste je Typ. Wächter: `hinweis_chip.test.js`.
 */

/** Präfix je Typ; unbekannte Typen gelten als `didaktik`. */
export const CHIP_PRAEFIX = {
    gs_bezug: 'GS',
    mint: 'MINT',
    fach_bezug: '→',
    leitperspektive: '',
    leitperspektive_aspekt: '▸',
    leitlinie: '',
    leitlinie_aspekt: '▸',
    didaktik: '⚙',
    material: '🔗',
}

/**
 * Text des Chips: Präfix und Name. Der Name steht je nach Aufrufer in `fach` (Fachbezug),
 * `lp_code` (Leitperspektiven und Leitlinien) oder `text`.
 */
export function chipText({ typ = 'didaktik', text = '', fach = null, lp_code = null } = {}) {
    const praefix = CHIP_PRAEFIX[typ] ?? CHIP_PRAEFIX.didaktik
    const name = (typ === 'fach_bezug' && fach) || lp_code || text || ''
    if (!name) return ''
    return praefix ? `${praefix} ${name}` : name
}
