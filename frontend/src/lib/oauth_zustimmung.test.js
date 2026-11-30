import { describe, expect, it } from "vitest";
import {
  anfrageAusUrl, anmeldeZiel, brauchtVereinbarung, fehlerText, startWahl, umschalten, zulassenMoeglich,
} from "./oauth_zustimmung.js";
import { lokalesZiel } from "./stepup_rueckkehr.js";

describe("Zustimmung zu einem KI-Programm", () => {
  it("liest die Anfrage aus der Adresse", () => {
    expect(anfrageAusUrl("?anfrage=abc.def.ghi")).toBe("abc.def.ghi");
    expect(anfrageAusUrl("?anfrage=")).toBeNull();
    expect(anfrageAusUrl("")).toBeNull();
  });

  it("führt zur Anmeldung und zurück auf dieselbe Anfrage", () => {
    const ziel = anmeldeZiel("eyJ.a+b/c=");
    expect(ziel.startsWith("/?return_to=")).toBe(true);
    const zurueck = new URLSearchParams(ziel.slice(1)).get("return_to");
    expect(zurueck).toBe("/oauth/consent?anfrage=eyJ.a%2Bb%2Fc%3D");
    // Die Anmeldeseite nimmt den Rücksprung an (nur lokale Pfade).
    expect(lokalesZiel(zurueck)).toBe(zurueck);
    expect(new URLSearchParams(zurueck.split("?")[1]).get("anfrage")).toBe("eyJ.a+b/c=");
  });

  it("nennt den Grund eines Fehlers", () => {
    expect(fehlerText(403)).toMatch(/Lehrkräfte/);
    expect(fehlerText(404)).toMatch(/nicht eingeschaltet/);
    expect(fehlerText(400, "abgelaufen")).toBe("abgelaufen");
  });
});

// ── Kästchen je Berechtigung (0.75, BC, F4 a) ──

describe("Berechtigungen auf der Zustimmungsseite", () => {
  const B = [
    { scope: "curriculum:read", pflicht: true, angefragt: true, verfuegbar: true },
    { scope: "planning:read", pflicht: false, angefragt: true, verfuegbar: true },
    { scope: "planning:write", pflicht: false, angefragt: false, verfuegbar: true },
  ];

  it("Vorauswahl: Pflicht und Angefragtes", () => {
    expect([...startWahl(B)]).toEqual(["curriculum:read", "planning:read"]);
    expect([...startWahl(B.map((b) => ({ ...b, verfuegbar: b.pflicht })))]).toEqual(["curriculum:read"]);
  });

  it("Ändern schließt Lesen ein, Pflicht bleibt", () => {
    let w = umschalten(new Set(["curriculum:read"]), "planning:write", B);
    expect([...w].sort()).toEqual(["curriculum:read", "planning:read", "planning:write"]);
    w = umschalten(w, "planning:read", B);
    expect([...w]).toEqual(["curriculum:read"]);
    expect([...umschalten(w, "curriculum:read", B)]).toEqual(["curriculum:read"]);
  });

  it("Zulassen mit Planung nur nach Bestätigung", () => {
    expect(brauchtVereinbarung(new Set(["curriculum:read"]))).toBe(false);
    expect(zulassenMoeglich(new Set(["curriculum:read"]), false)).toBe(true);
    expect(zulassenMoeglich(new Set(["curriculum:read", "planning:read"]), false)).toBe(false);
    expect(zulassenMoeglich(new Set(["curriculum:read", "planning:read"]), true)).toBe(true);
  });
});
