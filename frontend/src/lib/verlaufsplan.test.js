import { describe, expect, it } from 'vitest'
import {
    ENTWURF_HINWEIS, ENTWURF_NUR_LESEN, PUFFER_TITEL, pufferUmschalten, abschnittFarbe, bezugText, entwurfHinweis, bezugsfeld, bilanzStand, dauerVorschlag, einheiten, hinweise, neuerAbschnitt, schuljahreZumAnlegen, tagText, teilen,
    umsetzen, verschieben, wochenBisZuDenFerien, wochenText, zeitraumText, zumSpeichern, spurKopf, spurOhnePlan, wochenThemen, vorschauSumme, GRUND_TEXT, anlegenKnopf, laufMeldung, vorschlagHinweise, vorschlagStand,
    planTitel, variantenWahl, gewaehlterWert, zeilenZusatz, jahresablauf,
} from './verlaufsplan.js'
import { ueColorIndex } from './planner.js'

// Ferienabschnitte 2025/26, wie der Server sie liefert
const FERIEN = [
    { von_woche: 1, bis_woche: 6, endet_mit: 'Herbstferien' },
    { von_woche: 7, bis_woche: 13, endet_mit: 'Weihnachtsferien' },
    { von_woche: 31, bis_woche: 37, endet_mit: 'Schuljahresende' },
]

describe('Texte', () => {
    it('Datum und Zeitraum', () => {
        expect(tagText('2025-09-15')).toBe('15.09.')
        expect(zeitraumText({ beginn: '2025-09-15', ende: '2025-10-10' })).toBe('15.09.–10.10.')
        expect(zeitraumText({ beginn: '2025-09-15', ende: '2025-09-15' })).toBe('15.09.')
        expect(zeitraumText({ beginn: null })).toBe('')
    })
    it('Wochen', () => {
        expect(wochenText({ von_woche: 5, bis_woche: 10 })).toBe('Woche 5–10')
        expect(wochenText({ von_woche: 3, bis_woche: 3 })).toBe('Woche 3')
    })
    it('Hinweise', () => {
        expect(hinweise({ ueber_ferien: ['Herbstferien'], vor_ferien: 'Weihnachtsferien',
            halbjahreswechsel: true, lang: true, ausserhalb: 2 })).toEqual([
            'über die Herbstferien', 'endet vor den Weihnachtsferien', 'Halbjahreswechsel',
            'länger als 6 Wochen', '2 Wochen nach Schuljahresende'])
        expect(hinweise({ ausserhalb: 1 })).toEqual(['1 Woche nach Schuljahresende'])
        expect(hinweise(null)).toEqual([])
    })
})

describe('bis zu den Ferien', () => {
    it('zählt bis zum Ende des Ferienabschnitts', () => {
        expect(wochenBisZuDenFerien(1, FERIEN)).toBe(6)
        expect(wochenBisZuDenFerien(5, FERIEN)).toBe(2)
        expect(wochenBisZuDenFerien(31, FERIEN)).toBe(7)
    })
    it('ohne Kalender oder hinter dem Schuljahr: null', () => {
        expect(wochenBisZuDenFerien(40, FERIEN)).toBeNull()
        expect(wochenBisZuDenFerien(1, undefined)).toBeNull()
    })
})

describe('Reihenfolge', () => {
    const l = ['a', 'b', 'c']
    it('verschieben', () => {
        expect(verschieben(l, 1, -1)).toEqual(['b', 'a', 'c'])
        expect(verschieben(l, 1, 1)).toEqual(['a', 'c', 'b'])
        expect(verschieben(l, 0, -1)).toBe(l)
        expect(verschieben(l, 2, 1)).toBe(l)
    })
    it('umsetzen', () => {
        expect(umsetzen(l, 0, 2)).toEqual(['b', 'c', 'a'])
        expect(umsetzen(l, 2, 0)).toEqual(['c', 'a', 'b'])
        expect(umsetzen(l, 1, 1)).toBe(l)
        expect(umsetzen(l, 1, 5)).toBe(l)
    })
})

