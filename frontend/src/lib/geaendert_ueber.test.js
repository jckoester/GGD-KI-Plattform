import { describe, expect, it } from 'vitest'
import { geaendertText } from './geaendert_ueber.js'

describe('geaendertText', () => {
  it('nennt Programm und Zeitpunkt', () => {
    const t = geaendertText({ programm: 'Claude', am: '2026-12-01T09:30:00+01:00' })
    expect(t).toMatch(/^Geändert über Claude am 1\.12\.2026 um \d\d:\d\d\./)
    expect(t).toContain('Verlauf des Planers')
  })
  it('ohne Angaben', () => {
    expect(geaendertText(null)).toBe('')
    expect(geaendertText({})).toMatch(/^Geändert über ein KI-Programm\. /)
  })
})
