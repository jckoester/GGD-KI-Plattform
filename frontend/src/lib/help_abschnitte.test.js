/**
 * Sprungmarken der Hilfe (BN Schritt 3): Jede Marke im Verzeichnis muss auf eine
 * Überschrift im Text zeigen — sonst sieht sie aus wie ein Weg und führt nirgendwohin.
 */
import { describe, it, expect } from "vitest"
import { marked } from "marked"
import { ueberschriftId } from "./markdown.js"
import { helpNav } from "./help-nav.js"
import { abschnitteAus, abschnitteDerSeite, hilfeText } from "./help-abschnitte.js"

describe("abschnitteAus", () => {
    it("nimmt nur ##, ohne Hervorhebung, nicht aus Codeblöcken", () => {
        const md = [
            "# Titel",
            "## Erster **Teil**",
            "### Unterteil",
            "```bash",
            "## kein Kopf",
            "```",
            "## Zugangstoken (nur Lehrkräfte)",
        ].join("\n")
        expect(abschnitteAus(md)).toEqual([
            { id: "erster-teil", titel: "Erster Teil" },
            { id: "zugangstoken-nur-lehrkräfte", titel: "Zugangstoken (nur Lehrkräfte)" },
        ])
    })
    it("leerer Text: keine Abschnitte", () => {
        expect(abschnitteAus(undefined)).toEqual([])
    })
})

describe("⚠️ jede Sprungmarke trifft eine Überschrift der echten Hilfe", () => {
    for (const e of helpNav) {
        it(e.file, () => {
            const text = hilfeText(e.file)
            expect(text).toBeTruthy()
            const imText = marked
                .lexer(text)
                .filter((t) => t.type === "heading" && t.depth === 2)
                .map((t) => ueberschriftId(t.text))
            expect(abschnitteDerSeite(e.file).map((a) => a.id)).toEqual(imText)
        })
    }
})
