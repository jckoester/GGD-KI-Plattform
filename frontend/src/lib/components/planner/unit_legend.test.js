import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'

// Fund 08.12.2026: „Stunden gesamt“ stand über `total_slots` — der Zahl der Termine. Eine Doppelstunde
// ist ein Termin, aber zwei Stunden; die Balken der Einheiten zählen Stunden.
describe('Legende der Einheiten zählt Stunden', () => {
  const quelle = readFileSync(new URL('./UnitLegend.svelte', import.meta.url), 'utf8')
  it('Gesamt und offen aus den Stunden-Feldern der Bilanz', () => {
    expect(quelle).toContain('balance.stunden_gesamt')
    expect(quelle).toContain('balance.stunden_unzugewiesen')
    expect(quelle).not.toMatch(/balance\.(total_slots|unzugewiesen)\b/)
  })
})
