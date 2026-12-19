#!/usr/bin/env node
/**
 * Bildschirmfotos aus der Szenenliste (Päckchen BL Teil B, Schritt 8; BN Teil 2).
 *
 *   node fotografieren.mjs                      alle Szenen, Bilder ins Repository
 *   node fotografieren.mjs --szene hilfe/chat   nur diese Kennung oder dieses Präfix (mehrfach möglich)
 *   node fotografieren.mjs --probe              Bilder nach /tmp/bildschirmfotos statt ins Repository
 *   node fotografieren.mjs --pruefen            nur die Liste prüfen, nichts aufnehmen
 *   node fotografieren.mjs --aufnehmen          fehlende Chat-Mitschnitte echt aufnehmen (kostet; F20)
 *
 * Läuft gegen das gebaute Frontend (`npm run build && npm run preview` in frontend/, Adresse in
 * `basis` bzw. FOTO_BASIS) — ohne Entwickler-Einblendungen. Angemeldet wird über die Schnittstelle des
 * Testadapters (`POST /api/auth/login`), einmal je Konto; das Passwort kommt aus FOTO_PASSWORT.
 */
import { existsSync, readFileSync } from 'node:fs'
import { mkdir, writeFile } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { createHash, randomBytes } from 'node:crypto'

import { ladeSzenen, mitschnittDatei, platzhalter, pruefeSzenen, setzeEin, waehleSzenen, zielPfad } from './szenen.mjs'

const HIER = path.dirname(fileURLToPath(import.meta.url))
const WURZEL = path.resolve(HIER, '..', '..')
const PROBE_ORDNER = path.join(os.tmpdir(), 'bildschirmfotos')
// Mitschnitte gehören zur Foto-Datenbank, in der sie entstanden sind (Konversation, Nachrichten,
// Bausteine): nach `umgebung.sh aufbauen` neu aufnehmen. Darum unter data/foto, nicht eingecheckt.
const AUFNAHMEN = process.env.FOTO_AUFNAHMEN || path.join(WURZEL, 'data', 'foto', 'aufnahmen')
/** Was das Frontend aus den Kopfzeilen der Chat-Antwort liest (`streamChat`). */
const KOPFZEILEN = ['content-type', 'x-conversation-id', 'x-model-id', 'x-model-gewaehlt', 'x-assistant-id']

function argumente(argv) {
  const a = { szenen: [], probe: false, pruefen: false, aufnehmen: false, liste: path.join(HIER, 'szenen.yaml') }
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--szene') a.szenen.push(argv[++i])
    else if (argv[i] === '--probe') a.probe = true
    else if (argv[i] === '--pruefen') a.pruefen = true
    else if (argv[i] === '--aufnehmen') a.aufnehmen = true
    else if (argv[i] === '--liste') a.liste = argv[++i]
    else throw new Error(`Unbekannte Angabe: ${argv[i]}`)
  }
  return a
}

/** „Heute“ der Fotos (ISO-Zeitpunkt): FOTO_HEUTE oder data/foto/heute.txt aus `umgebung.sh fuellen`. */
function heute() {
  const datei = path.join(WURZEL, 'data', 'foto', 'heute.txt')
  const wert = process.env.FOTO_HEUTE || (existsSync(datei) ? readFileSync(datei, 'utf8').trim() : '')
  return wert ? new Date(wert) : null
}

async function anmelden(browser, basis, fenster, konto) {
  const kontext = await browser.newContext({
    viewport: { width: fenster.breite, height: fenster.hoehe },
    deviceScaleFactor: fenster.dichte,
    colorScheme: 'light',
    reducedMotion: 'reduce',
    locale: 'de-DE',
    timezoneId: 'Europe/Berlin',
  })
  // Die Uhr des Browsers auf dasselbe „heute“ wie das Foto-Backend (Markierung „heute“, Wochen).
  const zeitpunkt = heute()
  if (zeitpunkt) await kontext.clock.setFixedTime(zeitpunkt)
  if (konto) {
    const passwort = process.env[konto.passwort_env ?? 'FOTO_PASSWORT']
    if (!passwort) throw new Error(`Passwort fehlt: Umgebungsvariable ${konto.passwort_env ?? 'FOTO_PASSWORT'} setzen.`)
    const r = await kontext.request.post(`${basis}/api/auth/login`, {
      data: { username: konto.benutzer, password: passwort },
    })
    if (!r.ok()) throw new Error(`Anmeldung als ${konto.benutzer} fehlgeschlagen: ${r.status()} ${await r.text()}`)
    // Die Begrüßung liest den Namen aus dem sessionStorage — den setzt sonst nur das Anmeldeformular.
    const { display_name: name } = await r.json()
    if (name) await kontext.addInitScript((n) => sessionStorage.setItem('display_name', n), name)
  }
  return kontext
}