describe('Farbe', () => {
    it('nach dem ersten Kapitel, ohne Kapitel keine', () => {
        const reihe = ['k1', 'k2']
        expect(abschnittFarbe({ kapitel_ids: ['k2', 'k1'] }, reihe)).toBe(ueColorIndex(1))
        expect(abschnittFarbe({ kapitel_ids: [] }, reihe)).toBeNull()
        expect(abschnittFarbe({ kapitel_ids: ['fremd'] }, reihe)).toBeNull()
    })
    it('sequenzgenau: nach dem Kapitel der ersten Sequenz', () => {
        const reihe = ['k1', 'k2']
        const opt = { planungsart: 'sequenz', kapitelVon: { s1: 'k1', s3: 'k2' } }
        expect(abschnittFarbe({ sequenz_ids: ['s3', 's1'], kapitel_ids: ['k1'] }, reihe, opt)).toBe(ueColorIndex(1))
        expect(abschnittFarbe({ sequenz_ids: ['fremd'] }, reihe, opt)).toBeNull()
    })
})

describe('Planungsart (Schritt 7)', () => {
    const CURRICULA = [{ kapitel: [
        { id: 'k1', titel: 'Ähnlichkeit', std: 12, sequenzen: [{ id: 's1', titel: 'Strahlensätze', std: 6 }] },
        { id: 'k2', titel: 'Pythagoras', std: 20, sequenzen: [] },
    ] }]
    it('Bezugsfeld', () => {
        expect(bezugsfeld('sequenz')).toBe('sequenz_ids')
        expect(bezugsfeld('kapitel')).toBe('kapitel_ids')
        expect(bezugsfeld(undefined)).toBe('kapitel_ids')
    })
    it('Einheiten der Curricula', () => {
        const e = einheiten(CURRICULA)
        expect(e.kapitelReihenfolge).toEqual(['k1', 'k2'])
        expect(e.kapitelVon).toEqual({ s1: 'k1' })
        expect([e.titel.s1, e.std.s1, e.std.k2]).toEqual(['Strahlensätze', 6, 20])
        expect(einheiten(undefined).kapitelReihenfolge).toEqual([])
    })
    it('Dauervorschlag aus Stunden', () => {
        expect(dauerVorschlag(8, 4)).toBe(2)
        expect(dauerVorschlag(6, 4)).toBe(2)
        expect(dauerVorschlag(1, 4)).toBe(1)
        expect(dauerVorschlag(null, 4)).toBeNull()
        expect(dauerVorschlag(8, null)).toBeNull()
    })
    it('Bezugstext je Planungsart', () => {
        const { titel } = einheiten(CURRICULA)
        const a = { sequenz_ids: ['s1', 'weg'], kapitel_ids: ['k2'] }
        expect(bezugText(a, 'sequenz', titel)).toBe('Strahlensätze, nicht mehr im Curriculum')
        expect(bezugText(a, 'kapitel', titel)).toBe('Pythagoras')
    })
})

describe('Anlegen und Liste', () => {
    it('neuer Abschnitt: eine Woche, ohne Bezüge', () => {
        expect(neuerAbschnitt()).toEqual({ id: null, titel: '', wochen: 1, kapitel_ids: [], sequenz_ids: [], notiz: '', puffer: false })
    })
    it('laufendes und nächstes Schuljahr', () => {
        expect(schuljahreZumAnlegen('2025/26')).toEqual(['2025/26', '2026/27'])
        expect(schuljahreZumAnlegen('2099/00')).toEqual(['2099/00', '2100/01'])
        expect(schuljahreZumAnlegen(undefined)).toEqual([])
    })
    it('teilt in laufend und Archiv', () => {
        const { aktuell, archiv } = teilen([
            { id: 1, schuljahr: '2026/27', stufe: 7 },
            { id: 2, schuljahr: '2025/26', stufe: 9 },
            { id: 3, schuljahr: '2025/26', stufe: 7 },
            { id: 4, schuljahr: '2023/24', stufe: 7, archiviert: true },
            { id: 5, schuljahr: '2024/25', stufe: 7, archiviert: true },
        ])
        expect(aktuell.map((p) => p.id)).toEqual([3, 2, 1])
        expect(archiv.map((p) => p.id)).toEqual([5, 4])
    })
})

