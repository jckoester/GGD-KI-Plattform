import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { CHIP_PRAEFIX, chipText } from './hinweis_chip.js'

// Bis 0.88.5 blieben Chips der Leitlinien leer: Die Komponente kannte ihre Farbe, aber nicht
// ihre Beschriftung (Name in `lp_code`, gezeigt wurde `text`).

describe('chipText', () => {
    it('Leitlinie und ihr Aspekt zeigen den Namen', () => {
        expect(chipText({ typ: 'leitlinie', lp_code: 'WE' })).toBe('WE')
        expect(chipText({ typ: 'leitlinie_aspekt', lp_code: 'WE5: Nachhaltigkeit und Sorge für die Erde' }))
            .toBe('▸ WE5: Nachhaltigkeit und Sorge für die Erde')
    })

    it('Leitperspektiven, Fachbezug, Material wie bisher', () => {
        expect(chipText({ typ: 'leitperspektive', lp_code: 'BNE' })).toBe('BNE')
        expect(chipText({ typ: 'leitperspektive_aspekt', lp_code: 'BNE 2' })).toBe('▸ BNE 2')
        expect(chipText({ typ: 'fach_bezug', fach: 'BIO 3.2.3' })).toBe('→ BIO 3.2.3')
        expect(chipText({ typ: 'material', text: 'Arbeitsblatt' })).toBe('🔗 Arbeitsblatt')
        expect(chipText({ text: 'frei' })).toBe('⚙ frei')
    })

    it('kein Typ bleibt mit Namen leer — gleich, wo der Aufrufer ihn übergibt', () => {
        for (const typ of Object.keys(CHIP_PRAEFIX)) {
            for (const feld of ['lp_code', 'text', ...(typ === 'fach_bezug' ? ['fach'] : [])]) {
                expect(chipText({ typ, [feld]: 'Name' }), `${typ}/${feld}`).toContain('Name')
            }
        }
    })

    it('ohne Namen leer, ohne verwaistes Präfix', () => {
        expect(chipText({ typ: 'leitlinie_aspekt' })).toBe('')
    })

    it('jeder Typ der Komponente hat ein Präfix', () => {
        const quelle = readFileSync(new URL('./components/HinweisChip.svelte', import.meta.url), 'utf8')
        const block = quelle.slice(quelle.indexOf('const typeConfig'), quelle.indexOf('const config'))
        const typen = [...block.matchAll(/^ {8}(\w+): \{/gm)].map((m) => m[1])
        expect(typen.length).toBeGreaterThan(5)
        expect(typen.sort()).toEqual(Object.keys(CHIP_PRAEFIX).sort())
    })
})
