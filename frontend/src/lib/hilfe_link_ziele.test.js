/**
 * Jedes „?“ (`HilfeLink`, BN Schritt 7) führt auf eine Seite und einen Anker, die es gibt.
 * Ein umbenannter Abschnitt bräche den Link sonst still — er sähe aus wie ein Weg.
 */
import { describe, it, expect } from "vitest"
import { readdirSync, readFileSync, statSync } from "node:fs"
import { dirname, join, relative } from "node:path"
import { fileURLToPath } from "node:url"
import { helpEintrag } from "./help-nav.js"
import { hilfeText } from "./help-abschnitte.js"
import { zerlege } from "./hilfe_suche.js"

const SRC = dirname(dirname(fileURLToPath(import.meta.url)))

function svelteDateien(dir) {
    return readdirSync(dir).flatMap((n) => {
        const p = join(dir, n)
        if (statSync(p).isDirectory()) return svelteDateien(p)
        return n.endsWith(".svelte") ? [p] : []
    })
}

const verwendungen = svelteDateien(SRC).flatMap((datei) => {
    const text = readFileSync(datei, "utf-8")
    return [...text.matchAll(/<HilfeLink\b[^>]*>/g)].map((m) => ({
        datei: relative(SRC, datei),
        tag: m[0],
        ziel: /\sziel="([^"]+)"/.exec(m[0])?.[1] ?? null,
    }))
})

describe("„?“ in der Oberfläche", () => {
    it("wird verwendet (E4: mindestens fünf Stellen)", () => {
        expect(verwendungen.length).toBeGreaterThanOrEqual(5)
    })
    for (const v of verwendungen) {
        it(`${v.datei}: ${v.ziel ?? v.tag}`, () => {
            expect(v.ziel, "ziel als festen Text angeben").not.toBeNull()
            const [seite, anker = ""] = v.ziel.split("#")
            const eintrag = helpEintrag(seite)
            expect(eintrag, `Hilfeseite „${seite}“ gibt es nicht`).not.toBeNull()
            if (anker) {
                const ids = zerlege(hilfeText(eintrag.file)).map((a) => a.id)
                expect(ids, `Abschnitt „#${anker}“ fehlt in ${eintrag.file}.md`).toContain(anker)
            }
        })
    }
})
