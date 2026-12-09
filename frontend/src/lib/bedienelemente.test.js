/**
 * ⚠️ Wächter: gemeinsame Bedienelemente (Päckchen BU, Schritt 2, 04.12.2026).
 *
 * - Jedes `<select>` trägt die Klasse `auswahl` (`routes/layout.css`). Vorher war jedes Feld von
 *   Hand gestaltet; bei `px-2` stand der Pfeil von `@tailwindcss/forms` im Text.
 * - Ein sekundärer Knopf (Rahmen, keine Fläche) trägt `knopf-zweit`: Rahmen `ui-4` statt `ui-3`
 *   (dunkel 3,75:1 statt 1,8:1), Schrift `tx` statt `tx-2`. Anlass: „✎ bearbeiten“ im
 *   Stundenentwurf wirkte blass (Jan).
 *
 * Erkannt wird ein sekundärer Knopf wie beim Umstellen: `<button>` oder `<a>` mit `border` und
 * Rahmen `ui-3`, abgerundet, mit kleinem Innenabstand (`px-`/`py-` oder `p-0.5` … `p-2.5`) — nicht
 * Karten (`p-3` und mehr, `flex-col`), nicht Umschalter mit bedingten Klassen. Kommentare zählen nicht.
 */
import { describe, it, expect } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const SRC = dirname(dirname(fileURLToPath(import.meta.url)));
const CSS = readFileSync(join(SRC, "routes", "layout.css"), "utf8");

/** Bewusst ohne `knopf-zweit`: keine Knöpfe im üblichen Sinn. */
const AUSNAHMEN = {
    "lib/components/SidebarBottom.svelte": "Nutzerblock der Seitenleiste: Fläche, der Rahmen verschwindet absichtlich darin",
    "lib/components/VernetzungTafel.svelte": "Zellen der Tafel: ein kräftiger Rahmen zerriss das Raster",
};

function svelteDateien(wurzel) {
    const gefunden = [];
    for (const eintrag of readdirSync(wurzel)) {
        const pfad = join(wurzel, eintrag);
        if (statSync(pfad).isDirectory()) gefunden.push(...svelteDateien(pfad));
        else if (eintrag.endsWith(".svelte")) gefunden.push(pfad);
    }
    return gefunden;
}

const leer = (m) => m.replace(/[^\n]/g, " ");   // Zeilennummern bleiben stimmen
const ohneKommentare = (text) => text.replace(/<!--[\s\S]*?-->/g, leer).replace(/\/\*[\s\S]*?\*\//g, leer);

/** Öffnende Tags, mit `{…}`-Ausdrücken (darin auch `=>`) und Anführungszeichen. */
export function oeffnendeTags(text, name) {
    const tags = [];
    const muster = new RegExp(`<${name}\\b`, "g");
    let m;
    while ((m = muster.exec(text))) {
        let i = m.index + m[0].length, tiefe = 0, zeichen = null;
        for (; i < text.length; i++) {
            const c = text[i];
            if (zeichen) { if (c === zeichen) zeichen = null; }
            else if (tiefe > 0) {
                if ("\"'`".includes(c)) zeichen = c;
                else if (c === "{") tiefe++;
                else if (c === "}") tiefe--;
            } else if (c === "{") tiefe++;
            else if (c === '"') zeichen = c;
            else if (c === ">") break;
        }
        tags.push({ start: m.index, tag: text.slice(m.index, i + 1) });
    }
    return tags;
}

/** Inhalt von `class="…"` oder `class={…}`, sonst null. */
export function klassen(tag) {
    const str = /\sclass="((?:[^"{]|\{[^}]*\})*)"/.exec(tag);
    if (str) return str[1];
    const ausdruck = /\sclass=\{([^}]*)\}/.exec(tag);
    return ausdruck ? `{${ausdruck[1]}}` : null;
}

const teile = (c) => c.match(/\{[^}]*\}|[^\s{}]+/g) ?? [];

export function istSekundaererKnopf(c) {
    const t = teile(c);
    if (!t.includes("border") || !t.includes("border-light-ui-3") || !t.includes("dark:border-dark-ui-3")) return false;
    if (t.some((x) => x.startsWith("{") && x.includes("?"))) return false;
    if (/bg-primary|bg-light-re(?![\w-])|bg-dark-re-fill/.test(c)) return false;
    const variable = t.some((x) => x.startsWith("{"));
    if (!variable && !t.some((x) => x.startsWith("rounded"))) return false;
    const pxpy = t.some((x) => /^px-[\d.]+$/.test(x)) && t.some((x) => /^py-[\d.]+$/.test(x));
    const klein = t.some((x) => /^p-(0\.5|1|1\.5|2|2\.5)$/.test(x));
    const gross = t.some((x) => /^p-([3-9]|\d\d)(\.5)?$/.test(x)) || t.includes("flex-col");
    return (pxpy || klein || variable) && !gross;
}

const zeile = (text, start) => text.slice(0, start).split("\n").length;

