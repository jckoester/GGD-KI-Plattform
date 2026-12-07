// @vitest-environment jsdom
/**
 * Symbole in der Hilfe (Hilfe-Durchsicht Teil D, Schritt 7): gezeichnet nur auf Hilfeseiten,
 * sonst als Wort; kein unbekannter Name in `docs/user`.
 */
import { describe, expect, it } from 'vitest'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { renderMarkdown } from './markdown.js'
import { SYMBOLE, SYMBOL_MUSTER, ohneSymbole } from './hilfe_symbole.js'
import { klartext } from './hilfe_suche.js'

const HILFE = join(import.meta.dirname, '..', '..', '..', 'docs', 'user')

describe('Symbole in der Hilfe', () => {
    it('jeder Name in docs/user ist bekannt', () => {
        const unbekannt = []
        for (const datei of readdirSync(HILFE).filter((n) => n.endsWith('.md'))) {
            for (const m of readFileSync(join(HILFE, datei), 'utf-8').matchAll(SYMBOL_MUSTER)) {
                if (!SYMBOLE[m[1]]) unbekannt.push(`${datei}: ${m[0]}`)
            }
        }
        expect(unbekannt).toEqual([])
    })

    it('auf Hilfeseiten ein Symbol mit Wort für Bildschirmleser', () => {
        const html = renderMarkdown('Eingetragen: {{symbol:voll}}', { dokuLinks: true })
        expect(html).toContain('<svg')
        expect(html).toContain('aria-label="eingetragen"')
        expect(html).toContain('text-light-gr')
    })

    it('im Chat und in Bausteinen nur das Wort', () => {
        const html = renderMarkdown('Stand: {{symbol:fehlt}}')
        expect(html).not.toContain('<svg')
        expect(html).toContain('fehlt')
        expect(html).not.toContain('{{symbol')
    })

    it('unbekannter Name bleibt als Text stehen', () => {
        expect(renderMarkdown('{{symbol:gibtsnicht}}', { dokuLinks: true })).toContain('{{symbol:gibtsnicht}}')
    })

    it('Suchtreffer und Textfassung tragen das Wort', () => {
        expect(ohneSymbole('a {{symbol:teil}} b')).toBe('a teilweise b')
        expect(klartext('{{symbol:bereich}} heißt')).toBe('über den Bereich heißt')
    })
})