/** Kennungen der Foto-Datenbank aus `umgebung.sh fuellen`. */
function kennungen() {
  const datei = path.join(WURZEL, 'data', 'foto', 'kennungen.json')
  return existsSync(datei) ? JSON.parse(readFileSync(datei, 'utf8')) : {}
}

/**
 * Eine frische Anfrage des KI-Programms aus `fuellen` (U2) — so, wie ein Programm sie stellt:
 * `/authorize` leitet auf die Zustimmungsseite um, die Anfrage steht in deren Adresse.
 */
async function oauthAnfrage(kontext, basis, client) {
  if (!client) return null
  const pruefer = randomBytes(32).toString('base64url')
  const r = await kontext.request.get(`${basis}/api/authorize`, {
    maxRedirects: 0,
    params: {
      response_type: 'code', client_id: client, redirect_uri: 'http://localhost:33418/callback', state: 'foto',
      code_challenge: createHash('sha256').update(pruefer).digest('base64url'), code_challenge_method: 'S256',
      scope: 'curriculum:read planning:read planning:write', resource: `${basis}/api/mcp`,
    },
  })
  const ort = r.headers().location
  if (!ort) throw new Error(`/authorize leitete nicht um: ${r.status()} ${(await r.text()).slice(0, 200)}`)
  return new URL(ort, basis).searchParams.get('anfrage')
}

/** Konversation eines Mitschnitts: die Kennung aus seinem ersten Aufruf. */
function konversation(name) {
  const datei = mitschnittDatei(AUFNAHMEN, name, 1)
  if (!existsSync(datei)) return null
  return JSON.parse(readFileSync(datei, 'utf8')).headers?.['x-conversation-id'] ?? null
}

/**
 * Chat-Mitschnitt (F20): Jeder `POST /api/chat` der Szene wird der Reihe nach aus
 * `<name>-<n>.json` abgespielt — derselbe SSE-Strom samt allem, was nur live erscheint (Vorschlag,
 * Kontext, Hilfe-Banner). Fehlt eine Datei und läuft `--aufnehmen`, geht der Aufruf echt an das
 * Backend und wird mitgeschnitten.
 */
async function chatUmleiten(seite, name, aufnehmen) {
  const zustand = { offen: [], fehler: null, aufrufe: 0, abgewartet: 0 }
  await seite.route('**/api/chat', (route) => {
    if (route.request().method() !== 'POST') return route.continue()
    zustand.aufrufe += 1
    const datei = mitschnittDatei(AUFNAHMEN, name, zustand.aufrufe)
    const erledigt = (async () => {
      if (existsSync(datei)) {
        const m = JSON.parse(readFileSync(datei, 'utf8'))
        return route.fulfill({ status: m.status, headers: m.headers, body: m.body })
      }
      if (!aufnehmen) {
        zustand.fehler = `Mitschnitt ${path.basename(datei)} fehlt — mit --aufnehmen aufnehmen.`
        return route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"Mitschnitt fehlt"}' })
      }
      const antwort = await route.fetch({ timeout: 300_000 })
      const kopf = antwort.headers()
      const m = {
        aufgenommen: new Date().toISOString(),
        anfrage: route.request().postDataJSON(),
        status: antwort.status(),
        headers: Object.fromEntries(KOPFZEILEN.filter((k) => kopf[k]).map((k) => [k, kopf[k]])),
        body: await antwort.text(),
      }
      await mkdir(AUFNAHMEN, { recursive: true })
      await writeFile(datei, JSON.stringify(m, null, 2))
      console.log(`  ● aufgenommen: ${path.relative(WURZEL, datei)} (${m.status})`)
      if (m.status >= 400) zustand.fehler = `Aufnahme ${path.basename(datei)}: Status ${m.status}`
      return route.fulfill({ status: m.status, headers: m.headers, body: m.body })
    })().catch((e) => { zustand.fehler = e.message })
    zustand.offen.push(erledigt)
    return erledigt
  })
  return zustand
}

