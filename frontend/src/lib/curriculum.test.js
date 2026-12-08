import { describe, it, expect } from 'vitest'
import { lernsequenzStd, kapitelStd, curriculumStd, ersetztHinweis, toteVerweiseBeschriftungen, entwurfHinweis, ENTWURF_HINWEIS, ENTWURF_NUR_LESEN, vorlageHinweis, quelleText, darfCurriculaAnlegen, darfCurriculaImportieren, verlassenArt } from './curriculum.js'

describe('lernsequenzStd', () => {
    it('liest eine Zahl', () => {
        expect(lernsequenzStd({ metadata: { std: 5 } })).toBe(5)
    })
    it('parst einen String', () => {
        expect(lernsequenzStd({ metadata: { std: '3' } })).toBe(3)
    })
    it('fehlende/leere/ungültige Werte → 0', () => {
        expect(lernsequenzStd({ metadata: {} })).toBe(0)
        expect(lernsequenzStd({ metadata: { std: '' } })).toBe(0)
        expect(lernsequenzStd({ metadata: { std: 'abc' } })).toBe(0)
        expect(lernsequenzStd(undefined)).toBe(0)
        expect(lernsequenzStd(null)).toBe(0)
    })
})

describe('kapitelStd', () => {
    it('summiert die Lernsequenz-Stunden', () => {
        const kap = {
            lernsequenzen: [
                { metadata: { std: 2 } },
                { metadata: { std: '3' } },
                { metadata: {} },
            ],
        }
        expect(kapitelStd(kap)).toBe(5)
    })
    it('leeres/fehlendes Kapitel → 0', () => {
        expect(kapitelStd({})).toBe(0)
        expect(kapitelStd({ lernsequenzen: [] })).toBe(0)
        expect(kapitelStd(undefined)).toBe(0)
    })
})

describe('curriculumStd', () => {
    it('summiert über alle Kapitel und Lernsequenzen', () => {
        const curr = {
            kapitel: [
                { lernsequenzen: [{ metadata: { std: 4 } }, { metadata: { std: 6 } }] },
                { lernsequenzen: [{ metadata: { std: 10 } }] },
            ],
        }
        expect(curriculumStd(curr)).toBe(20)
    })
    it('leeres/null Curriculum → 0', () => {
        expect(curriculumStd({ kapitel: [] })).toBe(0)
        expect(curriculumStd(null)).toBe(0)
    })
})


describe('toteVerweiseBeschriftungen (0.45)', () => {
  const tot = '14b8e715-b655-487c-bcdd-f4c81ea9c02a'
  const spalte = '4289d004-9362-4758-8184-2a84a1660b41'
  const curr = { kapitel: [{ lernsequenzen: [{ metadata: { eintraege: [
    { hinweise: `Siehe #[PH 3.4.3](ik:${tot}) und mehr`, ik: [{ node_id: spalte, nr: '3.1(2)' }] },
  ] } }] }] }
  it('nimmt die Beschriftung aus dem Hinweis, sonst die Nummer, sonst die Kennung', () => {
    expect(toteVerweiseBeschriftungen(curr, [tot, spalte, 'x'])).toEqual(['PH 3.4.3', '3.1(2)', 'x'])
    expect(toteVerweiseBeschriftungen(curr, [])).toEqual([])
  })
})

describe('ersetztHinweis (0.45)', () => {
  it('eine und mehrere Einheiten', () => {
    expect(ersetztHinweis([])).toBe('')
    expect(ersetztHinweis(['Trigonometrie'])).toMatch(/^Die Einheit „Trigonometrie“ hängt an einem Kapitel/)
    expect(ersetztHinweis(['A', 'B'])).toMatch(/^2 Einheiten \(„A“, „B“\) hängen/)
  })
})

describe('entwurfHinweis (0.52, AZ)', () => {
  it('Fachschaft: der Satz, dass alle Lehrkräfte mitlesen', () => {
    expect(entwurfHinweis({ status: 'draft', can_edit: true })).toBe(ENTWURF_HINWEIS)
    expect(ENTWURF_HINWEIS).toContain('Alle Lehrkräfte können ihn lesen')
  })
  it('wer nur liest: „nur lesen“ und wer bearbeitet', () => {
    expect(entwurfHinweis({ status: 'draft', can_edit: false })).toBe(ENTWURF_NUR_LESEN)
    expect(ENTWURF_NUR_LESEN).toMatch(/^Entwurf — nur lesen\./)
    expect(ENTWURF_NUR_LESEN).toContain('Fachschaft')
  })
  it('veröffentlicht oder ohne Curriculum: kein Hinweis', () => {
    expect(entwurfHinweis({ status: 'active', can_edit: false })).toBe('')
    expect(entwurfHinweis(null)).toBe('')
  })
})

describe('vorlageHinweis und quelleText (0.62, BH)', () => {
  const vorlage = { datei: 'ph78.yaml', importiert_am: '2026-11-27' }
  it('Entwurf aus einer Vorlage: Datum, Datei und dass die Fachschaft prüft', () => {
    expect(vorlageHinweis({ status: 'draft', metadata: { vorlage } })).toBe(
      'Aus einer Vorlage importiert am 27.11.2026 (ph78.yaml) — die Fachschaft prüft und passt an, bevor sie veröffentlicht.')
  })
  it('veröffentlicht oder ohne Vorlage: kein Hinweis', () => {
    expect(vorlageHinweis({ status: 'active', metadata: { vorlage } })).toBe('')
    expect(vorlageHinweis({ status: 'draft', metadata: {} })).toBe('')
    expect(vorlageHinweis(null)).toBe('')
  })
  it('Quelle aus den Metadaten', () => {
    expect(quelleText({ metadata: { quelle: ' Beispielcurriculum ZSL ' } })).toBe('Beispielcurriculum ZSL')
    expect(quelleText({ metadata: {} })).toBe('')
  })
})

