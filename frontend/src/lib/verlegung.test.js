import { describe, it, expect } from 'vitest'
import { datumKurz } from './verlegung.js'

describe('datumKurz', () => {
  it('schreibt das Datum ohne führende Nullen', () => {
    expect(datumKurz('2027-04-03')).toBe('3.4.2027')
    expect(datumKurz('')).toBe('')
  })
})