async function schritt(seite, s, chat) {
  const [art, wert] = Object.entries(s)[0]
  if (art === 'klick') await seite.locator(wert).first().click()
  else if (art === 'tippe') await seite.locator(wert.in).first().fill(wert.text)
  else if (art === 'warte') await seite.locator(wert).first().waitFor({ state: 'visible' })
  else if (art === 'warte_ms') await seite.waitForTimeout(wert)
  else if (art === 'druecke') await seite.keyboard.press(wert)
  else if (art === 'zeige') await seite.locator(wert).first().hover()
  else if (art === 'tastatur') await seite.keyboard.type(String(wert), { delay: 30 })
  else if (art === 'datei') await seite.locator(wert.in).first().setInputFiles(path.join(HIER, wert.pfad))
  else if (art === 'scrolle') await seite.locator(wert).first().scrollIntoViewIfNeeded()
  else if (art === 'waehle') await seite.locator(wert.in).first().selectOption(String(wert.wert))   // Wert oder Beschriftung
  else if (art === 'warte_chat') {
    // Bis jede Chat-Antwort der Szene da ist — eine Aufnahme dauert so lange wie die echte Antwort.
    // Erst warten, bis der nächste Aufruf überhaupt abgeschickt ist (der Klick löst ihn nur aus).
    if (!chat) throw new Error('`warte_chat` ohne `chat:` an der Szene')
    const ziel = chat.abgewartet + 1
    for (let t = 0; chat.aufrufe < ziel; t += 100) {
      if (t > 15_000) throw new Error(`Chat-Aufruf ${ziel} wurde nicht abgeschickt.`)
      await seite.waitForTimeout(100)
    }
    while (chat.offen.length) await chat.offen.shift()
    chat.abgewartet = chat.aufrufe
    // Die Oberfläche braucht nach dem letzten Ereignis noch einen Takt (Vorschlag, Kontext, Markdown).
    await seite.waitForTimeout(wert === true ? 800 : Number(wert))
  }
}

/** Seite ruhig stellen: Netz still, Schriften geladen, Schreibmarke aus. */
async function beruhigen(seite) {
  await seite.waitForLoadState('networkidle')
  // Ladeanzeigen (LoadingBanner, Knöpfe „…“) drehen mit `animate-spin` — warten, bis keine mehr da ist.
  await seite.waitForFunction(() => !document.querySelector('.animate-spin'), null, { timeout: 20000 })
    .catch(() => console.warn('  (Ladeanzeige nach 20 s noch sichtbar)'))
  // Schriften, die eine Seite erst nach einem Klick braucht (KaTeX in der Werkstatt-Vorschau), laden spät;
  // bis dahin blendet der Browser den Text aus — auf dem Foto stand ein Bruch nur als Strich (09.12.2026).
  // Darum kurz warten und dann, bis keine Schrift mehr lädt.
  await seite.waitForTimeout(300)
  await seite.waitForFunction(() => document.fonts.status === 'loaded', null, { timeout: 10000 })
    .catch(() => console.warn('  (Schriften nach 10 s noch nicht geladen)'))
  await seite.evaluate(() => document.fonts.ready)
  await seite.addStyleTag({ content: '*, *::before, *::after { caret-color: transparent !important; }' })
}

async function aufnehmen(seite, szene, ziel) {
  const a = szene.ausschnitt ?? 'fenster'
  if (a === 'fenster') return seite.screenshot({ path: ziel })
  if (a === 'seite') return seite.screenshot({ path: ziel, fullPage: true })
  const element = seite.locator(a.element).first()
  await element.scrollIntoViewIfNeeded()
  if (!a.rand) return element.screenshot({ path: ziel })
  const box = await element.boundingBox()
  const r = a.rand
  return seite.screenshot({ path: ziel, clip: { x: Math.max(0, box.x - r), y: Math.max(0, box.y - r),
    width: box.width + 2 * r, height: box.height + 2 * r } })
}

