/**
 * ⚠️ Wächter: einheitliche Oberfläche (Päckchen BU, Schritt 5, 04.12.2026).
 *
 * - Keine rohen Palettenfarben (`text-green-700`, `bg-red-100`, `bg-white`) — nur semantische
 *   Tokens aus `routes/layout.css`. Erlaubt bleiben `black/NN` und `white/NN` mit Deckkraft:
 *   Abdunklung hinter Dialogen, Schimmer auf gefüllten Flächen.
 * - Weiße Karten heißen `bg-light-karte`, der weiße Grund unter Bildern `bg-bild-grund`.
 * - Primärfarbe (`text-/border-/bg-/ring-primary`) nie ohne Dunkel-Gegenstück.
 * - Jede Seitenüberschrift (`h1`) ist `text-2xl font-semibold`; Ausnahmen: Kopfzeile, Willkommen.
 */
import { describe, it, expect } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const SRC = dirname(dirname(fileURLToPath(import.meta.url)));
const CSS = readFileSync(join(SRC, "routes", "layout.css"), "utf8");

function svelteDateien(wurzel) {
    const gefunden = [];
    for (const eintrag of readdirSync(wurzel)) {
        const pfad = join(wurzel, eintrag);
        if (statSync(pfad).isDirectory()) gefunden.push(...svelteDateien(pfad));
        else if (eintrag.endsWith(".svelte")) gefunden.push(pfad);
    }
    return gefunden;
}
const leer = (m) => m.replace(/[^\n]/g, " ");
const ohneKommentare = (t) => t.replace(/<!--[\s\S]*?-->/g, leer).replace(/\/\*[\s\S]*?\*\//g, leer)
    .replace(/^\s*\/\/.*$/gm, leer);
const zeile = (t, i) => t.slice(0, i).split("\n").length;
const DATEIEN = svelteDateien(SRC).map((p) => ({ rel: p.replace(SRC + "/", ""), text: ohneKommentare(readFileSync(p, "utf8")) }));

const PALETTE = "(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|base|magenta)-\\d{2,3}";
const ROH = new RegExp(`(?<![\\w-])(?:[a-z-]+:)*(?:bg|text|border|ring|fill|stroke|from|to|via|divide|outline|placeholder|accent|decoration|shadow)-(?:${PALETTE}(?:/\\d+)?|white|black)(?![\\w/-])`, "g");

export function roheFarben(text) {
    return [...text.matchAll(ROH)].map((m) => ({ index: m.index, klasse: m[0] }));
}

describe("⚠️ Wächter: einheitliche Oberfläche", () => {
    it("keine rohen Palettenfarben in Komponenten und Seiten", () => {
        const funde = DATEIEN.flatMap(({ rel, text }) =>
            roheFarben(text).map((f) => `src/${rel}:${zeile(text, f.index)}: ${f.klasse}`));
        expect(funde).toEqual([]);
    });

    it("Gegenprobe: die Suche erkennt rohe Farben und lässt Deckkraft auf Schwarz/Weiß durch", () => {
        expect(roheFarben('class="text-green-700 dark:hover:bg-red-900/20 bg-white"').map((f) => f.klasse))
            .toEqual(["text-green-700", "dark:hover:bg-red-900/20", "bg-white"]);
        expect(roheFarben('class="bg-black/50 border-white/30 bg-light-re-bg text-light-gr"')).toEqual([]);
    });

    it("die Tokens für weiße Karten und den Grund unter Bildern gibt es", () => {
        expect(CSS).toMatch(/--color-light-karte:\s*var\(--color-white\)/);
        expect(CSS).toMatch(/--color-bild-grund:\s*var\(--color-white\)/);
    });

    it("blasser Text `tx-3` bleibt lesbar (nicht zurück auf base-300/base-700)", () => {
        // Durchgang 05.12.2026: mit 1,7:1 bzw. 2,9:1 verschwanden Datum und Angaben.
        expect(CSS).toMatch(/--color-light-tx-3:\s*var\(--color-base-500\)/);
        expect(CSS).toMatch(/--color-dark-tx-3:\s*var\(--color-base-600\)/);
    });

    it("Primärfarbe nie ohne Dunkel-Gegenstück", () => {
        const funde = [];
        for (const { rel, text } of DATEIEN) {
            for (const m of text.matchAll(/class="([^"]*)"|'([^'\n]*)'/g)) {
                const c = m[1] ?? m[2];
                for (const t of c.matchAll(/(?<![\w:-])((?:hover:|focus:)?)(text|border|bg|ring)-primary(?:\/\d+)?(?![\w-])/g)) {
                    const [, vor, art] = t;
                    const dunkel = art === "text" ? "(?:primary-dark|dark-bl)" : "primary-dark";
                    if (!new RegExp(`dark:${vor}${art}-${dunkel}`).test(c)) funde.push(`src/${rel}:${zeile(text, m.index)}: ${t[0]}`);
                }
            }
        }
        expect(funde).toEqual([]);
    });

    it("jede Seitenüberschrift ist `text-2xl font-semibold`", () => {
        const AUSNAHMEN = ["lib/components/AppHeader.svelte", "routes/(app)/welcome/+page.svelte"];
        const funde = [];
        let gezaehlt = 0;
        for (const { rel, text } of DATEIEN) {
            if (AUSNAHMEN.includes(rel)) continue;
            for (const m of text.matchAll(/<h1\b[^>]*>/g)) {
                gezaehlt++;
                if (!/\btext-2xl\b/.test(m[0]) || !/\bfont-semibold\b/.test(m[0])) funde.push(`src/${rel}:${zeile(text, m.index)}`);
            }
        }
        expect(gezaehlt).toBeGreaterThan(50);
        expect(funde).toEqual([]);
    });
});