describe('Bilanz', () => {
    it('mit Spielraum einer Wochenstunde', () => {
        expect(bilanzStand({ soll: 12, geplant: 16 }, 4)).toBe('passt')
        expect(bilanzStand({ soll: 12, geplant: 17 }, 4)).toBe('zu viel')
        expect(bilanzStand({ soll: 20, geplant: 12 }, 4)).toBe('zu wenig')
        expect(bilanzStand({ soll: null, geplant: 4 }, 4)).toBeNull()
        expect(bilanzStand({ soll: 4, geplant: null }, null)).toBeNull()
    })
})

describe('Speichern', () => {
    it('nur die gespeicherten Felder', () => {
        const aus = zumSpeichern([{ id: 'x', titel: 'A', wochen: '3', kapitel_ids: ['k'], notiz: '', von_woche: 1 }], 'sequenz')
        expect(aus).toEqual({ planungsart: 'sequenz', abschnitte: [{ id: 'x', titel: 'A', wochen: 3, kapitel_ids: ['k'], sequenz_ids: [], notiz: '', puffer: false }] })
    })
})

describe('Übernehmen (Schritt 6)', () => {
    it('Ziele: laufendes und nächstes, ohne das eigene', async () => {
        const { uebernahmeZiele } = await import('./verlaufsplan.js')
        expect(uebernahmeZiele('2025/26', '2024/25')).toEqual(['2025/26', '2026/27'])
        expect(uebernahmeZiele('2025/26', '2025/26')).toEqual(['2026/27'])
    })
    it('Ausgangspunkte: gleiches Fach und gleiche Stufe, anderes Jahr, neueste zuerst', async () => {
        const { ausgangspunkte } = await import('./verlaufsplan.js')
        const plaene = [
            { id: 1, subject_id: 3, stufe: 9, schuljahr: '2023/24' },
            { id: 2, subject_id: 3, stufe: 9, schuljahr: '2024/25' },
            { id: 3, subject_id: 3, stufe: 9, schuljahr: '2025/26' },
            { id: 4, subject_id: 3, stufe: 8, schuljahr: '2024/25' },
            { id: 5, subject_id: 4, stufe: 9, schuljahr: '2024/25' },
        ]
        expect(ausgangspunkte(plaene, 3, 9, '2025/26').map((p) => p.id)).toEqual([2, 1])
        expect(ausgangspunkte(plaene, 3, NaN, '2025/26')).toEqual([])
        expect(ausgangspunkte(plaene, 3, 0, '2025/26')).toEqual([])
    })
})

describe('Übersicht (Schritt 7)', () => {
    it('nach Schuljahr, darin nach Stufe', async () => {
        const { nachSchuljahr } = await import('./verlaufsplan.js')
        const g = nachSchuljahr([
            { id: 1, schuljahr: '2026/27', stufe: 7 },
            { id: 2, schuljahr: '2025/26', stufe: 9 },
            { id: 3, schuljahr: '2025/26', stufe: 7 },
        ], '2025/26')
        expect(g.map((x) => [x.schuljahr, x.text, x.plaene.map((p) => p.id)])).toEqual([
            ['2025/26', 'laufendes Schuljahr', [3, 2]],
            ['2026/27', 'kommendes Schuljahr', [1]],
        ])
        expect(nachSchuljahr(undefined, '2025/26')).toEqual([])
    })
    it('Zusatz der Zeile', async () => {
        const { zeilenZusatz } = await import('./verlaufsplan.js')
        expect(zeilenZusatz({ status: 'draft', wochen: 1, planungsart: 'sequenz' })).toBe(' · 1 Woche geplant · sequenzgenau')
        expect(zeilenZusatz({ status: 'active', beschlossen_am: '2026-11-25', wochen: 37, planungsart: 'kapitel' }))
            .toBe(' · beschlossen am 25.11.2026 · 37 Wochen geplant · kapitelgenau')
    })
})