async function main() {
  const arg = argumente(process.argv.slice(2))
  const liste = await ladeSzenen(arg.liste)
  const fehler = pruefeSzenen(liste)
  if (fehler.length) {
    console.error(`Die Szenenliste hat ${fehler.length} Fehler:\n  ${fehler.join('\n  ')}`)
    process.exit(1)
  }
  const szenen = waehleSzenen(liste.szenen ?? [], arg.szenen)
  if (arg.pruefen) {
    console.log(`Szenenliste in Ordnung: ${liste.szenen?.length ?? 0} Szenen.`)
    return
  }
  if (!szenen.length) {
    console.error('Keine Szene passt zur Auswahl.')
    process.exit(1)
  }

  const { chromium } = await import('playwright')
  const basis = (process.env.FOTO_BASIS ?? liste.basis ?? 'http://localhost:4173').replace(/\/$/, '')
  const fenster = { breite: 1280, hoehe: 800, dichte: 2, ...(liste.fenster ?? {}) }
  // Deutsche Browser-Oberfläche: Dateiauswahl („Datei auswählen“), Datumsfelder (TT.MM.JJJJ).
  const browser = await chromium.launch({ args: ['--lang=de-DE'] })
  const kontexte = new Map()
  let fehlgeschlagen = 0
  try {
    for (const szene of szenen) {
      const ziel = zielPfad(szene, { wurzel: WURZEL, probe: arg.probe ? PROBE_ORDNER : null })
      try {
        const schluessel = szene.konto ?? '(ohne)'
        if (!kontexte.has(schluessel)) {
          kontexte.set(schluessel, await anmelden(browser, basis, fenster, szene.konto ? liste.konten[szene.konto] : null))
        }
        const seite = await kontexte.get(schluessel).newPage()
        try {
          // Dunkel nur, wo das Bild sonst grell aus der dunklen Seite fiele (Plan Schritt 20).
          if (szene.dunkel) await seite.emulateMedia({ colorScheme: 'dark' })
          // Ein Dialog, der sonst nur rollend ganz zu sehen wäre, braucht ein höheres Fenster.
          if (szene.hoehe) await seite.setViewportSize({ width: fenster.breite, height: szene.hoehe })
          const chat = szene.chat ? await chatUmleiten(seite, szene.chat, arg.aufnehmen) : null
          const ids = kennungen()
          const oauth = platzhalter(szene.adresse).some(([art]) => art === 'oauth')
            ? { anfrage: await oauthAnfrage(kontexte.get(schluessel), basis, ids.oauth_client) } : {}
          const werte = { chat: konversation, id: (n) => ids[n], oauth: (n) => oauth[n] }
          await seite.goto(`${basis}${setzeEin(szene.adresse, (art, name) => werte[art](name))}`)
          await beruhigen(seite)
          for (const s of szene.schritte ?? []) await schritt(seite, s, chat)
          if (chat) while (chat.offen.length) await chat.offen.shift()
          if (chat?.fehler) throw new Error(chat.fehler)
          await beruhigen(seite)
          await mkdir(path.dirname(ziel), { recursive: true })
          await aufnehmen(seite, szene, ziel)
        } finally {
          await seite.close()
        }
        console.log(`✓ ${szene.id} → ${ziel.startsWith(WURZEL) ? path.relative(WURZEL, ziel) : ziel}`)
      } catch (e) {
        fehlgeschlagen += 1
        console.error(`✗ ${szene.id}: ${e.message.split('\n')[0]}`)
      }
    }
  } finally {
    await browser.close()
  }
  if (arg.probe) console.log(`Probe: Bilder unter ${PROBE_ORDNER} — nichts im Repository geändert.`)
  if (fehlgeschlagen) {
    console.error(`${fehlgeschlagen} von ${szenen.length} Szenen fehlgeschlagen.`)
    process.exit(1)
  }
}

if (process.argv[1] && existsSync(process.argv[1]) && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  main().catch((e) => {
    console.error(e.message)
    process.exit(1)
  })
}
