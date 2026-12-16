// Wächter für die Inhaltsrichtlinie (BX Teil 1). SvelteKit schickt die Richtlinie aus
// kit.csp als Antwortkopf; nginx setzt keine eigene (Wächter in backend/tests/unit/test_csp_vorlage.py).
import { describe, it, expect } from 'vitest'
import config from '../../svelte.config.js'

describe('Inhaltsrichtlinie (kit.csp)', () => {
	const csp = config.kit.csp
	const d = csp.directives

	it('arbeitet mit Hashes für das Startskript', () => {
		expect(csp.mode).toBe('hash')
	})

	it('erlaubt Skripte nur von der eigenen Adresse', () => {
		expect(d['script-src']).toEqual(['self'])
		expect(d['default-src']).toEqual(['self'])
	})

	it('erlaubt Stile von der eigenen Adresse und inline (Svelte-Attribute)', () => {
		expect(d['style-src']).toEqual(['self', 'unsafe-inline'])
	})

	it('nennt Bilder nur eigene, data: und blob:', () => {
		expect(d['img-src']).toEqual(['self', 'data:', 'blob:'])
	})

	it('verbietet Einbettung, Objekte und fremde Formularziele', () => {
		expect(d['frame-ancestors']).toEqual(['none'])
		expect(d['object-src']).toEqual(['none'])
		expect(d['base-uri']).toEqual(['self'])
		expect(d['form-action']).toEqual(['self'])
	})
})
