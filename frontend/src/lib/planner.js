// Utilities für die Unterrichtsplanungs-UI

export const UE_PALETTE = [
    ['#4a7fb5', '#7aabdf'],
    ['#5ba37a', '#85c9a0'],
    ['#b07fb8', '#d4a8da'],
    ['#c9504a', '#e88080'],
    ['#c9a227', '#e8c55f'],
    ['#4a97b5', '#7ac5df'],
    ['#a87f5b', '#d4a880'],
    ['#7f9ab5', '#a8c5da'],
]

/** Gibt die Palettenfarbe zum Farb-Index zurück (Light- oder Dark-Variante). */
export function ueColorIndex(farbe = 0, dark = false) {
    const pair = UE_PALETTE[(farbe ?? 0) % UE_PALETTE.length]
    return dark ? pair[1] : pair[0]
}

/** Gibt die Farbe einer UE zurück (Light- oder Dark-Variante). */
export function ueColor(unit, dark = false) {
    return ueColorIndex(unit?.metadata_?.farbe ?? 0, dark)
}

/**
 * ISO-Wochennummer und zugehöriges Jahr für einen Datum-String (YYYY-MM-DD).
 *
 * Bewusst durchgängig UTC: Würde man mit lokalen Date-Objekten rechnen, verschiebt
 * der Sommerzeit-Übergang (ein 23-Stunden-Tag Ende März) die Millisekunden-Differenz
 * unter eine 7-Tage-Grenze und liefert über die Umstellung hinweg falsche Wochen.
 */
export function isoWeek(dateStr) {
    const d = new Date(dateStr + 'T00:00:00Z')
    const dow = (d.getUTCDay() + 6) % 7 // Mon=0 … Sun=6
    d.setUTCDate(d.getUTCDate() - dow + 3) // auf den Donnerstag derselben ISO-Woche
    const thursday = d.getTime()
    const year = d.getUTCFullYear()
    const jan1Dow = (new Date(Date.UTC(year, 0, 1)).getUTCDay() + 6) % 7
    const firstThursday = Date.UTC(year, 0, 1 + ((3 - jan1Dow + 7) % 7))
    const week = 1 + Math.round((thursday - firstThursday) / 604800000)
    return { week, year }
}

/** Wochentag-Index (Mo=0 … So=6), UTC-basiert. */
export function weekdayIndex(dateStr) {
    return (new Date(dateStr + 'T00:00:00Z').getUTCDay() + 6) % 7
}

/** "KW 42" */
export function kwLabel(dateStr) {
    const { week } = isoWeek(dateStr)
    return `KW ${week}`
}

/** "Mo", "Di", … */
export function weekdayLabel(dateStr) {
    const d = new Date(dateStr + 'T00:00:00')
    const idx = (d.getDay() + 6) % 7
    return ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'][idx]
}

/** "22.9." */
export function dateLabel(dateStr) {
    const d = new Date(dateStr + 'T00:00:00')
    return d.toLocaleDateString('de-DE', { day: 'numeric', month: 'numeric' })
}

/** "3. Std" oder "5.–6. Std" */
export function periodLabel(slot) {
    if (!slot.start_period) return ''
    if (slot.periods >= 2) return `${slot.start_period}.–${slot.start_period + 1}. Std`
    return `${slot.start_period}. Std`
}

export const PRIO_COLORS = {
    kern:       ['#4a7fb5', '#7aabdf'],
    uebung:     ['#5ba37a', '#85c9a0'],
    vertiefung: ['#b07fb8', '#d4a8da'],
}

export const PRIO_LABELS = {
    kern: 'Kern',
    uebung: 'Übung',
    vertiefung: 'Vertiefung',
}

export const KATEGORIE_LABELS = {
    unterricht: 'Unterricht',
    pruefung: 'Prüfung',
    puffer: 'Puffer',
    ausfall: 'Ausfall',
    verlegt: 'Verlegt',
    vertretung: 'Vertretung',
}

