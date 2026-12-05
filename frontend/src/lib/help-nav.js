/**
 * Das Inhaltsverzeichnis der Hilfe (Paket 8, AP1/AP2).
 *
 * ⚠️ **Die Liste steht seit 0.69 in `docs/user/hilfe.yaml`**, nicht mehr hier. Dort liest sie
 * auch das Backend: Der Chat braucht die Rolle je Seite, damit Schüler:innen keine Abschnitte
 * für Lehrkräfte bekommen (Päckchen BI, F5). Felder und Begründungen stehen in der Datei.
 *
 * ⚠️ **Warum es die Liste gibt:** Bis zum 26.09.2026 kostete jede Seite ein eigenes
 * Verzeichnis mit einer `+page.svelte`, die immer dasselbe tat. Acht von achtzehn
 * Dokumenten hatten keins und waren in der Anwendung unerreichbar — darunter
 * `stundenplan.md`, das vier Tage zuvor deutlich erweitert worden war. `help_nav.test.js`
 * hält die Liste gegen `docs/user/`, in beide Richtungen.
 */
import yaml from 'js-yaml'
import roh from '$docs/hilfe.yaml?raw'
import { branding } from '$lib/branding.js'

/** @type {{ label: string, slug: string, file: string, gruppe: string, fuer?: 'teacher'|'admin'|'review', geschuetzt?: boolean, path: string }[]} */
export const helpNav = /** @type {any[]} */ (yaml.load(roh))
    .map((e) => ({ ...e, path: e.slug ? `/help/${e.slug}` : '/help' }))

/**
 * Seiten, die es unter anderem Namen gab: alt → neu. Lesezeichen und Links aus älteren
 * Neuigkeiten kommen so an. 0.40: Die Hilfe zum Wissensbereich hieß „Kontextspeicher“
 * (`/help/kontext`) und heißt jetzt „Bibliothek“.
 */
export const UMBENANNTE_HILFE = { kontext: 'bibliothek' }

/** Der Eintrag zu einem Pfadstück — `''` ist die Übersicht. */
export function helpEintrag(slug) {
    return helpNav.find((e) => e.slug === (slug ?? '')) ?? null
}

/**
 * Das Verzeichnis für diese Rolle.
 *
 * ⚠️ **Nur das Verzeichnis, nicht der Zugang.** Eine Schülerin, die „Schulcurriculum"
 * und „Stundenplan übernehmen" gelistet sieht, sucht nach Funktionen, die es für sie
 * nicht gibt. Wer den Pfad kennt, liest die Seite trotzdem — dafür gibt es `geschuetzt`,
 * und das steht an genau einer Seite.
 */
export function sichtbareHilfe(rollen) {
    const hat = (r) => (rollen ?? []).includes(r)
    return helpNav.filter((e) => {
        if (e.fuer === 'admin') return hat('admin')
        // Krisenteam (0.85, BV): die Anleitung des Teams; Admins sehen wie überall alles.
        if (e.fuer === 'review') return hat('review') || hat('admin')
        if (e.fuer === 'teacher') return hat('teacher') || hat('admin')
        return true
    })
}

/**
 * Das Verzeichnis in Gruppen (BN, 0.82): `[{ gruppe, eintraege }]` in der Reihenfolge der
 * Einträge. Gruppen ohne Eintrag gibt es nicht — wer gefiltert hat, verliert leere
 * Überschriften von selbst.
 */
export function inGruppen(eintraege) {
    const gruppen = []
    for (const e of eintraege) {
        const letzte = gruppen.at(-1)
        if (letzte?.gruppe === e.gruppe) letzte.eintraege.push(e)
        else gruppen.push({ gruppe: e.gruppe, eintraege: [e] })
    }
    return gruppen
}

/**
 * Platzhalter für den Namen der Plattform in `docs/user` (BN, 0.82). Der Name ist je Schule
 * anders (`PUBLIC_SCHOOL_NAME`); fest „ki@schule“ in der Hilfe stimmte fast nirgends. Das
 * Backend setzt beim Übernehmen in den Chat denselben Namen ein (`app/context/hilfe.py`).
 */
export const PLATZHALTER_PLATTFORM = '{{plattform}}'

/** Hilfetext mit dem Namen der Plattform statt des Platzhalters. */
export function mitPlattformname(text, name = branding.name) {
    return (text ?? '').replaceAll(PLATZHALTER_PLATTFORM, name)
}

/**
 * Die Übersicht in Stücke (BN Schritt 9): Text aus `README.md` und dazwischen, was die Seite
 * selbst einsetzt. `<!-- einstieg -->` wird zum Hinweis je Rolle, `<!-- verzeichnis -->` zum
 * Inhaltsverzeichnis aus `hilfe.yaml`. Ergebnis: `[{ art: 'text', text } | { art: 'einstieg' } |
 * { art: 'verzeichnis' }]`. Ohne Marken bleibt es ein Stück Text.
 */
export function uebersichtTeile(markdown) {
    const teile = []
    String(markdown ?? '').split(/<!--\s*(einstieg|verzeichnis)\s*-->/).forEach((stueck, i) => {
        if (i % 2) teile.push({ art: stueck })
        else if (stueck.trim()) teile.push({ art: 'text', text: stueck })
    })
    return teile
}

/** Der Hinweis „Neu hier?“ oben auf der Übersicht: Lehrkräfte und Schüler:innen getrennt. */
export function einstiegFuer(rollen) {
    const lehrkraft = (rollen ?? []).some((r) => r === 'teacher' || r === 'admin')
    return lehrkraft
        ? '> [!TIP]\n> **Neu hier?** [Die ersten 30 Minuten](erste-30-minuten.md) führen dich von der Anmeldung bis zum ersten Jahresplan.'
        : '> [!TIP]\n> **Neu hier?** [Für Schüler:innen](schueler.md) erklärt in kurzen Worten, was das hier ist, wer deine Chats sieht und wie du KI-Ergebnisse angibst.'
}
