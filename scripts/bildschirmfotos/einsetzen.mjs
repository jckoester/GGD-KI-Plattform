#!/usr/bin/env node
/**
 * Bilder in die Hilfe einsetzen (Päckchen BL Teil B, Schritt 20; BN Teil 2).
 *
 *   node einsetzen.mjs            jede Bildstelle in docs/user, zu der Szene und Foto da sind, durch das Bild ersetzen
 *   node einsetzen.mjs --pruefen  nur berichten: je Stelle, ob es eine Szene und ein Foto gibt
 *
 * Bildstellen sind die Marken `<!-- bild: chat/kontext — … -->` und die alten Platzhalter
 * „📷 Screenshot folgt“. Eingesetzt wird `![Alternativtext](/help-images/chat/kontext.png)` mit dem
 * Alternativtext der Szene `ziel: frontend/static/help-images/chat/kontext.png`. Stellen ohne Foto
 * bleiben stehen — ein zweiter Lauf nach weiteren Fotos setzt den Rest ein.
 */
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { bildStellen, hilfePfad, ladeSzenen, setzeBilderEin } from './szenen.mjs'

const HIER = path.dirname(fileURLToPath(import.meta.url))
const WURZEL = path.resolve(HIER, '..', '..')
const HILFE = path.join(WURZEL, 'docs', 'user')

const pruefen = process.argv.includes('--pruefen')
const liste = await ladeSzenen(path.join(HIER, 'szenen.yaml'))
const alt = new Map((liste.szenen ?? []).filter((s) => hilfePfad(s.ziel)).map((s) => [hilfePfad(s.ziel), s]))
const foto = (pfad) => existsSync(path.join(WURZEL, alt.get(pfad)?.ziel ?? '-'))

let offen = 0
let gesetzt = 0
for (const datei of readdirSync(HILFE).filter((n) => n.endsWith('.md')).sort()) {
  const voll = path.join(HILFE, datei)
  const text = readFileSync(voll, 'utf8')
  const stellen = bildStellen(text)
  if (!stellen.length) continue
  if (pruefen) {
    for (const p of stellen) {
      const zustand = !alt.has(p) ? 'keine Szene' : foto(p) ? 'Foto da' : 'noch kein Foto'
      if (zustand !== 'Foto da') offen += 1
      console.log(`${zustand.padEnd(15)} ${datei}: ${p}`)
    }
    continue
  }
  const { text: neu, eingesetzt } = setzeBilderEin(text, (p) => (alt.has(p) && foto(p) ? alt.get(p).alt : null))
  if (eingesetzt.length) writeFileSync(voll, neu)
  gesetzt += eingesetzt.length
  offen += stellen.length - eingesetzt.length
  for (const p of eingesetzt) console.log(`✓ ${datei}: ${p}`)
}
console.log(pruefen ? `${offen} Stellen ohne Foto.` : `${gesetzt} Bilder eingesetzt, ${offen} Stellen offen.`)
