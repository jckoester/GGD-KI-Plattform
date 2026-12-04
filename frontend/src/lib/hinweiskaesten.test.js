// @vitest-environment jsdom
/**
 * Hinweiskästen (BN Schritt 8, E7): GitHub-Schreibweise `> [!NOTE]`, deutsche Namen, Symbol.
 */
import { describe, it, expect } from "vitest"
import { readdirSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { renderMarkdown, HINWEIS_ARTEN } from "./markdown.js"

const DOKU = join(dirname(dirname(dirname(dirname(fileURLToPath(import.meta.url))))), "docs/user")

describe("renderMarkdown: Hinweise", () => {
    it("macht aus [!WARNING] einen Kasten mit Namen und Inhalt", () => {
        const html = renderMarkdown("> [!WARNING]\n> **Achtung, Kosten.** Jeder Versuch kostet.")
        expect(html).toContain('class="hinweis hinweis-warning"')
        expect(html).toContain('role="note"')
        expect(html).toContain("<span>Achtung</span>")
        expect(html).toContain("<strong>Achtung, Kosten.</strong>")
        expect(html).not.toContain("[!WARNING]")
        expect(html).not.toContain("<blockquote")
        expect(html).toContain("<svg")
    })
    it("alle fünf Arten mit deutschem Namen", () => {
        expect(Object.fromEntries(Object.entries(HINWEIS_ARTEN).map(([k, v]) => [k, v.name]))).toEqual({
            NOTE: "Hinweis", TIP: "Tipp", IMPORTANT: "Wichtig", WARNING: "Achtung", CAUTION: "Vorsicht",
        })
    })
    it("ein Zitat ohne Marke bleibt ein Zitat", () => {
        expect(renderMarkdown("> Nur ein Zitat.")).toContain("<blockquote>")
    })
    it("mehrere Absätze und Listen im Kasten", () => {
        const html = renderMarkdown("> [!NOTE]\n> Erster.\n>\n> - eins\n> - zwei")
        expect(html).toContain("<li>eins</li>")
        expect(html).toContain("<p>Erster.</p>")
    })
})

describe("⚠️ die Hilfe schreibt Hinweise so, wie GitHub sie kennt", () => {
    const dateien = readdirSync(DOKU).filter((n) => n.endsWith(".md"))
    for (const datei of dateien) {
        it(datei, () => {
            for (const zeile of readFileSync(join(DOKU, datei), "utf-8").split("\n")) {
                const m = /^>\s*\[!([^\]]*)\](.*)$/.exec(zeile)
                if (!m) continue
                expect(Object.keys(HINWEIS_ARTEN), `unbekannte Art [!${m[1]}]`).toContain(m[1])
                expect(m[2].trim(), `Titel hinter [!${m[1]}] — fett an den Textanfang schreiben`).toBe("")
            }
        })
    }
})

describe("Zeilenumbrüche", () => {
    it("Hilfe: ein Umbruch in der Quelle ist kein <br>, auch im Kasten", () => {
        const html = renderMarkdown("Ein Satz\nläuft weiter.\n\n> [!NOTE]\n> Auch hier\n> weiter.", { dokuLinks: true })
        expect(html).not.toContain("<br")
    })
    it("Chat: ein Umbruch bleibt ein Umbruch", () => {
        expect(renderMarkdown("Zeile eins\nZeile zwei")).toContain("<br")
    })
})
