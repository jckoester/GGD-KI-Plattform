/**
 * Farbregeln der Oberfläche — projektweit geprüft, nicht je Komponente.
 *
 * Geprüft wird **eine** Paarung: Akzent als Schrift auf seiner eigenen
 * Nachbarstufe (`bg-*-re-2` + `text-*-re`). Sie ergibt 1,45–1,48:1 bei einer
 * Untergrenze von 4,5:1 und war so in den Schweregrad-Chips von `/flags` und
 * `/review` gebaut (behoben 10.09.2026) — also keine ausgedachte Gefahr.
 *
 * Sie steht hier allein, weil sie **eindeutig** ist: Es gibt keinen Fall, in dem
 * 1,45:1 vertretbar wäre, und der Bestand ist sauber. Eine zweite, breitere Regel
 * ist am 11.09.2026 wieder herausgeflogen — die Begründung unten im Test.
 *
 * ⚠️ **Kommentare werden vor der Prüfung entfernt.** Sonst findet der Test die
 * Erklärung, die über ihm steht — genau so war die erste Fassung des
 * Picker-Wächters wertlos (`picker_tastatur.test.js`), und genau so stolperte die
 * Wortsuche im Krisen-Mailtext über ihren eigenen Erklärsatz. Ein Wächter darf
 * nicht messen, was über ihn geschrieben steht.
 *
 * Die Datei lag bis 11.09.2026 in `crisis_labels.test.js` — dort war sie am Anlass
 * festgemacht, nicht an der Regel.
 */
import { describe, it, expect } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const SRC = dirname(dirname(fileURLToPath(import.meta.url))); // src/lib → src
const KUERZEL = ["re", "or", "ye", "gr", "cy", "bl", "pu", "ma"];

/** Alle .svelte/.js-Dateien unter src/ einsammeln. */
function quelldateien(wurzel) {
    const gefunden = [];
    for (const eintrag of readdirSync(wurzel)) {
        const pfad = join(wurzel, eintrag);
        if (statSync(pfad).isDirectory()) {
            gefunden.push(...quelldateien(pfad));
        } else if (/\.(svelte|js)$/.test(eintrag) && !/\.test\.js$/.test(eintrag)) {
            gefunden.push(pfad);
        }
    }
    return gefunden;
}

const ohneKommentare = (text) =>
    text
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/^\s*\/\/[^\n]*/gm, "")
        .replace(/<!--[\s\S]*?-->/g, "");

/**
 * Sucht in jeder Klassenliste nach einer Fläche und einer Schrift desselben Modus
 * und derselben Farbfamilie.
 *
 * Geprüft wird innerhalb **einer** Klassenliste, nicht bloß beides irgendwo in der
 * Datei: Eine Datei darf die Fläche an einer und die Schrift an ganz anderer Stelle
 * verwenden, ohne dass sie je aufeinandertreffen.
 */