describe("⚠️ Wächter: Bedienelemente", () => {
    const dateien = svelteDateien(SRC);

    it("jedes `<select>` trägt die Klasse `auswahl`", () => {
        const fehlt = [];
        let gezaehlt = 0;
        for (const pfad of dateien) {
            const text = ohneKommentare(readFileSync(pfad, "utf8"));
            for (const { start, tag } of oeffnendeTags(text, "select")) {
                gezaehlt++;
                const c = klassen(tag);
                if (!c || !teile(c).includes("auswahl")) fehlt.push(`${pfad.replace(SRC, "src")}:${zeile(text, start)}`);
            }
        }
        expect(gezaehlt).toBeGreaterThan(100);   // die Suche greift
        expect(fehlt).toEqual([]);
    });

    it("sekundäre Knöpfe tragen `knopf-zweit`", () => {
        const fehlt = [];
        for (const pfad of dateien) {
            const rel = pfad.replace(SRC + "/", "");
            if (AUSNAHMEN[rel]) continue;
            const text = ohneKommentare(readFileSync(pfad, "utf8"));
            for (const name of ["button", "a"]) {
                for (const { start, tag } of oeffnendeTags(text, name)) {
                    const c = klassen(tag);
                    if (c && !c.startsWith("{") && istSekundaererKnopf(c) && !teile(c).includes("knopf-zweit")) {
                        fehlt.push(`src/${rel}:${zeile(text, start)}`);
                    }
                }
            }
        }
        expect(fehlt).toEqual([]);
    });

    it("die Ausnahmen gibt es noch", () => {
        for (const datei of Object.keys(AUSNAHMEN)) {
            expect(() => statSync(join(SRC, datei)), datei).not.toThrow();
        }
    });

    it("`knopf-zweit` ist in Gebrauch", () => {
        const zahl = dateien.reduce((n, p) => n + (readFileSync(p, "utf8").match(/\bknopf-zweit\b/g) ?? []).length, 0);
        expect(zahl).toBeGreaterThan(80);
    });

    it("die Klassen stehen in `layout.css`, der Platz für den Pfeil außerhalb der Ebenen", () => {
        expect(CSS).toMatch(/@layer components\s*\{[\s\S]*\.auswahl\s*\{[\s\S]*\.knopf-zweit\s*\{/);
        // Unlayered gewinnt gegen jede Klasse an der Stelle (`px-2`) — so bleibt der Pfeil frei.
        expect(CSS).toMatch(/\nselect\.auswahl\s*\{[^}]*padding-right:\s*2rem/);
        expect(CSS).toMatch(/\.knopf-zweit\s*\{[^}]*border-light-ui-4[^}]*dark:border-dark-ui-4/);
    });

    it("Kästchen haben im Dunkelmodus eine dunkle Fläche, angehakt bleiben sie gefüllt", () => {
        // `@tailwindcss/forms` malt sie weiß, auch im Dunkelmodus (Durchgang 05.12.2026).
        expect(CSS).toMatch(/\.dark input\[type='checkbox'\],\s*\.dark input\[type='radio'\]\s*\{[^}]*background-color:\s*var\(--color-dark-bg-2\)/);
        expect(CSS).toMatch(/\.dark input\[type='checkbox'\]:checked[^{]*\{[^}]*background-color:\s*currentColor/);
    });

    it("der Parser übersteht Pfeilfunktionen und erkennt Karten nicht als Knopf (Gegenprobe)", () => {
        const probe = `<select onchange={(e) => x = e.target.value} class="auswahl w-full">`;
        const [{ tag }] = oeffnendeTags(probe, "select");
        expect(klassen(tag)).toBe("auswahl w-full");
        expect(istSekundaererKnopf("px-3 py-1 rounded border border-light-ui-3 dark:border-dark-ui-3")).toBe(true);
        expect(istSekundaererKnopf("p-5 rounded-lg border border-light-ui-3 dark:border-dark-ui-3")).toBe(false);
        expect(istSekundaererKnopf("px-3 py-1 rounded border border-light-ui-3 dark:border-dark-ui-3 {a ? 'x' : 'y'}")).toBe(false);
    });
});

/**
 * Ein Auswahlfeld, das mit `null` startet, zeigt nichts an, wenn die Option für „alle“ den Wert ""
 * hat — kein `<option>` passt (Fund der Bildschirmfotos, 09.12.2026: „Meine Assistenten“).
 */
describe("Auswahlfeld mit leerer Option startet mit \"\"", () => {
    it("kein $state(null) an einem <select> mit <option value=\"\">", () => {
        const treffer = []
        for (const pfad of svelteDateien(join(import.meta.dirname, ".."))) {
            const quelle = readFileSync(pfad, "utf8")
            for (const m of quelle.matchAll(/<select[^>]*bind:value=\{([A-Za-z_$][\w$]*)\}[^>]*>([\s\S]*?)<\/select>/g)) {
                if (!/<option value=""/.test(m[2])) continue
                const start = quelle.match(new RegExp(`let\\s+${m[1].replace("$", "\\$")}\\s*=\\s*\\$state\\(\\s*(null|undefined)?\\s*\\)`))
                if (start) treffer.push(`${pfad}: ${m[1]}`)
            }
        }
        expect(treffer).toEqual([])
    })
})
