/**
 * Bedienelemente, die erst bei Mausberührung erscheinen, müssen auf Geräten ohne Maus sichtbar sein
 * (Hilfe-Durchsicht Teil D, Schritt 1; F1, Jan 07.12.2026).
 *
 * Tailwind 4 setzt `group-hover:` nur bei `@media (hover: hover)`. Auf einem Tablet blieb ein Knopf mit
 * `opacity-0 group-hover:opacity-100` deshalb unsichtbar — antippbar, aber nicht zu finden (auf dem iPad
 * bestätigt). Jede solche Klasse trägt darum auch `pointer-coarse:opacity-100`.
 */
import { describe, expect, it } from 'vitest'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'

const WURZEL = join(import.meta.dirname, '..')

function dateien(dir) {
    return readdirSync(dir).flatMap((name) => {
        const pfad = join(dir, name)
        if (statSync(pfad).isDirectory()) return dateien(pfad)
        return /\.(svelte|js)$/.test(name) && !name.endsWith('.test.js') ? [pfad] : []
    })
}

const HOVER = /group-hover(?:\/[\w-]+)?:opacity-100/

export function ohneTouch(text) {
    // Klassenlisten grob: Inhalt von "…", '…' und `…`, die opacity-0 und das Hover-Einblenden tragen.
    const funde = []
    for (const m of text.matchAll(/(["'`])([^"'`]*?)\1/gs)) {
        const klassen = m[2]
        if (/\bopacity-0\b/.test(klassen) && HOVER.test(klassen) && !/pointer-coarse:opacity-100/.test(klassen)) {
            funde.push(klassen.replace(/\s+/g, ' ').trim())
        }
    }
    return funde
}

describe('Hover-Knöpfe auf Geräten ohne Maus', () => {
    it('jede nur bei Mausberührung sichtbare Klasse trägt pointer-coarse:opacity-100', () => {
        const funde = []
        for (const pfad of [...dateien(join(WURZEL, 'lib')), ...dateien(join(WURZEL, 'routes'))]) {
            for (const f of ohneTouch(readFileSync(pfad, 'utf-8'))) funde.push(`${pfad.slice(WURZEL.length)}: ${f}`)
        }
        expect(funde).toEqual([])
    })

    it('Gegenprobe: der Wächter erkennt eine fehlende Variante', () => {
        expect(ohneTouch(`class="p-1 opacity-0 group-hover:opacity-100"`)).toHaveLength(1)
        expect(ohneTouch(`class="opacity-0 group-hover/ue:opacity-100"`)).toHaveLength(1)
        expect(ohneTouch(`class="opacity-0 group-hover:opacity-100 pointer-coarse:opacity-100"`)).toEqual([])
    })
})
