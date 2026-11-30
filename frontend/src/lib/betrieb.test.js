import { describe, expect, it } from "vitest";
import { dauer, groesse, hinweis, TAKT, ZUSTAND } from "./betrieb.js";

describe("betrieb", () => {
  it("kennt alle Zustände und Takte des Backends", () => {
    expect(Object.keys(ZUSTAND).sort()).toEqual(["fehler", "nie", "ok", "ueberfaellig"]);
    expect(Object.keys(TAKT).sort()).toEqual(["monatlich", "taeglich", "werktags", "woechentlich"]);
  });

  it("schreibt Größen", () => {
    expect(groesse(123_600_000_000)).toBe("124 GB");
    expect(groesse(4_500_000_000)).toBe("4,5 GB");
    expect(groesse(250_000_000)).toBe("250 MB");
    expect(groesse(null)).toBe("–");
  });

  it("schreibt Dauern", () => {
    const t = "2026-11-30T02:00:00+00:00";
    expect(dauer(t, "2026-11-30T02:00:03+00:00")).toBe("3 s");
    expect(dauer(t, "2026-11-30T02:04:10+00:00")).toBe("4 min");
    expect(dauer(t, "2026-11-30T03:05:00+00:00")).toBe("1 h 5 min");
    expect(dauer(t, null)).toBe("–");
  });

  it("Hinweis nur, wenn etwas nicht in Ordnung ist", () => {
    expect(hinweis(null)).toBeNull();
    expect(hinweis({ in_ordnung: true, laeufe: [] })).toBeNull();
    const l = (zustand) => ({ zustand });
    expect(hinweis({ in_ordnung: false, laeufe: [l("fehler"), l("nie")], speicher: { knapp: false } }))
      .toBe("Betrieb: Ein automatischer Lauf ist gescheitert oder überfällig.");
    expect(hinweis({ in_ordnung: false, laeufe: [l("fehler"), l("ueberfaellig")], speicher: { knapp: true } }))
      .toBe("Betrieb: 2 automatische Läufe sind gescheitert oder überfällig, und der Speicherplatz auf dem Server wird knapp.");
    expect(hinweis({ in_ordnung: false, laeufe: [], speicher: { knapp: true } }))
      .toBe("Betrieb: Der Speicherplatz auf dem Server wird knapp.");
  });
});
