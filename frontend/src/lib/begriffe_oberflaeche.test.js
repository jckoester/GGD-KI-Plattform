/**
 * Wächter: Wörter, die die Oberfläche nicht mehr benutzt (0.40, Päckchen AM).
 *
 * „Knoten“ ist das Wort der Datenstruktur; in der Oberfläche heißt dasselbe „Baustein“
 * (Schritt 7a). Durchsucht werden alle `.svelte`- und `.js`-Dateien unter `src/` außer Tests —
 * **ohne** Kommentare und ohne Log-Ausgaben (`console.*`), die nur Entwickler:innen lesen.
 * Bezeichner (`zumKnoten`, `KnotenTyp`) zählen nicht: Davor oder dahinter steht ein Buchstabe.
 *
 * Dazu die alten Namen aus 0.40 (Schritt 8): „Wissensgraph“ und „Kontextspeicher“ heißen
 * „Bibliothek“, „Artefakt“ heißt „Produkt“, die Knöpfe „In Bibliothek (speichern)“ und die
 * „Material-Werkstatt“ heißen „Werkstatt“. Ausgenommen sind Sätze, die den Umzug erklären
 * („hieß bisher …“). Dieselben Wörter prüft der Test auch in `docs/user` — die Hilfe wird in
 * der Oberfläche angezeigt (Plan 0.40, Gegenprüfung 13).
 */
import { describe, expect, it } from "vitest"
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join, relative } from "node:path"

const SRC = join(import.meta.dirname, "..")

function dateien(verzeichnis) {
    return readdirSync(verzeichnis).flatMap((name) => {
        const pfad = join(verzeichnis, name)
        if (statSync(pfad).isDirectory()) return dateien(pfad)
        return /\.(svelte|js)$/.test(name) && !/\.test\.js$/.test(name) ? [pfad] : []
    })
}

