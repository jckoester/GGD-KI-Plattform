/**
 * Parser und Serializer für die Material-Token-Notation.
 *
 * Token-Notation: @[<Label>](node:<uuid>)
 * Alles andere:   unveränderter Freitext
 */

const NODE_TOKEN = /@\[([^\]]*)\]\(node:([0-9a-f-]{36})\)/g

/**
 * Zerlegt einen Material-Text in Parts.
 * @param {string} text
 * @returns {Array<{kind:'text'|'node', label:string, node_id:string|null, raw:string}>}
 */
export function parseMaterial(text) {
    if (!text) return []
    const parts = []
    let last = 0
    for (const m of text.matchAll(NODE_TOKEN)) {
        if (m.index > last) {
            parts.push({ kind: 'text', label: text.slice(last, m.index), node_id: null, raw: text.slice(last, m.index) })
        }
        parts.push({ kind: 'node', label: m[1], node_id: m[2], raw: m[0] })
        last = m.index + m[0].length
    }
    if (last < text.length) {
        parts.push({ kind: 'text', label: text.slice(last), node_id: null, raw: text.slice(last) })
    }
    return parts
}

/**
 * Baut aus einem Parts-Array wieder einen String zusammen.
 * @param {Array<{kind:string, label:string, node_id:string|null}>} parts
 * @returns {string}
 */
export function serializeMaterial(parts) {
    return parts.map(p => {
        if (p.kind === 'node') return `@[${p.label}](node:${p.node_id})`
        return p.label ?? p.raw ?? ''
    }).join('')
}

/**
 * Extrahiert Kanten-Ziel-UUIDs aus einem Material-Text.
 * @param {string} text
 * @returns {string[]}
 */
export function extractNodeTargets(text) {
    if (!text) return []
    return [...text.matchAll(/@\[[^\]]*\]\(node:([0-9a-f-]{36})\)/g)].map(m => m[1])
}

// ── Welche Knotentypen als Material auswählbar sind ──────────────────────────

import { CONTENT_TYPES } from "$lib/taxonomy.js"
import { auswaehlbareTypen } from "$lib/knotentypen.js"

/**
 * Typen, die zwar in denselben Kategorien liegen, aber kein Material sind.
 *
 * `unterrichtsstunde`/`unterrichtseinheit` sind **Planungsobjekte** — eine
 * Unterrichtsstunde als „Material" einer Lernsequenz zu verlinken wäre begrifflich schief.
 * `schuelertext`/`schuelerpraesentation`/`lernplan`/`feedback_text` sind personenbezogen
 * und haben im Curriculum nichts verloren, das dauerhaft und fachschaftsweit sichtbar ist.
 *
 * ⚠️ `lernplan` kam mit AP8 dazu — nicht weil sich die Einordnung geändert hätte, sondern
 * weil der Typ bis dahin ruhte und `auswaehlbareTypen` ihn ohnehin aussortierte. Das
 * Wecken der vier Schüler-Artefakte hätte ihn sonst stillschweigend zum Material gemacht.
 *
 * `strukturierung` steht bewusst **nicht** hier: Der Typ ist rollenoffen — eine Lehrkraft
 * darf eine Mindmap für ihre Klasse anlegen, und die ist dann legitimes Material.
 */
const KEIN_MATERIAL = new Set([
    "unterrichtsstunde",
    "unterrichtseinheit",
    "schuelertext",
    "schuelerpraesentation",
    "lernplan",
    "feedback_text",
    // Hilfe-Abschnitte (0.69, BI) erklären die Plattform, sie sind kein Unterrichtsmaterial.
    "hilfe_abschnitt",
])

/**
 * Auswählbare Material-Typen für Curriculum-Editor und Stundenentwurf.
 *
 * Aus der generierten Taxonomie abgeleitet statt von Hand gepflegt: Ein neuer
 * Dokument- oder Artefakt-Typ in der Taxonomie ist damit automatisch
 * auswählbar, ohne dass jemand daran denken muss.
 *
 * **Nicht** dabei ist die Kategorie `knowledge` — Bildungsplan-Kompetenzen,
 * Leitperspektiven, Methoden, Sozialformen und Operatoren haben eigene Auswahlfelder.
 * Sie hier nochmals anzubieten, führte zu zwei Wegen für dieselbe Verknüpfung.
 */
export const MATERIAL_CONTENT_TYPES = auswaehlbareTypen([
    ...(CONTENT_TYPES.document ?? []),
    ...(CONTENT_TYPES.artifact ?? []),
    ...(CONTENT_TYPES.concept ?? []),
]).filter((t) => !KEIN_MATERIAL.has(t))