describe('Verweise aus dem Curriculum (Schritt 7)', () => {
    const plaene = [
        { id: 'a', subject_id: 3, stufe: 7, schuljahr: '2025/26' },
        { id: 'b', subject_id: 3, stufe: 8, schuljahr: '2025/26' },
        { id: 'c', subject_id: 3, stufe: 9, schuljahr: '2026/27' },
        { id: 'd', subject_id: 4, stufe: 9, schuljahr: '2025/26' },
    ]
    it('Band: je Stufe ein Link', async () => {
        const { planVerweise } = await import('./verlaufsplan.js')
        expect(planVerweise(plaene, { fachId: 3, stufen: [7, 8], aktuell: '2025/26' })).toEqual([
            { href: '/knowledge/year-plans/a', text: 'Jahresverlaufsplan Kl. 7' },
            { href: '/knowledge/year-plans/b', text: 'Jahresverlaufsplan Kl. 8' },
        ])
    })
    it('eine Stufe: ein Link ohne Stufe im Text', async () => {
        const { planVerweise } = await import('./verlaufsplan.js')
        expect(planVerweise(plaene, { fachId: 3, stufen: [8], aktuell: '2025/26' }))
            .toEqual([{ href: '/knowledge/year-plans/b', text: 'Jahresverlaufsplan' }])
    })
    it('ohne Plan im laufenden Jahr: die Liste des Fachs', async () => {
        const { planVerweise } = await import('./verlaufsplan.js')
        expect(planVerweise(plaene, { fachId: 3, stufen: [9], aktuell: '2025/26' }))
            .toEqual([{ href: '/knowledge/year-plans?fach=3', text: 'Jahresverlaufspläne' }])
        expect(planVerweise(undefined, { fachId: 4, stufen: [], aktuell: '2025/26' }))
            .toEqual([{ href: '/knowledge/year-plans?fach=4', text: 'Jahresverlaufspläne' }])
    })
})

describe('Entwurfshinweis', () => {
    it('unterscheidet Fachschaft und Lesende, beschlossen ohne Hinweis', () => {
        expect(entwurfHinweis({ status: 'draft', darf_bearbeiten: true })).toBe(ENTWURF_HINWEIS)
        expect(entwurfHinweis({ status: 'draft', darf_bearbeiten: false })).toBe(ENTWURF_NUR_LESEN)
        expect(entwurfHinweis({ status: 'active', darf_bearbeiten: true })).toBe('')
        expect(entwurfHinweis(null)).toBe('')
    })
})

describe('Puffer', () => {
    it('schließt Bezüge aus und setzt den Titel nur, wenn keiner da ist', () => {
        const a = { titel: '', kapitel_ids: ['k'], sequenz_ids: ['s'], puffer: false }
        const p = pufferUmschalten(a)
        expect(p).toMatchObject({ puffer: true, kapitel_ids: [], sequenz_ids: [], titel: PUFFER_TITEL })
        expect(pufferUmschalten({ ...a, titel: 'Reserve' }).titel).toBe('Reserve')
        expect(pufferUmschalten(p)).toMatchObject({ puffer: false, titel: '' })
        expect(pufferUmschalten({ ...p, titel: 'Reserve' }).titel).toBe('Reserve')
    })

    it('Bezugstext und Speichern', () => {
        expect(bezugText({ puffer: true }, 'sequenz', {})).toBe('Puffer')
        expect(zumSpeichern([{ wochen: 2, puffer: true }], 'kapitel').abschnitte[0].puffer).toBe(true)
        expect(zumSpeichern([{ wochen: 2 }], 'kapitel').abschnitte[0].puffer).toBe(false)
    })
})

