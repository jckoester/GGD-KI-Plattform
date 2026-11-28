import { describe, it, expect } from "vitest"
import { bibliothekTypLabels, graphOhnePlanung, istPlanung, ohnePlanung } from "./knotentypen.js"
import { PLANUNG_CONTENT_TYPES } from "$lib/taxonomy.js"
import {
  auswaehlbareTypen,
  auswaehlbareTypLabels,
  auswaehlbareTypOptionen,
} from "./knotentypen.js"
import {
  CONTENT_TYPES,
  CONTENT_TYPE_LABELS,
  RUHENDE_CONTENT_TYPES,
} from "./taxonomy.js"

describe("auswaehlbareTypen", () => {
  it("entfernt ruhende Typen", () => {
    const typen = ["arbeitsblatt", "feedback_text", "klausur"]
    expect(auswaehlbareTypen(typen)).toEqual(["arbeitsblatt", "klausur"])
  })

  it("lässt aktive Typen unangetastet", () => {
    const typen = ["arbeitsblatt", "klausur", "aufgabe"]
    expect(auswaehlbareTypen(typen)).toEqual(typen)
  })

  it("behält den aktuellen Typ, auch wenn er ruht", () => {
    // Der Fall, der sonst still Daten verändert: Wer einen ruhenden Knoten
    // bearbeitet, fände ein leeres Auswahlfeld vor und speicherte einen anderen Typ.
    expect(auswaehlbareTypen(["arbeitsblatt", "feedback_text"], "feedback_text")).toEqual([
      "arbeitsblatt",
      "feedback_text",
    ])
  })

  it("behält den aktuellen Typ nur, wenn er in der Liste steht", () => {
    expect(auswaehlbareTypen(["arbeitsblatt"], "feedback_text")).toEqual(["arbeitsblatt"])
  })

  it("verträgt null und undefined", () => {
    expect(auswaehlbareTypen(null)).toEqual([])
    expect(auswaehlbareTypen(undefined)).toEqual([])
  })

  it("die Artefakt-Kategorie verliert genau ihre ruhenden Typen", () => {
    const alle = CONTENT_TYPES.artifact
    const uebrig = auswaehlbareTypen(alle)
    const entfernt = alle.filter((t) => !uebrig.includes(t))
    expect(entfernt.every((t) => RUHENDE_CONTENT_TYPES.has(t))).toBe(true)
    expect(uebrig.some((t) => RUHENDE_CONTENT_TYPES.has(t))).toBe(false)
  })
})

describe("auswaehlbareTypLabels", () => {
  it("liefert Paare aus Schlüssel und Label ohne ruhende Typen", () => {
    const paare = auswaehlbareTypLabels()
    expect(paare.length).toBeGreaterThan(0)
    expect(paare.every(([key]) => !RUHENDE_CONTENT_TYPES.has(key))).toBe(true)
    expect(paare.every(([, label]) => typeof label === "string" && label.length > 0)).toBe(
      true,
    )
  })

  it("behält einen gesetzten ruhenden Filterwert", () => {
    const ruhend = [...RUHENDE_CONTENT_TYPES][0]
    const paare = auswaehlbareTypLabels(ruhend)
    expect(paare.map(([key]) => key)).toContain(ruhend)
  })
})

describe("auswaehlbareTypOptionen", () => {
  it("beschriftet deutsch und behält den Schlüssel als Wert", () => {
    const optionen = auswaehlbareTypOptionen(["arbeitsblatt", "klausur"])
    expect(optionen).toEqual([
      { key: "arbeitsblatt", label: CONTENT_TYPE_LABELS.arbeitsblatt },
      { key: "klausur", label: CONTENT_TYPE_LABELS.klausur },
    ])
  })

  it("zeigt nie einen rohen content_type", () => {
    // Der gemeldete Fehler: `schuelerpraesentation` statt „Schülerpräsentation" —
    // in drei Auswahlfeldern gleichzeitig.
    for (const typen of Object.values(CONTENT_TYPES)) {
      for (const { key, label } of auswaehlbareTypOptionen(typen)) {
        expect(label).not.toBe(key)
      }
    }
  })

  it("sortiert nach Label, nicht nach Schlüssel", () => {
    const labels = auswaehlbareTypOptionen(CONTENT_TYPES.knowledge).map((o) => o.label)
    expect(labels).toEqual([...labels].sort((a, b) => a.localeCompare(b, "de")))
  })

  it("erbt die Ruhend-Regel samt Ausnahme", () => {
    expect(
      auswaehlbareTypOptionen(["arbeitsblatt", "feedback_text"]).map((o) => o.key),
    ).toEqual(["arbeitsblatt"])
    expect(
      auswaehlbareTypOptionen(["arbeitsblatt", "feedback_text"], "feedback_text").map(
        (o) => o.key,
      ),
    ).toContain("feedback_text")
  })

  it("verträgt null und undefined", () => {
    expect(auswaehlbareTypOptionen(null)).toEqual([])
    expect(auswaehlbareTypOptionen(undefined)).toEqual([])
  })
})