describe('darfCurriculaAnlegen (0.62, BH)', () => {
  it('Admins in jedem Fach, auch ohne Gruppe', () => {
    expect(darfCurriculaAnlegen({ roles: ['admin', 'teacher'] }, 7)).toBe(true)
  })
  it('Lehrkräfte nur in der Fachschaft des Fachs — wie das Backend (5.5)', () => {
    const l = { roles: ['teacher'] }
    expect(darfCurriculaAnlegen(l, 7)).toBe(false)
    // Eine Unterrichtsgruppe genügt nicht mehr: Das Backend wies sie mit 403 ab.
    expect(darfCurriculaAnlegen(l, 7, { unterricht: [{ subject_id: 7 }] })).toBe(false)
    expect(darfCurriculaAnlegen(l, 7, { gruppen: [{ type: 'teaching_group', subject_id: 7 }] })).toBe(false)
    expect(darfCurriculaAnlegen(l, 7, { gruppen: [{ type: 'subject_department', subject_id: 7 }] })).toBe(true)
    expect(darfCurriculaAnlegen(l, 7, { gruppen: [{ type: 'subject_department', subject_id: 8 }] })).toBe(false)
    expect(darfCurriculaAnlegen(l, 7, { gruppen: [{ type: 'class', subject_id: 7 }] })).toBe(false)
  })
  it('Schüler:innen und ohne Fach nie', () => {
    expect(darfCurriculaAnlegen({ roles: ['student'] }, 7, { gruppen: [{ type: 'subject_department', subject_id: 7 }] })).toBe(false)
    expect(darfCurriculaAnlegen({ roles: ['admin'] }, null)).toBe(false)
  })
})

describe('darfCurriculaImportieren (0.62, BH)', () => {
  it('Admins in jedem Fach, Lehrkräfte nur in der Fachschaft — eine Unterrichtsgruppe genügt nicht', () => {
    expect(darfCurriculaImportieren({ roles: ['admin'] }, 7)).toBe(true)
    const l = { roles: ['teacher'] }
    expect(darfCurriculaImportieren(l, 7, { gruppen: [{ type: 'teaching_group', subject_id: 7 }] })).toBe(false)
    expect(darfCurriculaImportieren(l, 7, { gruppen: [{ type: 'subject_department', subject_id: 8 }] })).toBe(false)
    expect(darfCurriculaImportieren(l, 7, { gruppen: [{ type: 'subject_department', subject_id: 7 }] })).toBe(true)
  })
})

describe('„Neues Curriculum“ nur mit Recht (Hilfe-Durchsicht D, 5.2)', () => {
    it('die Fachseite zeigt den Knopf nur mit darfCurriculaAnlegen', async () => {
        const { readFileSync } = await import('node:fs')
        const seite = readFileSync(new URL('../routes/(app)/subjects/[slug]/+page.svelte', import.meta.url), 'utf8')
        const knopf = seite.indexOf('/knowledge/curriculum/new')
        expect(knopf).toBeGreaterThan(-1)
        // Der Link steht innerhalb von {#if darfAnlegen} … {/if}.
        const davor = seite.slice(0, knopf)
        expect(davor.lastIndexOf('{#if darfAnlegen}')).toBeGreaterThan(davor.lastIndexOf('{/if}'))
        expect(seite).toMatch(/darfAnlegen = \$derived\(darfCurriculaAnlegen\(/)
    })
})

describe('verlassenArt (Hilfe-Durchsicht D, 5.3)', () => {
    const nav = (type, von, nach) => ({
        type, from: von ? { url: new URL(von, 'http://x') } : null, to: nach ? { url: new URL(nach, 'http://x') } : null,
    })
    const editor = '/knowledge/curriculum/1/edit'
    it('ohne Änderungen oder bestätigt: gehen', () => {
        expect(verlassenArt(nav('goto', editor, '/knowledge/curriculum/1'), { dirty: false })).toBe(null)
        expect(verlassenArt(nav('goto', editor, '/chat'), { dirty: true, bestaetigt: true })).toBe(null)
    })
    it('innerhalb der Plattform: eigene Rückfrage — auch Zurück-Taste und Links', () => {
        for (const typ of ['goto', 'link', 'popstate']) {
            expect(verlassenArt(nav(typ, editor, '/knowledge/curriculum/1'), { dirty: true })).toBe('dialog')
        }
    })
    it('Tab schließen oder neu laden: Rückfrage des Browsers', () => {
        expect(verlassenArt(nav('leave', editor, null), { dirty: true })).toBe('browser')
    })
    it('Sprung auf derselben Seite (Anker) fragt nicht', () => {
        expect(verlassenArt(nav('link', editor, `${editor}#kapitel-2`), { dirty: true })).toBe(null)
    })
})

describe('Curriculum-Editor fragt beim Verlassen (5.3)', () => {
    it('hängt verlassenArt an beforeNavigate und nutzt den Dialog, kein confirm()', async () => {
        const { readFileSync } = await import('node:fs')
        const seite = readFileSync(new URL('../routes/(app)/knowledge/curriculum/[id]/edit/+page.svelte', import.meta.url), 'utf8')
        expect(seite).toMatch(/beforeNavigate\(\(nav\) => \{\s*const art = verlassenArt\(nav/)
        expect(seite).toContain('<Dialog')
        expect(seite).not.toMatch(/\bconfirm\(/)
    })
})
