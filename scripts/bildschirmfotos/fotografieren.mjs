#!/usr/bin/env node
/**
 * Bildschirmfotos aus der Szenenliste (Päckchen BL Teil B, Schritt 8; BN Teil 2).
 *
 *   node fotografieren.mjs                      alle Szenen, Bilder ins Repository
 *   node fotografieren.mjs --szene hilfe/chat   nur diese Kennung oder dieses Präfix (mehrfach möglich)
 *   node fotografieren.mjs --probe              Bilder nach /tmp/bildschirmfotos statt ins Repository
 *   node fotografieren.mjs --pruefen            nur die Liste prüfen, nichts aufnehmen
 *
 * Läuft gegen das gebaute Frontend (`npm run build && npm run preview` in frontend/, Adresse in
 * `basis` bzw. FOTO_BASIS) — ohne Entwickler-Einblendungen. Angemeldet wird über die Schnittstelle des
 * Testadapters (`POST /api/auth/login`), einmal je Konto; das Passwort kommt aus FOTO_PASSWORT.
 */
import { existsSync, readFileSync } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { ladeSzenen, pruefeSzenen, waehleSzenen, zielPfad } from './szenen.mjs'

const HIER = path.dirname(fileURLToPath(import.meta.url))
const WURZEL = path.resolve(HIER, '..', '..')
const PROBE_ORDNER = path.join(os.tmpdir(), 'bildschirmfotos')

function argumente(argv) {
  const a = { szenen: [], probe: false, pruefen: false, liste: path.join(HIER, 'szenen.yaml') }
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--szene') a.szenen.push(argv[++i])
    else if (argv[i] === '--probe') a.probe = true
    else if (argv[i] === '--pruefen') a.pruefen = true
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

async function schritt(seite, s) {
  const [art, wert] = Object.entries(s)[0]
  if (art === 'klick') await seite.locator(wert).first().click()
  else if (art === 'tippe') await seite.locator(wert.in).first().fill(wert.text)
  else if (art === 'warte') await seite.locator(wert).first().waitFor({ state: 'visible' })
  else if (art === 'warte_ms') await seite.waitForTimeout(wert)
  else if (art === 'druecke') await seite.keyboard.press(wert)
  else if (art === 'zeige') await seite.locator(wert).first().hover()
}

/** Seite ruhig stellen: Netz still, Schriften geladen, Schreibmarke aus. */
async function beruhigen(seite) {
  await seite.waitForLoadState('networkidle')
  // Ladeanzeigen (LoadingBanner, Knöpfe „…“) drehen mit `animate-spin` — warten, bis keine mehr da ist.
  await seite.waitForFunction(() => !document.querySelector('.animate-spin'), null, { timeout: 20000 })
    .catch(() => console.warn('  (Ladeanzeige nach 20 s noch sichtbar)'))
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
  const browser = await chromium.launch()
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
          await seite.goto(`${basis}${szene.adresse}`)
          await beruhigen(seite)
          for (const s of szene.schritte ?? []) await schritt(seite, s)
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
