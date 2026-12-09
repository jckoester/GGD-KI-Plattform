/**
 * Wächter: kein Leerraum am Rand eines `{#if}`-Blocks, wenn er sichtbar sein soll.
 *
 * Svelte 5 streicht Leerraum am Anfang und Ende eines Blocks. Aus `{#if a} · {b}{/if}` wird
 * „·b“, aus `{regel} {/if}In den Ferien` „dazu.In den Ferien“ (Fund der Bildschirmfotos,
 * 09.12.2026: Budget-Hinweis im Profil, Chat-Trenner „chat-standard·Assistent“, Zustimmung
 * „KI-Programme— immer“). Gewollter Leerraum steht als Ausdruck da: `{" · "}`, `{" ("}`.
 *
 * Geprüft werden Blöcke auf **einer** Zeile — mehrzeilige Blöcke rücken nur ein, dort ist der
 * Leerraum gewollt weg.
 */
import { describe, expect, it } from "vitest"
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join, relative } from "node:path"

const SRC = join(import.meta.dirname, "..")

function svelteDateien(verzeichnis) {
    return readdirSync(verzeichnis).flatMap((name) => {
        const pfad = join(verzeichnis, name)
        if (statSync(pfad).isDirectory()) return svelteDateien(pfad)
        return name.endsWith(".svelte") ? [pfad] : []
    })
}

/** Ohne Kommentare und ohne Skript- und Style-Teil — nur, was gerendert wird. */
function vorlage(quelle) {
    return quelle
        .replace(/<script[\s\S]*?<\/script>/g, (m) => m.replace(/[^\n]/g, ""))
        .replace(/<style[\s\S]*?<\/style>/g, (m) => m.replace(/[^\n]/g, ""))
        .replace(/<!--[\s\S]*?-->/g, (m) => m.replace(/[^\n]/g, ""))
}

/** Blockkopf (`{#if …}`, `{:else …}`) gefolgt von Leerraum und Text — oder Leerraum vor `{/if}`/`{:else}`. */
const AM_ANFANG = /\{(?:#if|:else)\b[^{}\n]*\}( +)(?=[^\s{<])/
const AM_ENDE = /[^\s>]( +)\{(?:\/if|:else)\b/

export function fundstellen(text) {
    return text.split("\n").flatMap((zeile, i) => {
        const einzeilig = /\{#if\b/.test(zeile) && /\{\/if\}/.test(zeile)
        return einzeilig && (AM_ANFANG.test(zeile) || AM_ENDE.test(zeile)) ? [`${i + 1}: ${zeile.trim()}`] : []
    })
}

describe("Leerraum am Rand von Blöcken", () => {
    it("erkennt die Fälle aus dem Fund", () => {
        expect(fundstellen("{#if regel}{regel} {/if}In den Ferien")).toHaveLength(1)
        expect(fundstellen("{x}{#if y} · {y}{/if}")).toHaveLength(1)
        expect(fundstellen("{x}{#if y}{\" · \"}{y}{/if}")).toEqual([])
        expect(fundstellen("{#if a}<b>fett</b>{/if}")).toEqual([])
    })

    it("keine Stelle in den Svelte-Dateien", () => {
        const treffer = svelteDateien(SRC).flatMap((pfad) =>
            fundstellen(vorlage(readFileSync(pfad, "utf8"))).map((f) => `${relative(SRC, pfad)}:${f}`))
        expect(treffer).toEqual([])
    })
})
