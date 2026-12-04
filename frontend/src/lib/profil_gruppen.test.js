import { describe, it, expect } from "vitest"
import { PROFIL_GRUPPEN, sichtbareGruppen, aktiveGruppe } from "./profil_gruppen.js"

describe("sichtbareGruppen", () => {
    it("Schüler:innen sehen „Verbindungen“ nicht", () => {
        expect(sichtbareGruppen(["student"]).map((g) => g.id)).toEqual(["budget", "darstellung", "chat", "daten"])
        expect(sichtbareGruppen(undefined).map((g) => g.id)).not.toContain("verbindungen")
    })
    it("Lehrkräfte und Admins sehen alle", () => {
        expect(sichtbareGruppen(["teacher"])).toEqual(PROFIL_GRUPPEN)
        expect(sichtbareGruppen(["admin"])).toEqual(PROFIL_GRUPPEN)
    })
})

describe("aktiveGruppe", () => {
    const oben = [{ id: "a", top: 100 }, { id: "b", top: 500 }, { id: "c", top: 900 }]
    it("oben auf der Seite die erste", () => {
        expect(aktiveGruppe(oben, 60, false)).toBe("a")
    })
    it("die letzte, deren Anfang die Grenze erreicht hat", () => {
        expect(aktiveGruppe([{ id: "a", top: -400 }, { id: "b", top: 40 }, { id: "c", top: 400 }], 60, false)).toBe("b")
    })
    it("ganz unten die letzte, auch wenn sie nicht nach oben kommt", () => {
        expect(aktiveGruppe(oben, 60, true)).toBe("c")
    })
    it("ohne Gruppen nichts", () => {
        expect(aktiveGruppe([], 60, false)).toBe("")
    })
})
