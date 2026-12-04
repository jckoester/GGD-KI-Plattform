/**
 * ⚠️ Wächter: Hinweis „Neue Version“ (Päckchen BU, Schritt 3).
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { sollNeuLaden, PRUEF_ABSTAND_MS } from "./neue_version.js";

const SRC = dirname(dirname(fileURLToPath(import.meta.url)));
const lies = (...teile) => readFileSync(join(SRC, ...teile), "utf8");
const url = (pfad) => ({ url: new URL(pfad, "https://ki.beispiel.de") });

describe("sollNeuLaden", () => {
    it("lädt beim Wechsel auf eine andere Seite neu, wenn es eine neue Version gibt", () => {
        expect(sollNeuLaden({ from: url("/chat"), to: url("/help") }, true)).toBe(true);
    });
    it("ohne neue Version nie", () => {
        expect(sollNeuLaden({ from: url("/chat"), to: url("/help") }, false)).toBe(false);
    });
    it("nicht, wenn nur Suchparameter oder Anker wechseln (laufende Antwort, Filter)", () => {
        expect(sollNeuLaden({ from: url("/chat"), to: url("/chat?id=5") }, true)).toBe(false);
        expect(sollNeuLaden({ from: url("/knowledge/search?q=a"), to: url("/knowledge/search?q=ab") }, true)).toBe(false);
    });
    it("nicht, wenn die Seite ohnehin verlassen wird oder kein Ziel feststeht", () => {
        expect(sollNeuLaden({ willUnload: true, from: url("/chat"), to: url("/help") }, true)).toBe(false);
        expect(sollNeuLaden({ from: url("/chat"), to: null }, true)).toBe(false);
    });
    it("beim ersten Aufruf (ohne Herkunft) neu laden", () => {
        expect(sollNeuLaden({ from: null, to: url("/chat") }, true)).toBe(true);
    });
});

describe("⚠️ Wächter: Einbindung", () => {
    it("SvelteKit fragt im vereinbarten Abstand (5 Minuten)", () => {
        const config = readFileSync(join(SRC, "..", "svelte.config.js"), "utf8");
        const m = /pollInterval:\s*(\d+)/.exec(config);
        expect(m, "kit.version.pollInterval fehlt").not.toBeNull();
        expect(Number(m[1])).toBe(PRUEF_ABSTAND_MS);
    });
    it("beide Layouts mit Kopf binden den Hinweis ein", () => {
        for (const layout of ["(app)", "(admin)"]) {
            expect(lies("routes", layout, "+layout.svelte"), layout).toMatch(/<NeueVersionHinweis\s*\/>/);
        }
    });
});
