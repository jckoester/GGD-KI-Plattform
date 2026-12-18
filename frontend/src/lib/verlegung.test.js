import { describe, it, expect } from 'vitest'
import { zielEingabeFehler, datumKurz } from './verlegung.js'

describe('zielEingabeFehler', () => {
  it('verlangt einen Termin', () => {
    expect(zielEingabeFehler({ datum: '', stunde: 3 })).toBe('Bitte einen Termin wählen.')
  })
  it('verlangt eine Stunde ab 1', () => {
    expect(zielEingabeFehler({ datum: '2027-04-13', stunde: '' })).toBe('Bitte eine Stunde ab 1 angeben.')
    expect(zielEingabeFehler({ datum: '2027-04-13', stunde: 0 })).toBe('Bitte eine Stunde ab 1 angeben.')
    expect(zielEingabeFehler({ datum: '2027-04-13', stunde: 2.5 })).toBe('Bitte eine Stunde ab 1 angeben.')
  })
  it('lässt eine vollständige Eingabe durch', () => {
    expect(zielEingabeFehler({ datum: '2027-04-13', stunde: '3' })).toBeNull()
  })
})

describe('datumKurz', () => {
  it('schreibt das Datum ohne führende Nullen', () => {
    expect(datumKurz('2027-04-03')).toBe('3.4.2027')
    expect(datumKurz('')).toBe('')
  })
})