describe('Spur im Planer (Teil B)', () => {
    const KAP = [{ kapitel: [{ id: 'k1', titel: 'Ähnlichkeit', sequenzen: [{ id: 's1' }] }, { id: 'k2', titel: 'Pythagoras' }] }]
    const ANTWORT = {
        schuljahr: '2026/27', stufe: 9, grund: null,
        plan: {
            stufe: 9, status: 'active', beschlossen_am: '2026-10-03', planungsart: 'sequenz', curricula: KAP,
            abschnitte: [{ titel: 'Strahlensätze', sequenz_ids: ['s1'] }, { titel: '', puffer: true }, { titel: '' }],
        },
        abschnitt_je_woche: { '2026-W38': 0, '2026-W39': 1, '2026-W40': 2, '2026-W41': 7 },
    }

    it('Thema, Puffer und Farbe je Woche', () => {
        const t = wochenThemen(ANTWORT)
        expect(t['2026-W38']).toEqual({ nr: 1, titel: 'Strahlensätze', puffer: false, farbe: ueColorIndex(0, false) })
        expect(t['2026-W39']).toEqual({ nr: 2, titel: 'Puffer', puffer: true, farbe: null })
        expect(t['2026-W40']).toEqual({ nr: 3, titel: 'ohne Thema', puffer: false, farbe: null })
        expect(t['2026-W41']).toBeUndefined()   // Index ohne Abschnitt
        expect(wochenThemen({ plan: null })).toEqual({})
    })

    it('Kopf und Sätze ohne Plan', () => {
        expect(spurKopf(ANTWORT.plan)).toBe('Klasse 9 · beschlossen am 03.10.')
        expect(spurKopf({ stufe: 9, status: 'draft' })).toBe('Klasse 9 · Entwurf')
        expect(spurOhnePlan(ANTWORT)).toBe('')
        expect(spurOhnePlan({ grund: 'kein_plan', stufe: 9, schuljahr: '2026/27', plan: null }, 'Mathematik'))
            .toBe('Für Klasse 9 in Mathematik gibt es im Schuljahr 2026/27 noch keinen Jahresverlaufsplan der Fachschaft.')
        expect(spurOhnePlan({ grund: 'keine_stufe', plan: null })).toMatch(/unter Unterricht festlegen/)
        expect(spurOhnePlan({ grund: 'kein_fach', plan: null })).toBe('')
    })
})

describe('Einheiten aus dem Plan (Teil B, Schritt 5)', () => {
    it('Stand und Hinweise je Vorschlag', () => {
        expect(vorschlagStand({ anlegen: true, stunden: 4 })).toBe('neu, belegt 4 Stunden')
        expect(vorschlagStand({ anlegen: true, stunden: 0, ohne_termine: true })).toBe('neu, noch ohne Termine')
        expect(vorschlagStand({ anlegen: false, grund: 'puffer' })).toBe(GRUND_TEXT.puffer)
        expect(vorschlagStand({ anlegen: false, grund: 'unbekannt' })).toBe('übersprungen')
        expect(vorschlagHinweise({ anlegen: true, belegt: 1, kapitel_fehlt: true })).toEqual([
            'Das Kapitel ist nicht mehr im Curriculum; die Einheit bekommt keins.',
            '1 Stunde in diesen Wochen ist schon belegt und bleibt, wie sie ist.',
        ])
        expect(vorschlagHinweise({ anlegen: true, belegt: 2 })[0]).toBe('2 Stunden in diesen Wochen sind schon belegt und bleiben, wie sie sind.')
        expect(vorschlagHinweise({ anlegen: false, belegt: 2 })).toEqual([])
        expect(vorschlagHinweise({ anlegen: false, grund: 'vorbei', kapitel_fehlt: true })).toEqual([])
    })

    it('Knopf und Meldung', () => {
        expect(anlegenKnopf({ neu: 3 })).toBe('3 Einheiten anlegen')
        expect(anlegenKnopf({ neu: 1 })).toBe('1 Einheit anlegen')
        expect(anlegenKnopf({ neu: 0 })).toBe('Nichts anzulegen')
        expect(laufMeldung({ einheiten: 2, stunden: 1 })).toBe('2 Einheiten aus dem Jahresverlaufsplan angelegt, 1 Stunde belegt.')
        expect(laufMeldung({ einheiten: 0 })).toBe('Es gab nichts anzulegen.')
        expect(laufMeldung({ einheiten: 1, stunden: 0 })).toBe('1 Einheit aus dem Jahresverlaufsplan angelegt.')
        expect(vorschauSumme({ neu: 2, stunden: 9 })).toBe('Neu: 2 Einheiten, zusammen 9 Stunden. Danach kannst du das Anlegen rückgängig machen.')
        expect(vorschauSumme({ neu: 2, stunden: 0 })).toMatch(/^Neu: 2 Einheiten, noch ohne Termine\./)
        expect(vorschauSumme({ neu: 0 })).toBe('Aus diesem Plan ist nichts mehr anzulegen.')
    })

    it('Jeder Grund des Servers hat einen Text', () => {
        // app/planning/verlaufsplan_vorlage.py
        for (const g of ['puffer', 'kapitel_vorhanden', 'schon_angelegt', 'vorbei', 'nach_schuljahresende', 'belegt']) {
            expect(GRUND_TEXT[g]).toBeTruthy()
        }
    })
})

