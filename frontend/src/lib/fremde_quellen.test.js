// @vitest-environment jsdom
/**
 * Fremde Bilder im angezeigten Text werden nicht geladen (Hilfe-Durchsicht Teil D, Schritt 10).
 * Anlass: `![Testbild](https://image.pollinations.ai/prompt/…)` in einer Modellantwort.
 */
import { describe, expect, it } from 'vitest'
import { renderMarkdown } from './markdown.js'
import { istFremd } from './fremde_quellen.js'
import { sanitizeSvg } from './serverRender.js'

const POLLINATIONS = 'https://image.pollinations.ai/prompt/Ein%20Testbild?width=1024&height=1024'

describe('fremde Quellen', () => {
    it('ein fremdes Markdown-Bild wird ein Link, kein <img>', () => {
        const html = renderMarkdown(`Hier ist dein Bild:\n\n![Testbild](${POLLINATIONS})`)
        expect(html).not.toMatch(/<img/)
        expect(html).toContain('Externes Bild — nicht geladen: Testbild')
        expect(html).toContain('href="https://image.pollinations.ai/')
        expect(html).toContain('rel="noopener noreferrer"')
    })

    it('auch als rohes HTML und protokollrelativ', () => {
        expect(renderMarkdown('<img src="https://fremd.example/x.png" alt="x">')).not.toMatch(/<img/)
        expect(renderMarkdown('<img src="//fremd.example/x.png">')).not.toMatch(/<img/)
        expect(renderMarkdown('<img src="/a.png" srcset="https://fremd.example/x.png 2x">')).not.toContain('fremd.example')
    })

    it('eigene Bilder bleiben', () => {
        expect(renderMarkdown('![Bild](/api/images/123)')).toMatch(/<img[^>]+src="\/api\/images\/123"/)
        expect(renderMarkdown('![Abb](/help-images/chat/eingabefeld.png)', { dokuLinks: true })).toMatch(/<img/)
        expect(renderMarkdown('![x](data:image/png;base64,iVBORw0KGgo=)')).toMatch(/<img/)
    })

    it('Links bleiben Links', () => {
        expect(renderMarkdown('[Quelle](https://example.org)')).toContain('href="https://example.org"')
    })

    it('auch in Diagrammen und Abbildungen (SVG)', () => {
        const svg = sanitizeSvg('<svg xmlns="http://www.w3.org/2000/svg"><image href="https://fremd.example/x.png"/><use href="#a"/></svg>')
        expect(svg).not.toContain('fremd.example')
        expect(svg).toContain('href="#a"')
    })

    it('istFremd', () => {
        expect(istFremd('https://fremd.example/a.png')).toBe(true)
        expect(istFremd('//fremd.example/a.png')).toBe(true)
        expect(istFremd('/api/images/1')).toBe(false)
        expect(istFremd('bild.png')).toBe(false)
        expect(istFremd('data:image/png;base64,xx')).toBe(false)
        expect(istFremd(`${location.origin}/api/images/1`)).toBe(false)
    })
})