function paarungen(flaechenSuffix) {
    const dateien = quelldateien(SRC);
    expect(dateien.length).toBeGreaterThan(50); // der Lauf hat wirklich gesucht

    const treffer = [];
    for (const pfad of dateien) {
        const inhalt = ohneKommentare(readFileSync(pfad, "utf8"));
        const listen =
            inhalt.match(/(["'`])[^"'`]*\b(?:bg|text)-(?:light|dark)-[^"'`]*\1/g) ?? [];
        for (const liste of listen) {
            for (const k of KUERZEL) {
                for (const modus of ["light", "dark"]) {
                    const flaeche = new RegExp(`bg-${modus}-${k}${flaechenSuffix}\\b`);
                    const schrift = new RegExp(`text-${modus}-${k}\\b(?!-)`);
                    if (flaeche.test(liste) && schrift.test(liste)) {
                        treffer.push(`${pfad.replace(SRC, "src")}: ${modus}-${k}`);
                    }
                }
            }
        }
    }
    return treffer;
}

/**
 * Farbwert eines Tokens aus `layout.css`, über `var(--color-…)` aufgelöst. Gilt die
 * letzte Definition — wie in der gebauten CSS (`@theme inline` steht nach `@theme`).
 * `white` ist der Tailwind-Vorgabewert.
 */
function farbe(css, name, tiefe = 0) {
    if (name === "white") return "#ffffff";
    const defs = [...css.matchAll(new RegExp(`--color-${name}:\\s*([^;]+);`, "g"))];
    expect(defs.length, `--color-${name} fehlt`).toBeGreaterThan(0);
    const wert = defs.at(-1)[1].trim();
    const verweis = /^var\(--color-([\w-]+)\)$/.exec(wert);
    if (verweis && tiefe < 5) return farbe(css, verweis[1], tiefe + 1);
    expect(wert).toMatch(/^#[0-9a-f]{6}$/i);
    return wert;
}

/** Kontrastverhältnis nach WCAG 2.x. */
function kontrast(a, b) {
    const hell = (hex) => {
        const [r, g, bl] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
            .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
    };
    const [x, y] = [hell(a), hell(b)].sort((p, q) => q - p);
    return (x + 0.05) / (y + 0.05);
}

describe("Farbregeln", () => {
    it("kein Akzent auf seiner eigenen Nachbarstufe (`-2` als Fläche)", () => {
        // `light-re-2` ist derselbe Farbwert wie `dark-re` (red-400) — die beiden
        // liegen eine Palettenstufe auseinander. 1,45–1,48:1.
        expect(paarungen("-2")).toEqual([]);
    });

    // ⚠️ **Hier stand kurzzeitig eine zweite Regel — „kein Akzent als Schrift auf
    // `-bg`" — und sie ist wieder heraus.** Sie fand vier Stellen
    // (`AttachmentChip`, `MessageBubble`, `chat`, `library`), aber beim Nachmessen
    // trug ihre Begründung nicht: Die vier scheitern nicht an der **Tönung**,
    // sondern an der Akzentfarbe selbst. `text-dark-re` (red-400) erreicht im
    // Dunkelmodus auch auf dem blanken Seitenhintergrund nur 4,42:1; `library`
    // tönt überhaupt nur beim Hover.
    //
    // Eine Regel mit vier sofortigen Ausnahmen ist keine Regel, sondern Theater.
    // Der wirkliche Befund ist breiter und steht in der Todo (*UI / Frontend*):
    // Akzentfarben und `tx-2` erreichen als Schrift durchweg keine 4,5:1 —
    // gelb hell 3,01 · grün hell 3,81 · orange hell 4,03 · rot dunkel 4,09 ·
    // `tx-2` hell 3,20–4,47 je nach Fläche. Das ist eine Entscheidung über die
    // Palette, nicht über einzelne Klassenlisten, und sie gehört nicht in einen
    // Test, der sie nebenbei erzwingt.
    //
    // Was stattdessen wirkt: Der Kommentar bei den `-bg`-Token in
    // `routes/layout.css` sagt, welche Schrift daraufgehört — dort liest ihn, wer
    // das Token verwendet.

    it("Schrift auf Farbflächen über `text-on-fill`, nie `text-white` (0.49, F1 c)", () => {
        // Ein Token für jede gefüllte Farbfläche (Primär, Rot, Prioritäts-Pille …).
        // `text-white` umging die Token-Ebene; gab es neben der Primärfläche auch auf
        // rohen Palettenwerten (`bg-blue-500` im Konversationsmenü). Ohne Ausnahme
        // verboten, damit die Regel nicht an der Erkennung „was ist eine Fläche“ hängt.
        const treffer = [];
        for (const pfad of quelldateien(SRC)) {
            const inhalt = ohneKommentare(readFileSync(pfad, "utf8"));
            if (/\btext-white\b/.test(inhalt)) treffer.push(pfad.replace(SRC, "src"));
        }
        expect(treffer).toEqual([]);
    });

    // ── Kontrast der gefüllten Flächen (Päckchen BU, Schritt 1, 04.12.2026) ──────────
    // Weiß auf blue-400 (3,93:1) und red-400 (4,33:1) reichte im Dunkelmodus nicht. Eine
    // dunklere Fläche mit Weiß hob sich kaum vom schwarzen Grund ab (blue-500: 3,77:1, Jan:
    // „fällt durch geringen Kontrast auf“). Deshalb wie bei Material Design: im Dunkelmodus
    // helle Fläche (`primary-dark` blue-300, `dark-re-fill` red-300) mit dunkler Schrift;
    // `on-fill` wechselt je Modus über `--fill-schrift`. Schrift in Primärfarbe ist `dark-bl`.

    it("Schrift auf gefüllten Flächen erreicht 4,5:1, in beiden Modi", () => {
        const css = readFileSync(join(SRC, "routes", "layout.css"), "utf8");
        const k = (a, b) => kontrast(farbe(css, a), farbe(css, b));
        // Wert im ersten `:root`- und im ersten `.dark`-Block
        const block = (sel) => css.slice(css.indexOf(`\n${sel} {`)).split("\n}")[0];
        const wert = (sel) => /--fill-schrift:\s*var\(--color-([\w-]+)\)/.exec(block(sel))?.[1];
        expect(wert(":root"), ":root ohne --fill-schrift").toBeTruthy();
        expect(wert(".dark"), ".dark ohne --fill-schrift").toBeTruthy();
        const hell = farbe(css, wert(":root"));
        const dunkel = farbe(css, wert(".dark"));
        expect(css).toMatch(/--color-on-fill:\s*var\(--fill-schrift\)/);
        for (const flaeche of ["primary", "light-re"]) {
            expect(kontrast(hell, farbe(css, flaeche)), flaeche).toBeGreaterThanOrEqual(4.5);
        }
        for (const flaeche of ["primary-dark", "dark-re-fill"]) {
            expect(kontrast(dunkel, farbe(css, flaeche)), flaeche).toBeGreaterThanOrEqual(4.5);
            // Fläche gegen den Seitengrund: Knöpfe und Markierungen heben sich ab
            expect(k(flaeche, "dark-bg"), flaeche).toBeGreaterThanOrEqual(4.5);
        }
        expect(k("dark-bl", "dark-bg")).toBeGreaterThanOrEqual(4.5);
        expect(k("on-color", "white")).toBe(1);   // auf frei gewählter Farbe immer weiß
    });

    it("`primary-dark` ist keine Schriftfarbe — Schrift in Primärfarbe ist `dark-bl`", () => {
        const treffer = [];
        for (const pfad of quelldateien(SRC)) {
            const inhalt = ohneKommentare(readFileSync(pfad, "utf8"));
            if (/\btext-primary-dark\b/.test(inhalt)) treffer.push(pfad.replace(SRC, "src"));
        }
        expect(treffer).toEqual([]);
    });

    it("`text-on-fill` steht im Dunkelmodus nur auf `primary-dark` oder `dark-re-fill`", () => {
        // Im Dunkelmodus ist die Schrift schwarz: auf blue-600 (`bg-primary` ohne `dark:bg-`)
        // wären das 2,93:1, auf red-400 4,42:1. Frei gewählte Farben per `style`: `text-on-color`.
        const treffer = [];
        for (const pfad of quelldateien(SRC)) {
            const inhalt = ohneKommentare(readFileSync(pfad, "utf8"));
            for (const liste of inhalt.match(/(["'`])[^"'`]*\btext-on-fill\b[^"'`]*\1/g) ?? []) {
                const flaechen = liste.match(/dark:(?:[\w-]+:)?bg-[\w/-]+/g) ?? [];
                const gut = flaechen.length > 0 && flaechen.every((f) =>
                    /bg-(primary-dark|dark-re-fill)(\/\d+)?$/.test(f));
                if (!gut) treffer.push(`${pfad.replace(SRC, "src")}: ${flaechen.join(" ") || "ohne dark:bg"}`);
            }
        }
        expect(treffer).toEqual([]);
    });

    it("kein Hover auf `primary-dark` im hellen Modus (dort Weiß auf blue-300: 2,83:1)", () => {
        const treffer = [];
        for (const pfad of quelldateien(SRC)) {
            const inhalt = ohneKommentare(readFileSync(pfad, "utf8"));
            if (/(?<![:\w-])hover:bg-primary-dark\b/.test(inhalt)) treffer.push(pfad.replace(SRC, "src"));
        }
        expect(treffer).toEqual([]);
    });

    it("`prose` nutzt in beiden Modi die Farben der Oberfläche, nicht die des Plugins", () => {
        // Hilfe, Infoseiten, Curriculum-Texte: Plugin-Farben stachen heraus (BU, 04.12.2026).
        // Der Hellmodus über `html:not(.dark)`, sonst überschriebe er `prose-invert`.
        const css = readFileSync(join(SRC, "routes", "layout.css"), "utf8");
        const block = (sel) => css.slice(css.indexOf(`\n${sel} {`)).split("\n}")[0];
        expect(block("html:not(.dark) .prose")).toMatch(/--tw-prose-body:\s*var\(--color-light-tx\)/);
        expect(block("html:not(.dark) .prose")).toMatch(/--tw-prose-links:\s*var\(--color-light-bl\)/);
        expect(block(".dark .prose")).toMatch(/--tw-prose-invert-body:\s*var\(--color-dark-tx\)/);
        expect(block(".dark .prose")).toMatch(/--tw-prose-invert-links:\s*var\(--color-dark-bl\)/);
        expect(css).not.toMatch(/\n\.prose\s*\{/);
    });

    it("der Kontrast-Rechner stimmt (Gegenprobe mit bekannten Werten)", () => {
        expect(kontrast("#ffffff", "#000000")).toBeCloseTo(21, 1);
        expect(kontrast("#ffffff", "#4385be")).toBeCloseTo(3.93, 2);   // blue-400, der alte Wert
    });

    it("`--color-on-fill` und `--color-on-color` sind als Token definiert", () => {
        const css = readFileSync(join(SRC, "routes", "layout.css"), "utf8");
        expect(css).toMatch(/--color-on-fill:\s*var\(--fill-schrift\)/);
        expect(css).toMatch(/--color-on-color:\s*var\(--color-white\)/);
    });

    it("die Suche greift überhaupt in Klassenlisten", () => {
        // Gegenprobe gegen den stummen Fehlschlag: Wenn das Muster für Klassenlisten
        // nicht mehr passt (andere Schreibweise, anderes Anführungszeichen), fände
        // der Test nie etwas und bliebe für immer grün.
        const kunstgriff = `class="px-2 bg-light-or-2 text-light-or rounded"`;
        const listen =
            kunstgriff.match(/(["'`])[^"'`]*\b(?:bg|text)-(?:light|dark)-[^"'`]*\1/g) ?? [];
        expect(listen).toHaveLength(1);
        expect(/bg-light-or-2\b/.test(listen[0])).toBe(true);
        expect(/text-light-or\b(?!-)/.test(listen[0])).toBe(true);
    });

    it("entfernt Kommentare, bevor sie als Code zählen", () => {
        const mitKommentar = `
            // früher stand hier class="bg-light-ye-bg text-light-ye"
            /* und hier auch: "bg-light-gr-bg text-light-gr" */
            <!-- und hier: "bg-light-re-bg text-light-re" -->
        `;
        expect(ohneKommentare(mitKommentar).trim()).toBe("");
    });
});
