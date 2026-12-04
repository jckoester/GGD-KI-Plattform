/**
 * ⚠️ Wächter: Abdeckung mit Symbolen (Päckchen BU, Schritt 4, F4).
 *
 * Die Abdeckung der Curricula zeigt dieselben Symbole wie die Bilanz des Verlaufsplans
 * (`AbdeckungSymbol.svelte`): verknüpft/gefördert circle-check grün, partiell
 * circle-fading-check Orange, „über den Bereich“ circle-dot Blau, fehlt circle-dashed-check rot.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { legendenZustaende, ZUSTAND } from "./curriculum_abdeckung.js";

const SRC = dirname(dirname(fileURLToPath(import.meta.url)));
const lies = (...teile) => readFileSync(join(SRC, ...teile), "utf8");
const SYMBOL = lies("lib", "components", "AbdeckungSymbol.svelte");

describe("⚠️ Wächter: Abdeckungssymbole", () => {
    it("jeder Zustand hat ein Symbol, das `AbdeckungSymbol` kennt", () => {
        for (const [schluessel, z] of Object.entries(ZUSTAND)) {
            expect(SYMBOL, schluessel).toMatch(new RegExp(`\\b${z.symbol}:\\s*Circle`));
            expect(z.text, schluessel).toBeTruthy();
        }
    });

    it("Symbole und Farben wie vereinbart (F4)", () => {
        expect(ZUSTAND.partiell.symbol).toBe("teil");
        expect(ZUSTAND.ueber_bereich.symbol).toBe("bereich");
        expect(SYMBOL).toMatch(/bereich:\s*CircleDot\b/);
        expect(SYMBOL).toMatch(/bereich:\s*'text-light-bl dark:text-dark-bl'/);
        // Hell Orange-400 statt -600: Orange-600 und Rot-600 waren kaum zu unterscheiden (Jan, 04.12.).
        expect(SYMBOL).toMatch(/teil:\s*'text-light-or-2 dark:text-dark-or'/);
        expect(SYMBOL).toMatch(/fehlt:\s*'text-light-re dark:text-dark-re'/);
    });

    it("die Legende nennt die Zustände der Liste", () => {
        expect(legendenZustaende()).toEqual(["verknuepft", "partiell", "ueber_bereich", "fehlt"]);
        expect(legendenZustaende("gefoerdert")).toEqual(["gefoerdert", "fehlt"]);
    });

    it("beide Abdeckungslisten zeigen Symbol und Legende statt farbigen Texts", () => {
        for (const datei of [
            ["lib", "components", "CurriculumAbdeckung.svelte"],
            ["routes", "(app)", "knowledge", "curricula", "coverage", "+page.svelte"],
        ]) {
            const text = lies(...datei);
            expect(text, datei.at(-1)).toMatch(/<AbdeckungSymbol zustand=\{ZUSTAND\[k\.zustand\]\.symbol\}/);
            expect(text, datei.at(-1)).toMatch(/<AbdeckungLegende /);
            expect(text, datei.at(-1)).not.toMatch(/ZUSTAND\[k\.zustand\]\.klasse/);
        }
    });
});
