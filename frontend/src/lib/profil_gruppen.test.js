/**
 * Gruppen der Profilseite und ihr Wächter (Profilseite aufräumen, Schritte 4 und 6, 04.12.2026).
 *
 * Der Wächter liest den Quelltext der Seite: Jede Gruppe aus `PROFIL_GRUPPEN` steht dort mit
 * Icon, Titel und Anker (sonst führt ein Sprunglink ins Leere), jede Einstellung hat über
 * `ProfilAbschnitt` ein Icon und eine einheitliche Überschrift. Kleine Zwischenköpfe im Budget
 * („Nachschlag“, „Budget aufbuchen lassen“) und in der SSO-Diagnose bleiben bewusst `h3` ohne
 * Icon (E3).
 */
import { describe, it, expect } from "vitest"
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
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

const SRC = dirname(dirname(fileURLToPath(import.meta.url)))
const lies = (pfad) => readFileSync(join(SRC, pfad), "utf8")
const seite = lies("routes/(app)/profile/+page.svelte")

describe("⚠️ Wächter: Aufbau der Profilseite", () => {
    const gruppenAufSeite = [...seite.matchAll(/<ProfilGruppe\s+([^>]*)>/g)].map((m) => ({
        icon: /icon=\{(\w+)\}/.exec(m[1])?.[1],
        titel: /titel="([^"]+)"/.exec(m[1])?.[1],
        id: /\bid="([^"]+)"/.exec(m[1])?.[1],
    }))

    it("jede Gruppe der Navigation steht auf der Seite, in derselben Reihenfolge und mit Icon", () => {
        expect(gruppenAufSeite.map(({ id, titel }) => ({ id, titel })))
            .toEqual(PROFIL_GRUPPEN.map(({ id, titel }) => ({ id, titel })))
        for (const g of gruppenAufSeite) expect(g.icon, g.id).toBeTruthy()
    })

    it("Gruppen nur für Lehrkräfte stehen auch auf der Seite nur für Lehrkräfte", () => {
        for (const g of PROFIL_GRUPPEN.filter((x) => x.nurLehrkraefte)) {
            const davor = seite.slice(0, seite.indexOf(`id="${g.id}"`)).trimEnd().split("\n").slice(-2).join("\n")
            expect(davor, g.id).toContain("{#if $user?.roles?.includes('teacher')}")
        }
    })

    it("jede Einstellung hat ein Icon und einen Titel", () => {
        const abschnitte = [...seite.matchAll(/<ProfilAbschnitt\s+([^>]*)>/g)].map((m) => m[1])
        expect(abschnitte.length, "Suchmuster greift nicht mehr?").toBeGreaterThanOrEqual(13)
        for (const a of abschnitte) {
            expect(a, a).toMatch(/icon=\{\w+\}/)
            expect(a, a).toMatch(/titel="[^"]+"/)
        }
    })

    it("Überschriften entstehen über die Komponenten, nicht von Hand", () => {
        // `h2` nur über `ProfilGruppe`, Einstellungen nur über `ProfilAbschnitt`. Die Quittung
        // stand vor dem Aufräumen zehnmal kopiert in den Überschriften.
        expect(seite).not.toMatch(/<h2[\s>]/)
        expect(seite).not.toMatch(/quittung === "/)
        for (const datei of ["lib/components/BevorzugteModelle.svelte", "lib/components/Zugangstoken.svelte"]) {
            expect(lies(datei), datei).not.toMatch(/<h[23][\s>]/)
        }
    })

    it("Gruppe und Einstellung tragen ihre Überschrift auf der richtigen Ebene", () => {
        expect(lies("lib/components/ProfilGruppe.svelte")).toMatch(/<h2[\s>]/)
        expect(lies("lib/components/ProfilAbschnitt.svelte")).toMatch(/<h3[\s>]/)
    })
})
