import { describe, it, expect } from "vitest"
import { zerlege, suche, suchbestand, falte, ausschnitt, sinnTreffer } from "./hilfe_suche.js"
import { helpNav, sichtbareHilfe } from "./help-nav.js"

const SEITE = `# Profil

Vorspann über das Profil.

## Budget

Dein **Guthaben** wächst jede Woche. Siehe [Nachschlag](#nachschlag).

### Nachschlag aus dem Schultopf

Hol dir einen Wochenbetrag.

\`\`\`
## kein Kopf
\`\`\`

## Inhaltsverzeichnis

- [Chat](chat.md)
`

describe("zerlege", () => {
    it("Vorspann, ## und ###, ohne Codeblock-Kopf und ohne Inhaltsverzeichnis", () => {
        const a = zerlege(SEITE)
        expect(a.map((x) => x.id)).toEqual(["", "budget", "nachschlag-aus-dem-schultopf"])
        expect(a[1].text).toBe("Dein Guthaben wächst jede Woche. Siehe Nachschlag.")
    })
    it("Marke eines Hinweiskastens gehört nicht zum Text", () => {
        const a = zerlege("## Kopf\n\n> [!WARNING]\n> Kostet Geld.")
        expect(a[0].text).toBe("Kostet Geld.")
    })
})

describe("suche", () => {
    const bestand = [
        { seite: "Profil", titel: "Budget", href: "/help/profil#budget", text: "Dein Guthaben wächst." },
        { seite: "Profil", titel: "Nachschlag", href: "/help/profil#n", text: "Mehr Budget aus dem Schultopf." },
        { seite: "Chat", titel: "Für Schüler:innen", href: "/help/chat#s", text: "Nichts zu Geld." },
    ].map((a) => ({ ...a, _titel: falte(a.titel), _text: falte(a.text) }))

    it("Überschrift schlägt Text", () => {
        expect(suche(bestand, "budget").map((t) => t.href)).toEqual(["/help/profil#budget", "/help/profil#n"])
    })
    it("alle Wörter müssen vorkommen", () => {
        expect(suche(bestand, "budget schultopf").map((t) => t.href)).toEqual(["/help/profil#n"])
    })
    it("Umlaute gefaltet, in beide Richtungen", () => {
        expect(suche(bestand, "schueler")).toHaveLength(1)
        expect(suche(bestand, "Schüler")).toHaveLength(1)
    })
    it("ohne Suchwort: null", () => {
        expect(suche(bestand, " x ")).toBeNull()
    })
})

describe("ausschnitt", () => {
    it("markiert den Treffer", () => {
        const teile = ausschnitt("Dein Guthaben wächst jede Woche.", "guthaben")
        expect(teile).toEqual([
            { text: "Dein ", treffer: false },
            { text: "Guthaben", treffer: true },
            { text: " wächst jede Woche.", treffer: false },
        ])
    })
})

describe("die echte Hilfe", () => {
    it("findet den Nachschlag für Schüler:innen", () => {
        const t = suche(suchbestand(sichtbareHilfe(["student"])), "Nachschlag")
        expect(t[0].href).toBe("/help/profil#nachschlag-aus-dem-schultopf")
    })
    it("Schüler:innen finden keine Seite für Lehrkräfte", () => {
        const lehrkraft = helpNav.filter((e) => e.fuer).map((e) => e.path)
        const t = suche(suchbestand(sichtbareHilfe(["student"])), "Curriculum", 200)
        expect(t.some((x) => lehrkraft.some((p) => x.href.startsWith(p + "#") || x.href === p))).toBe(false)
    })
})

describe("sinnTreffer", () => {
    it("ohne Doppelte, Seite und Abschnitt aus dem Titel", () => {
        const liste = [
            { titel: "Profil & Einstellungen › Budget › Mehr Budget bekommen", pfad: "/help/profil#mehr-budget-bekommen" },
            { titel: "Profil & Einstellungen › Budget", pfad: "/help/profil#budget" },
            { titel: "Chat", pfad: "/help/chat" },
        ]
        expect(sinnTreffer(liste, [{ href: "/help/profil#budget" }])).toEqual([
            { seite: "Profil & Einstellungen", titel: "Budget › Mehr Budget bekommen", href: "/help/profil#mehr-budget-bekommen" },
            { seite: "Chat", titel: "Chat", href: "/help/chat" },
        ])
    })
})
