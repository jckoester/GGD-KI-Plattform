import { describe, expect, it } from 'vitest'
import { bereicheVon, bereichEntfernen } from './curriculum_bereiche.js'
import { abdeckungUeberschrift, pkAnzahlText, typText, ZUSTAND } from './curriculum_abdeckung.js'
import { abdeckungTexte } from './curriculum_baender.js'
import { uebersichtZeilen } from './curriculum_freigabe.js'

// Ganze Kompetenzbereiche (0.74, Päckchen BR)

describe('bereicheVon', () => {
  const ls = { bereich_refs: [{ node_id: 'b1', nr: '3.2.1.1', art: 'ik', title: '3.2.1.1 Stoffe' }] }
  const eintrag = { bereiche: [{ node_id: 'b1', nr: '3.2.1.1', art: 'ik' }, { node_id: 'b2', nr: '2.1', art: 'pk' }] }

  it('trennt nach Art und holt den Titel aus den Refs', () => {
    expect(bereicheVon(eintrag, ls, 'ik')).toEqual([{ node_id: 'b1', nr: '3.2.1.1', art: 'ik', title: '3.2.1.1 Stoffe' }])
    expect(bereicheVon(eintrag, ls, 'pk')).toEqual([{ node_id: 'b2', nr: '2.1', art: 'pk', title: '2.1' }])
  })
  it('ohne Feld leer', () => {
    expect(bereicheVon({}, ls, 'ik')).toEqual([])
  })
})

describe('bereichEntfernen', () => {
  it('entfernt am Eintrag; der letzte nimmt das Feld mit', () => {
    const e = { ik: [], bereiche: [{ node_id: 'b1' }, { node_id: 'b2' }] }
    bereichEntfernen(e, 'b1')
    expect(e.bereiche).toEqual([{ node_id: 'b2' }])
    bereichEntfernen(e, 'b2')
    expect('bereiche' in e).toBe(false)
  })
})

describe('Abdeckung über den Bereich', () => {
  it('Kopfzeile, Zustand, Typ und PK-Zahl', () => {
    const a = { ik: { gesamt: 10, verknuepft: 4, partiell: 0, ueber_bereich: 3, fehlt: 3, fehlt_anderswo: 0 },
      pk: { gesamt: 8, genutzt: 5, ueber_bereich: 2 } }
    expect(abdeckungUeberschrift(a)).toBe(
      'Abdeckung: 4 von 10 IK verknüpft · 3 über den Bereich · 3 fehlen · PK 5 von 8 gefördert (2 weitere über den Bereich)')
    expect(ZUSTAND.ueber_bereich.text).toBe('über den Bereich')
    expect(typText('bereich')).toBe('Bereich')
    expect(typText('pk')).toBe('PK')
    expect(pkAnzahlText({ anzahl: 1, ueber_bereich: 2 })).toBe('1× (+ 2× über den Bereich)')
    expect(pkAnzahlText({ anzahl: 3, ueber_bereich: 0 })).toBe('3×')
  })

  it('Band und PK der Fassung', () => {
    const ik = abdeckungTexte({ ik: { gesamt: 3, verknuepft: 1, partiell: 0, ueber_bereich: 1, fehlt: 1, gruppen: [] } })
    expect(ik.bilanz).toBe('1 von 3 IK verknüpft · 1 über den Bereich · 1 fehlen')
    expect(ik.traeger({ curricula: [{ title: 'Kl. 7', partiell: false, ueber_bereich: true }] })).toBe('Kl. 7 (über den Bereich)')
    const pk = abdeckungTexte({ pk: { gesamt: 2, gefoerdert: 1, ueber_bereich: 1, fehlt: 0, gruppen: [] } })
    expect(pk.bilanz).toBe('1 von 2 PK gefördert · 1 über den Bereich')
    expect(pk.traeger({ curricula: [{ title: 'Kl. 7', anzahl: 0, ueber_bereich: 2 }] }))
      .toBe('Kl. 7 (0 Lernsequenzen, 2 über den Bereich)')
  })

  it('Übersicht beim Veröffentlichen', () => {
    const z = uebersichtZeilen({ stunden: 10, ik: { gesamt: 5, verknuepft: 2, partiell: 0, ueber_bereich: 3, fehlt: 0,
      fehlt_anderswo: 0 }, fremdes_fach: 0, veraltet: 0, begriffe_fehlend: 0, begriffe_mehrdeutig: 0, leitlinien: [] })
    expect(z[1].text).toBe('2 von 5 inhaltsbezogenen Kompetenzen verknüpft, 3 nur über den Bereich')
  })
})