/** Quelltext ohne Kommentare und Log-Zeilen — was übrig bleibt, kann jemand lesen. */
function lesbar(quelle) {
    return quelle
        .replace(/<!--[\s\S]*?-->/g, "")
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/(^|[^:"'`])\/\/[^\n]*/g, "$1")
        .replace(/console\.\w+\([\s\S]*?\);?/g, "")
}

const HILFE = join(SRC, "..", "..", "docs", "user")

/** Sätze, die den Umzug erklären, dürfen die alten Namen nennen. */
const ERKLAERT_UMZUG = /hieß bisher|bisher hieß|früher .*hieß|bis 0\.40/

function fundstellen(muster, { quellen = dateien(SRC), wurzel = SRC, aufbereiten = lesbar } = {}) {
    const treffer = []
    for (const pfad of quellen) {
        aufbereiten(readFileSync(pfad, "utf8")).split("\n").forEach((zeile) => {
            if (muster.test(zeile) && !ERKLAERT_UMZUG.test(zeile)) {
                treffer.push(`${relative(wurzel, pfad)}: ${zeile.trim()}`)
            }
        })
    }
    return treffer
}

const hilfeseiten = () =>
    readdirSync(HILFE).filter((n) => n.endsWith(".md")).map((n) => join(HILFE, n))

/** Alte Namen aus 0.40 — außerhalb von Bezeichnern (davor/dahinter kein Buchstabe). */
const ALTE_NAMEN = /(?<![A-Za-zäöüß])(Wissensgraph|Kontextspeicher|Artefakt|Material-Werkstatt|In Bibliothek)/

describe("Wörter, die die Oberfläche nicht mehr benutzt", () => {
    it("„Knoten“ heißt „Baustein“", () => {
        expect(fundstellen(/(?<![A-Za-zäöüß])Knoten(?![A-Z_])/)).toEqual([])
    })

    it("„Wissensgraph“, „Kontextspeicher“, „Artefakt“ und die alten Knöpfe sind umbenannt", () => {
        expect(fundstellen(ALTE_NAMEN)).toEqual([])
    })

    it("auch nicht in der Hilfe", () => {
        expect(fundstellen(ALTE_NAMEN, { quellen: hilfeseiten(), wurzel: HILFE, aufbereiten: (t) => t })).toEqual([])
        expect(
            fundstellen(/(?<![A-Za-zäöüß])Knoten(?![A-Za-z_])/, { quellen: hilfeseiten(), wurzel: HILFE, aufbereiten: (t) => t }),
        ).toEqual([])
    })

    it("Wörter aus dem Code: Slot, Engagement, IServ, …knoten (Hilfe-Durchsicht D, Schritt 2)", () => {
        // Zusammensetzungen wie „Kontextknoten“, „Einstiegsknoten“ fing das Knoten-Muster nicht:
        // Davor steht ein Buchstabe. „IServ“ ist der Name eines Anbieters — die Oberfläche sagt
        // „Schulkonto“ oder den konfigurierten Namen. „LiteLLM“ fehlt bewusst: Es steht zu Recht auf
        // Admin-Seiten und unter „Über diese Software“.
        const CODEWORT = /(?<![A-Za-zäöüß_$.])(Slots?|Engagements?|IServ)(?![A-Za-z_])|(?<![A-Za-z_])[A-ZÄÖÜ][a-zäöüß]+knoten(?![A-Za-z_])/
        expect(fundstellen(CODEWORT)).toEqual([])
        expect(CODEWORT.test('title="Passende Kontextknoten suchen"')).toBe(true)
        expect(CODEWORT.test("N Slots gesamt")).toBe(true)
        expect(CODEWORT.test("const slots = []")).toBe(false)
    })

    it("die Suche greift überhaupt", () => {
        // Gegenprobe: Ein kaputtes Muster bliebe für immer grün.
        expect(fundstellen(/(?<![A-Za-zäöüß])Baustein/).length).toBeGreaterThan(20)
    })
})

/**
 * Seitentitel und Überschriften sind deutsch (Fund der Bildschirmfotos, 09.12.2026: Die Übersicht der
 * Statistik hieß „Statistics“, die Kachel „Costs“). Geprüft werden die Titel aus `+page.js`
 * (`title:`), die `<h1>` und die Kachelüberschriften der Übersichtsseiten — gegen englische Wörter,
 * die als Titel naheliegen. „Prompts“ bleibt: So heißt der Menüpunkt, das Wort ist eingeführt.
 */
const ENGLISCHE_TITEL = /(?<![A-Za-z])(Statistics|Costs|Settings|Users|Overview|Dashboard|Models|Ratings|Operations|Texts|Holidays|Status Page)(?![A-Za-z])/

describe("Seitentitel deutsch", () => {
    it("keine englischen Titel in +page.js und <h1>", () => {
        const routen = dateien(join(SRC, "routes"))
        const treffer = []
        for (const pfad of routen) {
            const quelle = lesbar(readFileSync(pfad, "utf8"))
            const titel = [
                ...quelle.matchAll(/title:\s*["']([^"']+)["']/g),
                ...quelle.matchAll(/<h1[^>]*>([^<{]+)</g),
                ...quelle.matchAll(/font-medium[^"]*">([^<{]+)<\/div>/g),
            ].map((m) => m[1].trim())
            for (const t of titel) if (ENGLISCHE_TITEL.test(t)) treffer.push(`${relative(SRC, pfad)}: ${t}`)
        }
        expect(treffer).toEqual([])
    })
})

/**
 * Admin-Oberfläche (Päckchen BK, 19.12.2026): Englische Wörter, die dort ersetzt wurden, kommen
 * nicht zurück. Bewusst erlaubt bleiben die Fachwörter Guardrail, Prompt (die Formulierung),
 * Issue, Update und Audit-Log (Plan BK, F1–F6). „Feedback“ statt „Rückmeldungen“ (F9).
 * Durchsucht werden die Seiten unter `routes/(admin)` und die Komponenten, die nur dort stehen.
 */
const ADMIN_WORTE = /(?<![A-Za-z])(Heatmap|Login|Deployment|Monitoring|Layout|Standard-Optik|Team:|Alle Teams|Prompts|Rückmeldungen|Nutzer & Sitzungen|Limit)(?![A-Za-z])/
const ADMIN_KOMPONENTEN = [
    "AdminSidebar", "UserMenu", "ModelMatrixTable", "GuardrailZustand", "FreigabeWarteschlange",
    "FachbegriffImportDialog", "ZuschlagAufbuchen", "WochenbetragTabelle", "SchultopfVerwalten",
    "HaushaltsAnsatz", "BudgetVerlauf",
].map((n) => join(SRC, "lib", "components", `${n}.svelte`))

describe("Admin-Oberfläche deutsch (BK)", () => {
    it("keine ersetzten englischen Wörter in den Admin-Seiten", () => {
        const pfade = [...dateien(join(SRC, "routes", "(admin)")), ...ADMIN_KOMPONENTEN]
        const treffer = []
        for (const pfad of pfade) {
            lesbar(readFileSync(pfad, "utf8")).split("\n").forEach((zeile, i) => {
                const m = zeile.match(ADMIN_WORTE)
                if (m) treffer.push(`${relative(SRC, pfad)}:${i + 1}: ${m[1]}`)
            })
        }
        expect(treffer).toEqual([])
    })

    it("der Wächter erkennt ein ersetztes Wort, aber keinen Bezeichner", () => {
        expect(ADMIN_WORTE.test("Letzter Login")).toBe(true)
        expect(ADMIN_WORTE.test("<option>Alle Teams</option>")).toBe(true)
        expect(ADMIN_WORTE.test("await getHeatmap(team)")).toBe(false)
        expect(ADMIN_WORTE.test("Schulweiter Guardrail-Prompt")).toBe(false)
    })
})