describe("Taxonomie-Zusicherungen", () => {
  it("die Schüler-Artefakte ruhen seit 0.41, strukturierung bleibt wach", () => {
    // Wach seit AP8 (Übernahme aus der Werkstatt); seit 0.41 bleibt Schüler-Arbeit ein
    // Produkt in der Werkstatt (Päckchen AN, harter Wechsel). `strukturierung` ist
    // rollenoffen und bleibt für Lehrkräfte.
    for (const typ of ["lernplan", "schuelertext", "schuelerpraesentation"]) {
      expect(RUHENDE_CONTENT_TYPES.has(typ)).toBe(true)
    }
    expect(RUHENDE_CONTENT_TYPES.has("strukturierung")).toBe(false)
  })

  it("Feedback-Text ruht weiter — den Flow, der ihn erzeugte, gibt es nicht", () => {
    expect(RUHENDE_CONTENT_TYPES.has("feedback_text")).toBe(true)
  })

  it("die tragenden Typen ruhen nicht", () => {
    for (const typ of ["arbeitsblatt", "ik_kompetenz", "methode", "begriff", "operator"]) {
      expect(RUHENDE_CONTENT_TYPES.has(typ)).toBe(false)
    }
  })
})

// ── Unterrichtsplanung in der Bibliothek (0.40) ───────────────────────────────

describe("Planung in der Bibliothek (0.40)", () => {
    it("die Planungstypen, seit 0.59 mit dem Jahresverlaufsplan, seit 0.69 mit der Hilfe", () => {
        expect([...PLANUNG_CONTENT_TYPES].sort()).toEqual(["hilfe_abschnitt", "jahresplan", "unterrichtseinheit", "unterrichtsstunde", "verlaufsplan"])
        expect(istPlanung("unterrichtsstunde")).toBe(true)
        expect(istPlanung("fachbegriff")).toBe(false)
    })

    it("ohnePlanung lässt den aktuellen Typ stehen", () => {
        expect(ohnePlanung(["jahresplan", "fachbegriff"])).toEqual(["fachbegriff"])
        expect(ohnePlanung(["jahresplan", "fachbegriff"], "jahresplan")).toEqual(["jahresplan", "fachbegriff"])
    })

    it("die Such-Facette bietet keine Planung an", () => {
        const schluessel = bibliothekTypLabels().map(([k]) => k)
        expect(schluessel.some((k) => istPlanung(k))).toBe(false)
        expect(schluessel.length).toBeGreaterThan(5)
    })

    it("der Graph verliert Stunden und was nur über sie hing", () => {
        const knoten = [
            { id: "k", content_type: "kapitel" },
            { id: "s", content_type: "unterrichtsstunde" },
            { id: "b", content_type: "fachbegriff" },     // nur über die Stunde verbunden
            { id: "c", content_type: "fachbegriff" },     // direkt am Kapitel
        ]
        const kanten = [
            { from_node_id: "s", to_node_id: "k" },
            { from_node_id: "s", to_node_id: "b" },
            { from_node_id: "k", to_node_id: "c" },
        ]
        const { knoten: k, kanten: e } = graphOhnePlanung(knoten, kanten, "k")
        expect(k.map((x) => x.id)).toEqual(["k", "c"])
        expect(e).toEqual([{ from_node_id: "k", to_node_id: "c" }])
    })

    it("vom Startknoten Stunde aus bleibt die Stunde mit ihrer Umgebung", () => {
        const knoten = [{ id: "s", content_type: "unterrichtsstunde" }, { id: "b", content_type: "fachbegriff" }]
        const kanten = [{ from_node_id: "s", to_node_id: "b" }]
        expect(graphOhnePlanung(knoten, kanten, "s").knoten.map((x) => x.id)).toEqual(["s", "b"])
    })
})

describe("Kategorienamen (0.40)", () => {
    it("Material und Handreichungen statt Artefakt und Dokument", async () => {
        const { CATEGORY_LABELS } = await import("$lib/taxonomy.js")
        expect(CATEGORY_LABELS.artifact).toBe("Material")
        expect(CATEGORY_LABELS.document).toBe("Handreichungen")
    })
})
