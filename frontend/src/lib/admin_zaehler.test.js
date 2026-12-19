/**
 * Zahlen an den Admin-Einträgen (Päckchen BK, Schritt 3): eine Marken-Komponente, eine Farbe je
 * Art, ein Ort zum Laden, und jede Zahl in Seitenleiste **und** Nutzermenü.
 */
import { describe, expect, it, vi } from "vitest"
import { readFileSync } from "node:fs"
import { join } from "node:path"

vi.mock("$lib/api.js", () => ({}))

const { ZAEHLER_FARBE, markenFarbe } = await import("./stores/adminZaehler.js")

const KOMPONENTEN = join(import.meta.dirname, "components")
const lies = (name) => readFileSync(join(KOMPONENTEN, name), "utf8")

describe("Farbe je Art", () => {
    it("Krise rot, laufend und Feedback blau, Betrieb und Freigabe gelb", () => {
        expect(ZAEHLER_FARBE).toEqual({
            krise: "rot", laufend: "blau", feedback: "blau", betrieb: "gelb", freigabe: "gelb",
        })
        expect(markenFarbe("krise")).toContain("text-light-re")
        expect(markenFarbe("feedback")).toContain("text-light-bl")
        expect(markenFarbe("freigabe")).toContain("text-light-ye")
    })

    it("eine unbekannte Art ist ein Fehler", () => {
        expect(() => markenFarbe("rueckmeldung")).toThrow(/Unbekannte Art/)
    })
})

describe("eine Regel für die Zahlen", () => {
    const sidebar = lies("AdminSidebar.svelte")
    const menue = lies("UserMenu.svelte")

    it("Seitenleiste und Nutzermenü bauen keine Marke von Hand", () => {
        for (const quelle of [sidebar, menue]) {
            expect(quelle).not.toMatch(/px-1\.5 py-0\.5 rounded-full/)
        }
    })

    it.each(["krise", "betrieb", "feedback", "freigabe"])("Art %s steht in Seitenleiste und Nutzermenü", (art) => {
        expect(sidebar).toContain(`art="${art}"`)
        expect(menue).toContain(`art="${art}"`)
    })

    it("die Seitenleiste lädt keine Zähler selbst — das tut das Layout", () => {
        expect(sidebar).not.toMatch(/onMount\(refresh(Feedback|Betrieb|Crisis|Pending)/)
        for (const layout of ["routes/(app)/+layout.svelte", "routes/(admin)/+layout.svelte"]) {
            expect(readFileSync(join(import.meta.dirname, "..", layout), "utf8")).toContain("ladeAdminZaehler()")
        }
    })
})