describe('themaNachWahl (0.64)', () => {
  it('folgt der ersten Wahl, solange niemand selbst schreibt', async () => {
    const { themaNachWahl } = await import('./verlaufsplan.js')
    const t = { k1: 'Dichte', k2: 'Auftrieb' }
    expect(themaNachWahl('', [], ['k1'], t)).toBe('Dichte')
    expect(themaNachWahl('Dichte', ['k1'], ['k2'], t)).toBe('Auftrieb')
    expect(themaNachWahl('Dichte', ['k1'], ['k1', 'k2'], t)).toBe('Dichte')
    expect(themaNachWahl('Dichte', ['k1'], [], t)).toBe('')
    expect(themaNachWahl('Eigenes Thema', ['k1'], ['k2'], t)).toBe('Eigenes Thema')
    expect(themaNachWahl(null, [], [], t)).toBe('')
  })
})

describe('Varianten (BJ, Schritt 4)', () => {
    const std = { id: 'a', variante: 'Standard', standard: true, status: 'active' }
    const projekt = { id: 'b', variante: 'Projekt', standard: false, status: 'active' }
    const entwurf = { id: 'c', variante: 'Zwei', standard: false, status: 'draft' }

    it('Titel nennt nur eine Nicht-Standard-Variante', () => {
        expect(planTitel({ stufe: 9, variante: 'Standard', standard: true })).toBe('Klasse 9')
        expect(planTitel({ stufe: 9, variante: 'Projekt', standard: false })).toBe('Klasse 9 · Projekt')
        expect(spurKopf({ stufe: 9, variante: 'Projekt', standard: false, status: 'active', beschlossen_am: '2026-10-03' }))
            .toBe('Klasse 9 · Projekt · beschlossen am 03.10.')
    })

    it('Auswahl nur bei mehreren Varianten; Entwürfe gesperrt; Standard mit leerem Wert', () => {
        expect(variantenWahl({ varianten: [std] })).toEqual([])
        const wahl = variantenWahl({ varianten: [std, projekt, entwurf] })
        expect(wahl.map((o) => [o.wert, o.gesperrt])).toEqual([['', false], ['b', false], ['c', true]])
        expect(wahl[2].text).toContain('noch nicht beschlossen')
    })

    it('Gewählter Wert: die Variante der Gruppe, sonst Standard', () => {
        expect(gewaehlterWert({ plan: { id: 'b', standard: false }, verlaufsplan_id: 'b' })).toBe('b')
        expect(gewaehlterWert({ plan: { id: 'a', standard: true }, verlaufsplan_id: null })).toBe('')
        expect(gewaehlterWert({ plan: { id: 'a', standard: true }, verlaufsplan_id: 'a' })).toBe('')
        expect(gewaehlterWert({ plan: null, verlaufsplan_id: 'b' })).toBe('')
    })

    it('Gruppenzahl in der Übersicht', () => {
        expect(zeilenZusatz({ status: 'active', beschlossen_am: '2026-10-03', wochen: 10, planungsart: 'kapitel', gruppen: 3 }))
            .toBe(' · beschlossen am 03.10.2026 · 10 Wochen geplant · kapitelgenau · 3 Gruppen')
        expect(zeilenZusatz({ status: 'draft', wochen: 1, planungsart: 'sequenz', gruppen: 1 }))
            .toBe(' · 1 Woche geplant · sequenzgenau · 1 Gruppe')
    })

    it('Ohne Standardvariante: Hinweis „Variante wählen“', () => {
        expect(spurOhnePlan({ grund: 'variante_waehlen', stufe: 9, schuljahr: '2026/27' }, 'Mathe'))
            .toContain('keine Standardvariante')
    })
})

