import { describe, expect, it, vi, afterEach } from 'vitest'
import { HINWEIS_BILD_TEXT, HINWEIS_TEXT, VORBEREITET_TEXT, anzeige, beginnen, weiter } from './chat_phase.js'
import { streamChat } from './api.js'

const phase = (p, text, werkzeug = null) => ({ type: 'phase', phase: p, text, runde: 1, werkzeug })

describe('Anzeige bis zum ersten Wort (BG)', () => {
  it('vor dem Strom „Antwort wird vorbereitet“, erst nach 0,5 s', () => {
    const z = beginnen(1000)
    expect(anzeige(z, 1400)).toBeNull()
    expect(anzeige(z, 1500)).toEqual({ art: 'vorbereitet', text: VORBEREITET_TEXT, hinweis: null })
    expect(anzeige(weiter(z, { type: 'start' }, 1600), 1600).text).toBe(VORBEREITET_TEXT)
  })
  it('Phasen wechseln, das erste Wort beendet sie, ein neuer Aufruf beginnt eine neue', () => {
    let z = beginnen(0)
    z = weiter(z, phase('denkt', 'Denkt nach'), 1200)
    expect(anzeige(z, 1300).text).toBe('Denkt nach')
    z = weiter(z, phase('werkzeug_laeuft', 'Liest das Curriculum', 'get_curriculum_draft'), 2000)
    expect(anzeige(z, 2100).text).toBe('Liest das Curriculum')
    z = weiter(z, 'Hallo', 3000)
    expect(anzeige(z, 9000)).toBeNull()
    z = weiter(z, phase('werkzeug_vorbereitet', 'Prüft die Änderungen', 'preview_curriculum_operations'), 3100)
    expect(anzeige(z, 3400)).toBeNull()                       // 0,5 s ab dem letzten Wort
    expect(anzeige(z, 3500).text).toBe('Prüft die Änderungen')
    expect(weiter(z, '', 3600)).toBe(z)
    expect(weiter(z, { type: 'kontext' }, 3600)).toBe(z)
  })
  it('Hinweis nach 15 s ohne neues Wort, bei einem Bild nach 45 s', () => {
    let z = weiter(beginnen(0), phase('denkt', 'Denkt nach'), 2000)
    expect(anzeige(z, 14_999).hinweis).toBeNull()
    expect(anzeige(z, 15_000).hinweis).toBe(HINWEIS_TEXT)
    z = weiter(beginnen(0), phase('werkzeug_laeuft', 'Erstellt ein Bild', 'generate_image'), 2000)
    expect(anzeige(z, 30_000).hinweis).toBeNull()
    expect(anzeige(z, 45_000).hinweis).toBe(`${HINWEIS_BILD_TEXT} ${HINWEIS_TEXT}`)
    expect(anzeige(weiter(z, 'Hier', 46_000), 50_000)).toBeNull()
  })
})

describe('streamChat: Ereignis „phase“', () => {
  afterEach(() => vi.restoreAllMocks())
  it('reicht Phase, Text und Werkzeug durch', async () => {
    const teile = [
      'event: phase\ndata: {"phase":"denkt","runde":1,"text":"Denkt nach"}\n\n',
      'event: phase\ndata: {"phase":"werkzeug_laeuft","runde":1,"text":"Erstellt ein Bild","werkzeug":"generate_image"}\n\n',
      'data: {"choices":[{"delta":{"content":"Fertig."}}]}\n\n',
      'data: [DONE]\n\n',
    ].map((t) => new TextEncoder().encode(t))
    global.fetch = vi.fn().mockResolvedValue({
      ok: true, status: 200, headers: new Map(),
      body: { getReader: () => ({ read: async () => (teile.length ? { done: false, value: teile.shift() } : { done: true }) }) },
    })
    const aus = []
    for await (const x of streamChat([{ role: 'user', content: 'x' }])) aus.push(x)
    expect(aus.filter((e) => e?.type === 'phase')).toEqual([
      { type: 'phase', phase: 'denkt', text: 'Denkt nach', runde: 1, werkzeug: null },
      { type: 'phase', phase: 'werkzeug_laeuft', text: 'Erstellt ein Bild', runde: 1, werkzeug: 'generate_image' },
    ])
    expect(aus.filter((e) => typeof e === 'string').join('')).toBe('Fertig.')
  })
})
