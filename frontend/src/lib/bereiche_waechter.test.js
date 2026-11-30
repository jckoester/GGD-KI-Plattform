// Wächter (0.74, Päckchen BR): Wer im Frontend die Kompetenzen eines Curriculum-Eintrags liest
// (`eintraege` und `.ik`), kennt auch die ganzen Bereiche (`bereiche`) — oder steht mit Grund in
// OHNE_BEREICHE. Sonst übergeht ein neuer Leser sie still; der Editor löschte beim Speichern
// ihre Kanten.
import { describe, expect, it } from 'vitest'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative, resolve } from 'node:path'

const SRC = resolve(__dirname, '..')

const OHNE_BEREICHE = {
  'routes/(app)/knowledge/curriculum/[id]/edit/+page.svelte':
    'liest nur `derived.ik` aus `curriculum_kanten.js`, das die Bereiche kennt',
}

function dateien(dir) {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n)
    if (statSync(p).isDirectory()) return dateien(p)
    return /\.(js|svelte)$/.test(n) && !/\.test\.js$/.test(n) ? [p] : []
  })
}

describe('Bereiche-Wächter', () => {
  it('jeder Leser von eintraege[].ik kennt bereiche', () => {
    const offen = dateien(SRC)
      .map((p) => [relative(SRC, p), readFileSync(p, 'utf8')])
      .filter(([, t]) => t.includes('eintraege') && /\.ik\b/.test(t) && !/bereiche|bereicheVon|BereichChips/.test(t))
      .map(([n]) => n)
      .filter((n) => !(n in OHNE_BEREICHE))
    expect(offen).toEqual([])
  })
})