describe('Jahresablauf der Varianten (BJ, Schritt 4c)', () => {
    const curricula = [{ kapitel: [
        { id: 'k1', titel: 'Ähnlichkeit', sequenzen: [] },
        { id: 'k2', titel: 'Pythagoras', sequenzen: [] },
    ] }]
    const woche = (nr) => ({ nr, montag: new Date(Date.UTC(2025, 8, 15 + (nr - 1) * 7)).toISOString().slice(0, 10) })
    const wochen = Array.from({ length: 6 }, (_, i) => woche(i + 1))
    const lage = (abschnitte, ferien = []) => ({ belegt: 6, unterrichtswochen: 6, frei: 0, wochen, ferien, abschnitte })
    const plan = (extra) => ({ curricula, planungsart: 'kapitel', ...extra })
    // Standard: k1 in Woche 1–3, k2 in 4–6
    const std = plan({ id: 'a', variante: 'Standard', standard: true, status: 'active', gruppen: 2,
        abschnitte: [{ id: 'x', wochen: 3, kapitel_ids: ['k1'] }, { id: 'y', wochen: 3, kapitel_ids: ['k2'] }],
        lage: lage([{ id: 'x', von_woche: 1, bis_woche: 3 }, { id: 'y', von_woche: 4, bis_woche: 6 }],
            [{ name: 'Herbstferien', nach_woche: 3 }]) })
    // Projekt: k2 zuerst, k1 danach; Woche 1–2 teilen sich nichts
    const projekt = plan({ id: 'b', variante: 'Projekt', standard: false, status: 'draft', gruppen: 1,
        abschnitte: [{ id: 'p', wochen: 3, kapitel_ids: ['k2'] }, { id: 'q', wochen: 3, kapitel_ids: ['k1'] }],
        lage: lage([{ id: 'p', von_woche: 1, bis_woche: 3 }, { id: 'q', von_woche: 4, bis_woche: 6 }]) })

    it('Spalten und Kalenderwochen', () => {
        const j = jahresablauf([std, projekt])
        expect(j.spalten.map((s) => [s.name, s.gruppen])).toEqual([['Standardvariante', 2], ['Projekt', 1]])
        expect(j.wochen.map((w) => w.kw)).toEqual(['38', '39', '40', '41', '42', '43'].map((n) => `KW\u00a0${n}`))
    })

    it('Zellen laufen über ihre Wochen; die erste Woche ist als Start markiert', () => {
        const j = jahresablauf([std, projekt])
        expect(j.wochen[0].zellen[0]).toMatchObject({ titel: 'Ähnlichkeit', start: true })
        expect(j.wochen[1].zellen[0]).toMatchObject({ titel: 'Ähnlichkeit', start: false })
        expect(j.wochen[0].zellen[1]).toMatchObject({ titel: 'Pythagoras', start: true })
    })

    it('Unterschied je Woche, wenn die Varianten dort verschiedene Kapitel haben', () => {
        const j = jahresablauf([std, projekt])
        expect(j.wochen.map((w) => w.unterschied)).toEqual([true, true, true, true, true, true])
        // Gleiche Reihenfolge: keine Unterschiede
        const gleich = jahresablauf([std, plan({ id: 'c', variante: 'Gleich', standard: false, status: 'draft',
            abschnitte: std.abschnitte, lage: std.lage })])
        expect(gleich.wochen.every((w) => !w.unterschied)).toBe(true)
    })

    it('Eine Variante ohne Abschnitt in einer Woche ist ein Unterschied', () => {
        const kurz = plan({ id: 'd', variante: 'Kurz', standard: false, status: 'draft',
            abschnitte: [{ id: 'x', wochen: 2, kapitel_ids: ['k1'] }],
            lage: lage([{ id: 'x', von_woche: 1, bis_woche: 2 }]) })
        const j = jahresablauf([std, kurz])
        expect(j.wochen[0].unterschied).toBe(false)
        expect(j.wochen[2].zellen[1]).toBeNull()
        expect(j.wochen[2].unterschied).toBe(true)
    })

    it('Ferien nach der Woche, mit der sie beginnen', () => {
        expect(jahresablauf([std, projekt]).ferien).toEqual({ 3: ['Herbstferien'] })
    })

    it('Ohne Kalender keine Wochen', () => {
        expect(jahresablauf([std, { ...projekt, lage: null }]).wochen).toEqual([])
    })
})
