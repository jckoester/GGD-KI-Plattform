// @vitest-environment jsdom
import { describe, it, expect } from "vitest"
import { hilfeAusChat } from "./hilfe_link.js"
import { renderMarkdown } from "./markdown.js"

describe("hilfeAusChat", () => {
    it("hängt von=chat vor den Anker", () => {
        expect(hilfeAusChat("/help/profil#budget")).toBe("/help/profil?von=chat#budget")
        expect(hilfeAusChat("/help")).toBe("/help?von=chat")
        expect(hilfeAusChat("/help/chat?x=1")).toBe("/help/chat?x=1&von=chat")
    })
    it("lässt alles andere stehen", () => {
        expect(hilfeAusChat("/helpdesk")).toBe("/helpdesk")
        expect(hilfeAusChat("https://example.org/help")).toBe("https://example.org/help")
        expect(hilfeAusChat("/knowledge/5")).toBe("/knowledge/5")
    })
})

describe("renderMarkdown mit ausChat", () => {
    it("nur Chat-Antworten bekommen den Parameter", () => {
        const md = "[Budget](/help/profil#budget)"
        expect(renderMarkdown(md, { ausChat: true })).toContain('href="/help/profil?von=chat#budget"')
        expect(renderMarkdown(md)).toContain('href="/help/profil#budget"')
    })
})
