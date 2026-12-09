import { readFileSync } from "node:fs"
import { join } from "node:path"
import { describe, expect, it } from "vitest"

import { ROLLEN, rolleText } from "./rollen.js"

describe("Rollen in der Oberfläche", () => {
  it("beschriftet jede Rolle deutsch", () => {
    expect(rolleText("student")).toBe("Schüler:in")
    expect(rolleText("review")).toBe("Krisenteam")
    expect(rolleText("unbekannt")).toBe("unbekannt")
    expect(rolleText(null)).toBe("")
  })

  it("kennt jede vergebbare Rolle des Backends", () => {
    // Fehlt eine, fehlt sie im Filter unter Nutzer & Sitzungen (bis 09.12.2026: budget, statistics,
    // fachvorsitz).
    const config = readFileSync(join(import.meta.dirname, "../../../backend/app/auth/config.py"), "utf8")
    const block = config.match(/VergebbareRolle = Literal\[([\s\S]*?)\]/)[1]
    const backend = [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1])
    expect(ROLLEN.map(([k]) => k).sort()).toEqual(backend.sort())
  })
})