/**
 * Wie weit der Stundenentwurf einer Slot-Zeile gediehen ist.
 *
 * **Warum es die Stufe „Idee" braucht.** Ein angelegter, aber noch leerer Entwurf
 * sah in der Jahresplanung genauso aus wie ein ausgearbeiteter: Thema fett,
 * verlinkt, anklickbar. Erst beim Öffnen zeigte sich, dass nichts drinsteht. Von den
 * drei Stufen des Todo-Eintrags waren die anderen beiden längst sichtbar —
 * „nachbereitet" als eigenes Abzeichen, „kein Entwurf" am kursiven Thema und am
 * Knopf „Stundenentwurf anlegen". Diese eine fehlte.
 *
 * **Die Nachbereitung steht bewusst nicht hier drin.** Sie ist keine Stufe des
 * Entwurfs, sondern eine Aussage über die gehaltene Stunde, und das Abzeichen dafür
 * gibt es schon. Sie zusätzlich als Rückgabewert zu führen hieße, dieselbe Tatsache
 * an zwei Stellen zu kennen — die Fehlerquelle, die dieses Projekt am häufigsten
 * einholt. Ob der Hinweis trotz Nachbereitung erscheint, entscheidet deshalb die
 * aufrufende Zeile.
 *
 * @param {{stunde_node_id?: string|null, hat_phasen?: boolean}|null} slot
 * @returns {'keiner'|'idee'|'entwurf'}
 */
export function entwurfsStand(slot) {
    if (!slot?.stunde_node_id) return 'keiner'
    return slot.hat_phasen ? 'entwurf' : 'idee'
}

/**
 * Gruppiert Slots nach Kalenderwochen und fügt Ferien- und Halbjahresbänder ein.
 *
 * Feiertage und unterrichtsfreie Tage werden als Sondertag-Zeilen eingefügt —
 * aber nur an Wochentagen, an denen die Gruppe tatsächlich unterrichtet (aus den
 * Slots abgeleitet, je Halbjahr). So ersetzt der Sondertag genau die Stunde, die
 * an diesem Tag ausfiele: Fällt ein Slot auf einen Sondertag (z. B. weil das
 * Raster vor der Pflege der school_year.yaml erzeugt wurde), wird der Slot
 * unterdrückt und die Sondertag-Zeile **an seiner Stelle** gezeigt — nie beides.
 * Liegt der einzige Unterrichtstag einer Woche auf dem Sondertag, erscheint die
 * Woche trotzdem (mit nur der Sondertag-Zeile).
 *
 * Jede Woche erhält eine `rows`-Liste aus gemischten Einträgen:
 * `{ kind: 'slot', slot, date }` und `{ kind: 'special', art, name, date }`,
 * chronologisch sortiert.
 *
 * @param {Array} slots - LessonSlot-Objekte aus dem Overview-Endpoint
 * @param {{ ferien?: Array, feiertage?: Array, unterrichtsfreie?: Array, halbjahreswechsel?: string, beginn?: string, ende?: string }} calendar
 * @returns Array of items:
 *   { type: 'week', key, week, year, slots, rows }
 *   { type: 'ferien', key, name, von, bis }
 *   { type: 'halbjahr', key }
 */
