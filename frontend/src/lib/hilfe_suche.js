/**
 * Textsuche in der Hilfe, ganz im Browser (Päckchen BN, Schritt 6, E6 — erster Teil).
 *
 * Durchsucht werden die Seiten, die das Verzeichnis der Rolle zeigt, Abschnitt für Abschnitt
 * (`##` bis `####`, damit ein Treffer genau dorthin springt; `####` seit der Gliederung des Profils). Jedes Suchwort muss vorkommen;
 * ein Treffer in der Überschrift zählt viel mehr als einer im Text. Umlaute und ß werden
 * gefaltet: „Schueler“ findet „Schüler“ und umgekehrt.
 *
 * Kein Server, keine Kosten. Die Suche nach Sinn (zweiter Teil) kommt vom Backend dazu.
 */
import { ueberschriftId } from './markdown.js'
import { hilfeText } from './help-abschnitte.js'
import { ohneSymbole } from './hilfe_symbole.js'

/** Abschnitte, die nichts erklären, sondern nur auf andere zeigen (wie `AUSGELASSEN` im Backend). */
const AUSGELASSEN = new Set(['Inhaltsverzeichnis'])

const ZAUN = /^\s*(```|~~~)/

/** Kleinbuchstaben, Umlaute und ß gefaltet — gleiche Länge ist nicht nötig, gesucht wird darin. */
export function falte(text) {
    return String(text ?? '')
        .toLowerCase()
        .replaceAll('ä', 'ae')
        .replaceAll('ö', 'oe')
        .replaceAll('ü', 'ue')
        .replaceAll('ß', 'ss')
}

/** Markdown grob zu lesbarem Text: Links, Hervorhebung, Code-Zeichen, Kommentare weg. */
export function klartext(md) {
    return ohneSymbole(String(md ?? ''))
        .replace(/<!--[\s\S]*?-->/g, ' ')
        .replace(/\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]/g, ' ')
        .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
        .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
        .replace(/[*_`>#|]/g, ' ')
        .replace(/\s+/g, ' ')
        .trim()
}

/**
 * Eine Seite in Abschnitte zum Suchen: `{ titel, id, text }`. Der Text vor der ersten
 * Überschrift `##` gehört zur Seite selbst (ohne Anker).
 */
export function zerlege(markdown) {
    const abschnitte = []
    let aktuell = { titel: '', id: '', zeilen: [] }
    let imCode = false
    for (const zeile of String(markdown ?? '').split('\n')) {
        if (ZAUN.test(zeile)) imCode = !imCode
        const m = imCode ? null : /^(#{2,4})\s+(.+?)\s*#*\s*$/.exec(zeile)
        if (m) {
            abschnitte.push(aktuell)
            aktuell = { titel: m[2].replace(/[*_`]/g, '').trim(), id: ueberschriftId(m[2]), zeilen: [] }
        } else if (!/^#\s/.test(zeile)) {
            aktuell.zeilen.push(zeile)
        }
    }
    abschnitte.push(aktuell)
    return abschnitte
        .filter((a) => !AUSGELASSEN.has(a.titel))
        .map((a) => ({ titel: a.titel, id: a.id, text: klartext(a.zeilen.join('\n')) }))
        .filter((a) => a.titel || a.text)
}

/** Der Suchbestand für diese Einträge des Verzeichnisses (schon nach Rolle gefiltert). */
export function suchbestand(eintraege) {
    const bestand = []
    for (const e of eintraege) {
        for (const a of zerlege(hilfeText(e.file))) {
            bestand.push({
                seite: e.label,
                titel: a.titel || e.label,
                href: a.id ? `${e.path}#${a.id}` : e.path,
                text: a.text,
                _titel: falte(a.titel || e.label),
                _text: falte(a.text),
            })
        }
    }
    return bestand
}

function woerter(frage) {
    return [...new Set(falte(frage).split(/[^\p{L}\p{N}]+/u).filter((w) => w.length >= 2))]
}

function anzahl(heuhaufen, wort) {
    let n = 0
    for (let i = heuhaufen.indexOf(wort); i !== -1 && n < 5; i = heuhaufen.indexOf(wort, i + 1)) n++
    return n
}

function amWortanfang(heuhaufen, wort) {
    return new RegExp(`(^|[^\\p{L}\\p{N}])${wort.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`, 'u').test(heuhaufen)
}

/**
 * Ein Ausschnitt um den ersten Treffer, als Teile `{ text, treffer }` — die Oberfläche hebt
 * Treffer hervor, ohne HTML zusammenzubauen.
 */
export function ausschnitt(text, frage, laenge = 140) {
    // Umlaute falten verlängert den Text („ü“ → „ue“): Stellen im gefalteten Text passen dann
    // nicht mehr auf das Original. Gesucht wird deshalb im Original, kleingeschrieben.
    const klein = String(text).toLowerCase()
    const roh = [...new Set(String(frage).toLowerCase().split(/[^\p{L}\p{N}]+/u).filter((x) => x.length >= 2))]
    let start = -1
    for (const x of roh) {
        const i = klein.indexOf(x)
        if (i !== -1 && (start === -1 || i < start)) start = i
    }
    const von = Math.max(0, start - 40)
    let stueck = text.slice(von, von + laenge)
    if (von > 0) stueck = '… ' + stueck.replace(/^\S*\s/, '')
    if (von + laenge < text.length) stueck = stueck.replace(/\s\S*$/, '') + ' …'
    if (!roh.length) return [{ text: stueck, treffer: false }]
    const muster = new RegExp(`(${roh.map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'iu')
    // `split` mit Klammer: Teile mit ungeradem Index sind die Treffer.
    return stueck
        .split(muster)
        .map((t, i) => ({ text: t, treffer: i % 2 === 1 }))
        .filter((t) => t.text)
}

/** Treffer zur Frage, beste zuerst; `null` für eine Frage ohne Suchwort. */
export function suche(bestand, frage, max = 20) {
    const w = woerter(frage)
    if (!w.length) return null
    const treffer = []
    bestand.forEach((a, reihe) => {
        let punkte = 0
        for (const wort of w) {
            const imTitel = a._titel.includes(wort)
            const imText = anzahl(a._text, wort)
            if (!imTitel && !imText) return
            if (imTitel) punkte += amWortanfang(a._titel, wort) ? 15 : 10
            if (imText) punkte += imText + (amWortanfang(a._text, wort) ? 2 : 0)
        }
        treffer.push({ a, punkte, reihe })
    })
    treffer.sort((x, y) => y.punkte - x.punkte || x.reihe - y.reihe)
    return treffer.slice(0, max).map(({ a }) => ({
        seite: a.seite,
        titel: a.titel,
        href: a.href,
        ausschnitt: ausschnitt(a.text, frage),
    }))
}

/** Ab so wenigen Texttreffern kommt die Suche nach Sinn von selbst dazu. */
export const SINN_AB_WENIGER_ALS = 3

/**
 * Treffer nach Sinn für die Anzeige: ohne die, die schon die Textsuche zeigt, und mit
 * `seite` / `titel` aus dem Titel des Abschnitts („Seite › Abschnitt › Unterabschnitt“).
 */
export function sinnTreffer(liste, textTreffer) {
    const schon = new Set((textTreffer ?? []).map((t) => t.href))
    return (liste ?? [])
        .filter((t) => !schon.has(t.pfad))
        .map((t) => {
            const [seite, ...rest] = String(t.titel).split(' › ')
            return { seite, titel: rest.join(' › ') || seite, href: t.pfad }
        })
}
