import { describe, expect, it } from 'vitest'

import { befundText, kurzdatum } from './ueberhang_hinweis.js'

describe('Überhang-Hinweis', () => {
  it('setzt nach dem Datum keinen zweiten Punkt', () => {
    const t = befundText({ titel: 'Stoffmenge - Mol', ueberhang: 2, fixpunkt_datum: '2027-07-01' })
    expect(t).toBe('UE „Stoffmenge - Mol“ hat 2 Stunden Überhang bis zur Klassenarbeit am 1.7.')
    expect(t).not.toMatch(/\.\.$/)
  })

  it('ohne Klassenarbeit endet der Satz mit einem Punkt, Einzahl für eine Stunde', () => {
    expect(befundText({ titel: 'Redox', ueberhang: 1, fixpunkt_datum: null })).toBe('UE „Redox“ hat 1 Stunde Überhang.')
  })

  it('Kurzdatum ohne führende Nullen', () => {
    expect(kurzdatum('2027-06-08')).toBe('8.6.')
    expect(kurzdatum(null)).toBe('')
  })
})