export function groupSlotsByWeek(
    slots,
    { ferien = [], feiertage = [], unterrichtsfreie = [], halbjahreswechsel, beginn, ende } = {},
) {
    if (!slots?.length) return []

    const sorted = [...slots].sort((a, b) => a.date.localeCompare(b.date))
    // Sondertage werden am Schuljahr begrenzt (nicht am Slot-Bereich): Fällt der
    // letzte Unterrichtstag des Jahres auf einen unterrichtsfreien Tag, läge er
    // hinter dem letzten Slot und würde sonst verschwinden — der Plan endete
    // kommentarlos vorzeitig. Fallback auf den Slot-Bereich, falls nicht gesetzt.
    const rangeStart = beginn ?? sorted[0].date
    const rangeEnd = ende ?? sorted.at(-1).date

    // Unterrichtswochentage der Gruppe je Halbjahr (Mo=0 … So=6) aus den Slots ableiten.
    const teachWd = new Map() // halbjahr → Set<weekday>
    for (const slot of sorted) {
        if (!teachWd.has(slot.halbjahr)) teachWd.set(slot.halbjahr, new Set())
        teachWd.get(slot.halbjahr).add(weekdayIndex(slot.date))
    }

    const hjOf = (dateStr) =>
        halbjahreswechsel && dateStr >= halbjahreswechsel ? 2 : 1
    const inFerien = (dateStr) =>
        ferien.some((f) => f.von <= dateStr && dateStr <= f.bis)

    // Relevante Sondertage bestimmen: im Planungszeitraum, kein Ferientag und an
    // einem Unterrichtswochentag der Gruppe (im jeweiligen Halbjahr).
    const specialByDate = new Map() // datum → { art, name }
    for (const t of [
        ...feiertage.map((t) => ({ ...t, art: 'feiertag' })),
        ...unterrichtsfreie.map((t) => ({ ...t, art: 'unterrichtsfrei' })),
    ]) {
        if (!t.datum || t.datum < rangeStart || t.datum > rangeEnd) continue
        if (inFerien(t.datum)) continue
        if (!teachWd.get(hjOf(t.datum))?.has(weekdayIndex(t.datum))) continue
        if (!specialByDate.has(t.datum)) {
            specialByDate.set(t.datum, { art: t.art, name: t.name ?? null })
        }
    }

    const byWeek = new Map()
    const ensureWeek = (dateStr) => {
        const { week, year } = isoWeek(dateStr)
        const key = `${year}-W${String(week).padStart(2, '0')}`
        if (!byWeek.has(key)) byWeek.set(key, { key, week, year, slots: [], special: [] })
        return byWeek.get(key)
    }

    // Slots einsortieren — außer wenn ihr Datum ein Sondertag ist (dann ersetzt
    // ihn die Sondertag-Zeile; ein solcher Slot ist veralteter Rasterstand).
    for (const slot of sorted) {
        if (specialByDate.has(slot.date)) continue
        ensureWeek(slot.date).slots.push(slot)
    }
    // Sondertage einsortieren (legt bei Bedarf eine ansonsten leere Woche an).
    for (const [datum, info] of specialByDate) {
        ensureWeek(datum).special.push({
            kind: 'special',
            art: info.art,
            name: info.name,
            date: datum,
        })
    }

    // Repräsentatives Erst-/Letztdatum einer Woche (Slots + Sondertage gemischt).
    const weekDates = (w) => [
        ...w.slots.map((s) => s.date),
        ...w.special.map((s) => s.date),
    ]
    const repFirst = (w) => weekDates(w).reduce((a, b) => (b < a ? b : a))
    const repLast = (w) => weekDates(w).reduce((a, b) => (b > a ? b : a))
    const weekHj = (w) => (w.slots.length ? w.slots[0].halbjahr : hjOf(repFirst(w)))

    const weekKeys = [...byWeek.keys()].sort()
    const items = []
    let halbjahrInserted = false
    const gezeigteFerien = new Set()

    for (let i = 0; i < weekKeys.length; i++) {
        const weekData = byWeek.get(weekKeys[i])

        if (i > 0) {
            const prevData = byWeek.get(weekKeys[i - 1])
            const gapStart = new Date(repLast(prevData) + 'T00:00:00')
            gapStart.setDate(gapStart.getDate() + 1)
            const gapEnd = new Date(repFirst(weekData) + 'T00:00:00')
            gapEnd.setDate(gapEnd.getDate() - 1)

            // Ferien-Bänder im Gap
            //
            // ⚠️ **Jeder Ferienblock nur einmal.** Diese Schleife läuft je **Lücke**
            // zwischen zwei Unterrichtswochen. Liegt ein Termin *innerhalb* der Ferien
            // (Nachschreibtermin, Import, fehlerhaft erzeugter Slot), überlappt derselbe
            // Block die Lücke davor **und** die dahinter — und stand zweimal in der
            // Liste. Im Markup bekamen beide denselben Schlüssel, Svelte brach mit
            // `each_key_duplicate` ab, und die **ganze** Jahresplanung blieb unsichtbar
            // (Betatest 23.09.2026, eine Klasse betroffen).
            if (gapStart <= gapEnd) {
                for (const f of ferien) {
                    const fStart = new Date(f.von + 'T00:00:00')
                    const fEnd = new Date(f.bis + 'T00:00:00')
                    if (fStart > gapEnd || fEnd < gapStart) continue
                    const key = `ferien-${f.von}-${f.bis}-${f.name ?? ''}`
                    if (gezeigteFerien.has(key)) continue
                    gezeigteFerien.add(key)
                    items.push({ type: 'ferien', key, name: f.name, von: f.von, bis: f.bis })
                }
            }

            // Halbjahresbruch zwischen HJ1-Ende und HJ2-Beginn
            if (!halbjahrInserted && weekHj(prevData) === 1 && weekHj(weekData) === 2) {
                items.push({ type: 'halbjahr', key: 'halbjahr' })
                halbjahrInserted = true
            }
        }

        const rows = [
            ...weekData.slots.map((s) => ({ kind: 'slot', slot: s, date: s.date })),
            ...weekData.special,
        ].sort((a, b) => a.date.localeCompare(b.date))

        items.push({
            type: 'week',
            key: weekData.key,
            week: weekData.week,
            year: weekData.year,
            slots: weekData.slots,
            rows,
        })
    }

    return items
}

