import assert from 'node:assert/strict'
import { test } from 'node:test'

import { mitschnittDatei, pruefeSzenen, setzeEin, waehleSzenen, zielPfad } from '../szenen.mjs'

const gut = () => ({
  konten: { lehrerin: { benutzer: 'x' } },
  szenen: [{ id: 'hilfe/chat/eingabefeld', konto: 'lehrerin', adresse: '/chat', alt: 'Eingabefeld',
    ziel: 'frontend/static/help-images/chat/eingabefeld.png' }],
})

test('eine vollständige Szene ist in Ordnung', () => {
  assert.deepEqual(pruefeSzenen(gut()), [])
})

test('ohne Alternativtext ist eine Szene ein Fehler', () => {
  const l = gut()
  delete l.szenen[0].alt
  assert.match(pruefeSzenen(l).join(), /Alternativtext/)
})

test('Ziel nur als PNG in den Bildordnern von Hilfe und Seite, ohne ..', () => {
  for (const ziel of ['docs/user/x.png', 'frontend/static/help-images/x.jpg',
    'frontend/static/help-images/../../backend/x.png']) {
    const l = gut()
    l.szenen[0].ziel = ziel
    assert.notDeepEqual(pruefeSzenen(l), [], ziel)
  }
})

test('unbekanntes Konto, doppelte Kennung, doppeltes Ziel, falscher Schritt', () => {
  const l = gut()
  l.szenen.push({ ...l.szenen[0], konto: 'niemand', schritte: [{ klicke: 'x' }] })
  const f = pruefeSzenen(l).join('\n')
  assert.match(f, /Konto „niemand“/)
  assert.match(f, /Kennung doppelt/)
  assert.match(f, /`ziel` doppelt/)
  assert.match(f, /genau einer von/)
})

test('Ausschnitt: fenster, seite oder element', () => {
  const l = gut()
  l.szenen[0].ausschnitt = { element: '.kachel', rand: 8 }
  assert.deepEqual(pruefeSzenen(l), [])
  l.szenen[0].ausschnitt = 'halb'
  assert.match(pruefeSzenen(l).join(), /ausschnitt/)
})

test('Auswahl nach Kennung oder Präfix', () => {
  const s = ['hilfe/chat/a', 'hilfe/chat/b', 'hilfe/chatverlauf/c', 'L1-1', 'L1-2', 'L10-1'].map((id) => ({ id }))
  assert.deepEqual(waehleSzenen(s, ['hilfe/chat']).map((x) => x.id), ['hilfe/chat/a', 'hilfe/chat/b'])
  assert.deepEqual(waehleSzenen(s, ['L1']).map((x) => x.id), ['L1-1', 'L1-2'])
  assert.deepEqual(waehleSzenen(s, ['L1-2']).map((x) => x.id), ['L1-2'])
  assert.equal(waehleSzenen(s, []).length, s.length)
})

test('Probe schreibt außerhalb des Repositorys', () => {
  const s = gut().szenen[0]
  assert.equal(zielPfad(s, { wurzel: '/repo', probe: '/tmp/b' }), '/tmp/b/frontend/static/help-images/chat/eingabefeld.png')
  assert.equal(zielPfad(s, { wurzel: '/repo' }), '/repo/frontend/static/help-images/chat/eingabefeld.png')
})

test('Mitschnitt: Name ohne Sonderzeichen, Platzhalter nur für aufgenommene Mitschnitte', () => {
  const l = gut()
  l.szenen[0].chat = 'L2'
  l.szenen.push({ ...l.szenen[0], id: 'L2-3', chat: undefined, adresse: '/chat?id={chat:L2}', ziel: 'site/seiten/bilder/l2-3.png' })
  assert.deepEqual(pruefeSzenen(l), [])
  l.szenen[1].adresse = '/chat?id={chat:L9}'
  assert.match(pruefeSzenen(l).join(), /Mitschnitt „L9“/)
  l.szenen[0].chat = 'L 2'
  assert.match(pruefeSzenen(l).join(), /`chat`/)
})

test('Platzhalter werden zu Konversation und Kennung; fehlt einer, ein lesbarer Fehler', () => {
  const werte = { chat: { L2: 'abc-123' }, id: { gruppe_8b: 1 } }
  const wert = (art, name) => werte[art]?.[name] ?? null
  assert.equal(setzeEin('/chat?id={chat:L2}', wert), '/chat?id=abc-123')
  assert.equal(setzeEin('/subjects/chemie/groups/{id:gruppe_8b}/planner', wert), '/subjects/chemie/groups/1/planner')
  assert.equal(setzeEin('/workshop', () => null), '/workshop')
  assert.throws(() => setzeEin('/chat?id={chat:L1}', wert), /--aufnehmen/)
  assert.throws(() => setzeEin('/x/{id:fehlt}', wert), /fuellen/)
})

test('Mitschnitt-Dateien je Aufruf gezählt ab 1', () => {
  assert.equal(mitschnittDatei('/a', 'L1', 2), '/a/L1-2.json')
})
