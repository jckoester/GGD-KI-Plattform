import { describe, expect, it } from 'vitest'

import {
  beendenMoeglich, endeText, endeZumHalbjahr, heuteIso, planerHinweise, startseitenHinweise,
} from './gruppe_ende.js'

describe('endeZumHalbjahr', () => {
  it('ist der Tag vor dem Wechsel', () => {
    expect(endeZumHalbjahr('2027-02-01')).toBe('2027-01-31')
    expect(endeZumHalbjahr('2027-03-01')).toBe('2027-02-28')
  })
  it('ohne Schuljahr nichts', () => expect(endeZumHalbjahr(null)).toBeNull())
})

describe('endeText', () => {
  it('am Tag selbst läuft die Gruppe noch', () => {
    expect(endeText('2027-01-31', '2027-01-31')).toBe('Endet am 31.01.2027')
    expect(endeText('2027-01-31', '2027-02-01')).toBe('Beendet am 31.01.2027')
  })
  it('ohne Ende nichts', () => expect(endeText(null, '2027-01-31')).toBeNull())
})

describe('heuteIso', () => {
  it('nimmt die lokale Zeit', () => expect(heuteIso(new Date(2027, 0, 5, 23, 30))).toBe('2027-01-05'))
})

describe('beendenMoeglich', () => {
  const sj = { halbjahreswechsel: '2027-02-01' }
  it('nur ohne Ende', () => {
    expect(beendenMoeglich({ type: 'teaching_group', endet_am: null }, sj)).toBe(true)
    expect(beendenMoeglich({ type: 'teaching_group', endet_am: '2027-01-31' }, sj)).toBe(false)
  })
  it('nicht ohne Schuljahr', () => expect(beendenMoeglich({ type: 'teaching_group' }, null)).toBe(false))
})

describe('planerHinweise', () => {
  const status = {
    neu_erzeugen: [{ group_id: 7, halbjahr: 2, stunden: 3, ab: '2027-02-01' }],
    beenden_vorschlag: [7],
  }
  it('Neuerzeugen nur, solange vorläufige Termine stehen', () => {
    const mit = planerHinweise({ status, groupId: 7, slots: [{ vorlaeufig: true, halbjahr: 2 }] })
    expect(mit.neuErzeugen?.stunden).toBe(3)
    const ohne = planerHinweise({ status, groupId: 7, slots: [{ vorlaeufig: false, halbjahr: 2 }] })
    expect(ohne.neuErzeugen).toBeNull()
  })
  it('Beenden nur ohne Ende', () => {
    expect(planerHinweise({ status, groupId: 7, slots: [] }).beenden).toBe(true)
    expect(planerHinweise({ status, groupId: 7, slots: [], endetAm: '2027-01-31' }).beenden).toBe(false)
  })
  it('andere Gruppe: nichts', () => {
    expect(planerHinweise({ status, groupId: 8, slots: [{ vorlaeufig: true, halbjahr: 2 }] }))
      .toEqual({ neuErzeugen: null, beenden: false })
  })
})

describe('startseitenHinweise', () => {
  const status = {
    neu_erzeugen: [{ group_id: 1, halbjahr: 2, stunden: 2, ab: '2027-02-01' }],
    beenden_vorschlag: [2, 3, 4],
  }
  const gruppen = [
    { id: 1, aktuell: true }, { id: 2, aktuell: true }, { id: 3, aktuell: true, endet_am: '2027-01-31' },
    { id: 4, aktuell: false },
  ]
  it('erst ab Stufe 3', () => {
    expect(startseitenHinweise({ status, gruppen, stufe: 2 })).toEqual([])
  })
  it('ohne Zuschnitt (Stufe null) wie überall: zeigen', () => {
    expect(startseitenHinweise({ status, gruppen, stufe: null })).toHaveLength(2)
  })
  it('aktuelle Gruppen, beim Beenden nur ohne Ende', () => {
    const h = startseitenHinweise({ status, gruppen, stufe: 3 })
    expect(h.map((x) => [x.art, x.gruppe.id])).toEqual([['neu_erzeugen', 1], ['beenden', 2]])
  })
})