/**
 * Ergänzt fehlende Phasen-Kennungen, ohne vorhandene anzutasten.
 *
 * Die Kennung ist Referenz, kein Beiwerk: `phasen_status` schlüsselt danach, die
 * Übertragung wählt Phasen darüber aus, und die Materialkanten vermerken, in
 * welchen Phasen ein Baustein vorkommt. Eine neu vergebene Kennung ließe diese
 * Verweise ins Leere laufen — deshalb wird nur ergänzt, nie ersetzt.
 *
 * ⚠️ **Auf die Reihenfolge kommt es an.** Bis 09/2026 stand hier
 * `{ id: p.id ?? crypto.randomUUID(), ...p }` — der Spread *hinter* der Zuweisung.
 * Bringt der Server eine Phase mit `id: null` mit (und das tut er:
 * `patch_lesson` speichert mit `exclude_none=False`), überschreibt der Spread die
 * eben erzeugte Kennung wieder mit `null`. Nur wenn der Schlüssel ganz fehlte,
 * überlebte sie. Der Fehler ist still: Es sieht aus, als würden Kennungen
 * vergeben.
 *
 * @param {Array<object>} phasen
 * @returns {Array<object>}
 */
export function mitPhasenKennungen(phasen) {
    return (phasen ?? []).map((p) => ({
        ...p,
        id: typeof p?.id === 'string' && p.id.trim() ? p.id : crypto.randomUUID(),
    }))
}

/** Was eine Nachbereitung über eine Phase sagen kann (`NACHBEREITUNG_STATI` im Backend). */
const NACHBEREITUNG_STATI = ['erledigt', 'offen', 'gestrichen']

/**
 * Die Vorbelegung der Nachbereitungsknöpfe: `phase_id → Status`.
 *
 * Ein gespeicherter Status bleibt stehen — eine vorab gestrichene Phase beginnt als
 * „gestrichen", nicht als „erledigt". Alles andere (kein Status, „geplant" aus einer
 * Übertragung) beginnt als „erledigt". Dieselbe Regel wie `vorbelegung()` in
 * `backend/app/planning/review_service.py`; bis 0.13.0 begann hier jede Phase als
 * „erledigt", und das Absenden überschrieb den gespeicherten Stand.
 *
 * @param {Array<object>} phasen
 * @returns {Record<string, string>}
 */
export function nachbereitungsVorbelegung(phasen) {
    const stati = {}
    for (const p of phasen ?? []) {
        stati[p?.id ?? ''] = NACHBEREITUNG_STATI.includes(p?.status) ? p.status : 'erledigt'
    }
    return stati
}

/**
 * Wochenschlüssel `JJJJ-Wnn` eines Kalendertags in **Ortszeit** — derselbe, den
 * `groupSlotsByWeek` an die Wochen hängt.
 *
 * @param {Date} tag
 */
export function wochenSchluessel(tag = new Date()) {
    const ds = `${tag.getFullYear()}-${String(tag.getMonth() + 1).padStart(2, '0')}-${String(tag.getDate()).padStart(2, '0')}`
    const { week, year } = isoWeek(ds)
    return `${year}-W${String(week).padStart(2, '0')}`
}

/**
 * Zu welcher Woche „Aktuelle Woche" springt (0.21) — und der Sprung beim Öffnen.
 *
 * Die Woche von heute; in Ferien (keine eigene Woche in der Liste) die nächste folgende;
 * nach dem letzten Termin die letzte. `null` ohne Wochen.
 *
 * @param {string[]} schluessel  Wochenschlüssel der Liste, aufsteigend
 * @param {string} heute         Wochenschlüssel von heute
 */
export function zielwoche(schluessel, heute) {
    if (!schluessel?.length) return null
    if (schluessel.includes(heute)) return heute
    return schluessel.find((k) => k > heute) ?? schluessel.at(-1)
}
