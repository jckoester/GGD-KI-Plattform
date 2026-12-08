import { describe, it, expect } from 'vitest'
import { gleicheSeite } from './navigation.js'

const url = (p) => ({ url: new URL(p, 'http://x') })

describe('gleicheSeite', () => {
  it('erster Aufruf: `from` fehlt oder hat keine Adresse — keine Ausnahme, nicht dieselbe Seite', () => {
    expect(gleicheSeite({ from: null, to: url('/a') })).toBe(false)
    expect(gleicheSeite({ from: { url: null }, to: url('/a') })).toBe(false)
    expect(gleicheSeite({ to: url('/a') })).toBe(false)
    expect(gleicheSeite(null)).toBe(false)
  })
  it('nur Abfrage oder Anker geändert: dieselbe Seite', () => {
    expect(gleicheSeite({ from: url('/a?ansicht=jahr'), to: url('/a?ansicht=einheiten#x') })).toBe(true)
  })
  it('andere Seite', () => {
    expect(gleicheSeite({ from: url('/a'), to: url('/b') })).toBe(false)
  })
})
