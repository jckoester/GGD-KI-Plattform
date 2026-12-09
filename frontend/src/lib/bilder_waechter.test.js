/**
 * Wächter: Bilder in Hilfe und Produktseite (Päckchen BL Teil B, Schritt 21; BN Schritt 13).
 *
 * 1. **Jedes verwendete Bild existiert und hat einen Alternativtext** — in `docs/user` (`/help-images/…`
 *    → `frontend/static/help-images/`) und in `site/seiten` (relativ zur Seite). Kommentare zählen
 *    nicht: Die alten Platzhalter nennen ihr Ziel in `<!-- Ersetzen durch: ![…](…) -->`.
 * 2. **Hilfe und Szenenliste passen zueinander** (`scripts/bildschirmfotos/szenen.yaml`): Jede
 *    Bildstelle der Hilfe (Marke `<!-- bild: … -->`, Platzhalter „📷 Screenshot folgt“ oder schon
 *    eingesetztes Bild) hat eine Szene `hilfe/<Stelle>`, und jede solche Szene eine Stelle — keine
 *    Waisen. Ziel der Szene ist `frontend/static/help-images/<Stelle>.png`.
 * 3. **Ein Foto, das da ist, ist eingesetzt.** Liegt das Bild einer Stelle schon im Ordner, steht an
 *    ihr keine Marke und kein Platzhalter mehr (`node scripts/bildschirmfotos/einsetzen.mjs`).
 *    Damit gilt nach den Fotos (Teil B, ab 19.12.2026) von selbst: kein „Screenshot folgt“ mehr.
 *
 * Bilder der Produktseite (`site/seiten/bilder/`) entstehen vor den Texten (Teil C) — ob jede Szene
 * dort verwendet wird, lässt sich erst danach prüfen; geprüft wird bis dahin nur (1).
 */
import { describe, expect, it } from "vitest"
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs"
import { dirname, join, relative } from "node:path"
import yaml from "js-yaml"

import { bildStellen } from "../../../scripts/bildschirmfotos/szenen.mjs"

const WURZEL = join(import.meta.dirname, "..", "..", "..")
const HILFE = join(WURZEL, "docs", "user")
const SEITEN = join(WURZEL, "site", "seiten")
const HILFE_BILDER = join(WURZEL, "frontend", "static", "help-images")
const SZENEN = join(WURZEL, "scripts", "bildschirmfotos", "szenen.yaml")

function mdDateien(verzeichnis) {
    if (!existsSync(verzeichnis)) return []
    return readdirSync(verzeichnis).flatMap((name) => {
        const pfad = join(verzeichnis, name)
        if (statSync(pfad).isDirectory()) return mdDateien(pfad)
        return name.endsWith(".md") ? [pfad] : []
    })
}

/** Ohne Kommentare und Codeblöcke — was als Bild gerendert wird. */
function sichtbar(text) {
    return text.replace(/<!--[\s\S]*?-->/g, "").replace(/```[\s\S]*?```/g, "")
}

/** `![alt](ziel)` als { alt, ziel }, nur Bilder mit lokaler Adresse. */
function bilder(text) {
    return [...sichtbar(text).matchAll(/!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g)]
        .map(([, alt, ziel]) => ({ alt: alt.trim(), ziel }))
        .filter((b) => !/^[a-z]+:/i.test(b.ziel))
}

/** Wo eine Bildadresse auf der Platte liegt — `/help-images/…` gilt in Hilfe und Seite. */
function datei(ziel, seite) {
    if (ziel.startsWith("/help-images/")) return join(HILFE_BILDER, ziel.slice("/help-images/".length))
    return join(dirname(seite), ziel)
}

/** Stelle eines eingesetzten Hilfebilds: `/help-images/chat/kontext.png` → `chat/kontext`. */
function stelleAus(ziel) {
    const m = ziel.match(/^\/help-images\/(.+)\.png$/)
    return m ? m[1] : null
}

describe("Bilder in Hilfe und Produktseite", () => {
    it("erkennt Bilder, aber nicht in Kommentaren", () => {
        const text = "![Kontext](/help-images/chat/kontext.png)\n<!-- Ersetzen durch: ![X](/help-images/x.png) -->\n![](a.png)"
        expect(bilder(text)).toEqual([{ alt: "Kontext", ziel: "/help-images/chat/kontext.png" }, { alt: "", ziel: "a.png" }])
    })

    it("jedes verwendete Bild existiert und hat einen Alternativtext", () => {
        const funde = []
        for (const seite of [...mdDateien(HILFE), ...mdDateien(SEITEN)]) {
            for (const b of bilder(readFileSync(seite, "utf8"))) {
                const wo = `${relative(WURZEL, seite)}: ${b.ziel}`
                if (!b.alt) funde.push(`${wo} — Alternativtext fehlt`)
                if (!existsSync(datei(b.ziel, seite))) funde.push(`${wo} — Datei fehlt`)
            }
        }
        expect(funde).toEqual([])
    })
})

describe("Hilfe und Szenenliste", () => {
    const szenen = (yaml.load(readFileSync(SZENEN, "utf8")).szenen ?? []).filter((s) => s.id?.startsWith("hilfe/"))
    const szeneZu = new Map(szenen.map((s) => [s.id.slice("hilfe/".length), s]))

    // Stelle → Hilfeseite, und welche davon noch eine Marke oder ein Platzhalter sind
    const stellen = new Map()
    const offen = new Set()
    for (const seite of mdDateien(HILFE)) {
        const text = readFileSync(seite, "utf8")
        for (const s of bildStellen(text)) {
            stellen.set(s, relative(WURZEL, seite))
            offen.add(s)
        }
        for (const b of bilder(text)) {
            const s = stelleAus(b.ziel)
            if (s) stellen.set(s, relative(WURZEL, seite))
        }
    }

    it("jede Bildstelle der Hilfe hat eine Szene", () => {
        const ohne = [...stellen].filter(([s]) => !szeneZu.has(s)).map(([s, seite]) => `${seite}: ${s}`)
        expect(ohne).toEqual([])
    })

    it("jede Szene der Hilfe hat eine Stelle, ihr Ziel liegt dort, wo die Stelle es erwartet", () => {
        const funde = []
        for (const [s, szene] of szeneZu) {
            if (!stellen.has(s)) funde.push(`${szene.id}: keine Stelle in docs/user (Waise)`)
            const erwartet = `frontend/static/help-images/${s}.png`
            if (szene.ziel !== erwartet) funde.push(`${szene.id}: ziel ${szene.ziel}, erwartet ${erwartet}`)
        }
        expect(funde).toEqual([])
    })

    it("ein Foto, das da ist, ist auch eingesetzt", () => {
        const vergessen = [...offen].filter((s) => existsSync(join(HILFE_BILDER, `${s}.png`)))
            .map((s) => `${stellen.get(s)}: ${s} — Foto liegt vor, Stelle noch nicht ersetzt (einsetzen.mjs)`)
        expect(vergessen).toEqual([])
    })
})
