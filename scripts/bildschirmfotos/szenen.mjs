/**
 * Szenenliste der Bildschirmfotos — laden, prüfen, auswählen (Päckchen BL Teil B, Schritt 8).
 *
 * Abhängigkeitsfrei bis auf das Einlesen der YAML-Datei (dynamischer Import), damit
 * `node --test` im Prüflauf ohne node_modules läuft — wie die Sidecar-Tests.
 */
import path from 'node:path'

/** Wohin Bilder dürfen: Hilfe und Produktseite. Alles andere ist ein Tippfehler. */
export const ZIELORDNER = ['frontend/static/help-images/', 'site/seiten/bilder/']

/** Was ein Schritt tun kann — je Schritt genau einer dieser Schlüssel. */
export const SCHRITTE = ['klick', 'tippe', 'warte', 'warte_ms', 'druecke', 'zeige', 'scrolle', 'waehle', 'warte_chat', 'datei', 'tastatur']

const KENNUNG = /^[a-z0-9][a-z0-9_\-/.]*$/i
/** Name eines Chat-Mitschnitts (`chat:` an der Szene); die Dateien heißen `<name>-<n>.json`. */
const MITSCHNITT = /^[a-z0-9][a-z0-9_-]*$/i
/**
 * Platzhalter in der Adresse: `{chat:L2}` wird zur Konversation des Mitschnitts L2, `{id:curriculum}`
 * zu einer Kennung der Foto-Datenbank (data/foto/kennungen.json aus `umgebung.sh fuellen`),
 * `{oauth:anfrage}` zu einer frischen Anfrage eines KI-Programms (gilt zehn Minuten).
 */
const PLATZHALTER = /\{(chat|id|oauth):([^}]+)\}/g
export const PLATZHALTER_ARTEN = ['chat', 'id', 'oauth']

export async function ladeSzenen(datei) {
  const { readFile } = await import('node:fs/promises')
  const { parse } = await import('yaml')
  return parse(await readFile(datei, 'utf8'))
}

/**
 * Prüft die Liste und gibt die Fehler zurück (leer = in Ordnung). Bild und Alternativtext werden
 * zusammen gepflegt: Eine Szene ohne `alt` ist ein Fehler, nicht erst ein Fund der Hilfe.
 */
export function pruefeSzenen(liste) {
  const fehler = []
  if (!liste || typeof liste !== 'object') return ['Die Datei enthält keine Liste.']
  const konten = liste.konten ?? {}
  const gesehen = new Set()
  const ziele = new Set()
  for (const [i, s] of (liste.szenen ?? []).entries()) {
    const wo = `Szene ${s?.id ?? `#${i + 1}`}`
    if (!s?.id || !KENNUNG.test(s.id)) fehler.push(`${wo}: Kennung fehlt oder enthält Leerzeichen/Sonderzeichen.`)
    if (gesehen.has(s?.id)) fehler.push(`${wo}: Kennung doppelt.`)
    gesehen.add(s?.id)
    if (!s?.adresse?.startsWith?.('/')) fehler.push(`${wo}: \`adresse\` muss mit / beginnen.`)
    if (s?.konto != null && !(s.konto in konten)) fehler.push(`${wo}: Konto „${s.konto}“ steht nicht unter \`konten\`.`)
    if (!s?.alt?.trim?.()) fehler.push(`${wo}: Alternativtext (\`alt\`) fehlt.`)
    if (!s?.ziel || !ZIELORDNER.some((o) => s.ziel.startsWith(o)) || !s.ziel.endsWith('.png')) {
      fehler.push(`${wo}: \`ziel\` muss eine PNG-Datei unter ${ZIELORDNER.join(' oder ')} sein.`)
    } else if (s.ziel.includes('..')) {
      fehler.push(`${wo}: \`ziel\` darf nicht mit .. aus dem Ordner führen.`)
    }
    if (ziele.has(s?.ziel)) fehler.push(`${wo}: \`ziel\` doppelt — zwei Szenen schrieben dieselbe Datei.`)
    ziele.add(s?.ziel)
    const a = s?.ausschnitt ?? 'fenster'
    if (!(a === 'fenster' || a === 'seite' || (typeof a === 'object' && typeof a.element === 'string'))) {
      fehler.push(`${wo}: \`ausschnitt\` ist „fenster“, „seite“ oder { element: <Selektor> }.`)
    }
    if (s?.dunkel != null && typeof s.dunkel !== 'boolean') fehler.push(`${wo}: \`dunkel\` ist true oder false.`)
    if (s?.hoehe != null && !(Number.isInteger(s.hoehe) && s.hoehe >= 400 && s.hoehe <= 2000)) {
      fehler.push(`${wo}: \`hoehe\` ist die Fensterhöhe in Pixeln, eine ganze Zahl von 400 bis 2000.`)
    }
    if (s?.chat != null && !MITSCHNITT.test(String(s.chat))) {
      fehler.push(`${wo}: \`chat\` ist ein Name aus Buchstaben, Ziffern, - und _.`)
    }
    for (const [, art, name] of String(s?.adresse ?? '').matchAll(PLATZHALTER)) {
      if (art === 'chat' && !(liste.szenen ?? []).some((x) => x?.chat === name)) {
        fehler.push(`${wo}: \`{chat:${name}}\` — keine Szene nimmt den Mitschnitt „${name}“ auf.`)
      }
    }
    for (const [j, schritt] of (s?.schritte ?? []).entries()) {
      const art = Object.keys(schritt ?? {})
      if (art.length !== 1 || !SCHRITTE.includes(art[0])) {
        fehler.push(`${wo}, Schritt ${j + 1}: genau einer von ${SCHRITTE.join(', ')}.`)
      }
    }
  }
  return fehler
}

/** Szenen nach Kennung oder Präfix (`hilfe/chat` nimmt alle Bilder der Chat-Seite). */
export function waehleSzenen(szenen, auswahl = []) {
  if (!auswahl.length) return szenen
  return szenen.filter((s) => auswahl.some((a) => s.id === a || s.id.startsWith(a.endsWith('/') ? a : `${a}/`)
    || s.id.startsWith(`${a}-`)))
}

/** Zielpfad: im Repository, oder bei `--probe` unter einem Ordner außerhalb (nichts wird eingecheckt). */
export function zielPfad(szene, { wurzel, probe = null }) {
  return path.join(probe ?? wurzel, szene.ziel)
}

/** Datei des n-ten Chat-Aufrufs (ab 1) eines Mitschnitts. */
export function mitschnittDatei(ordner, name, n) {
  return path.join(ordner, `${name}-${n}.json`)
}

/** Die Platzhalter einer Adresse als [Art, Name]. */
export function platzhalter(adresse) {
  return [...String(adresse).matchAll(PLATZHALTER)].map(([, art, name]) => [art, name])
}

const FEHLT = {
  chat: (n) => `Mitschnitt „${n}“ fehlt — erst mit --aufnehmen aufnehmen.`,
  id: (n) => `Kennung „${n}“ fehlt in data/foto/kennungen.json — erst umgebung.sh fuellen.`,
  oauth: (n) => `OAuth-Platzhalter „${n}“ unbekannt.`,
}

/**
 * Setzt die Platzhalter ein. `wert(art, name)` liefert den Wert oder null; ein fehlender Wert ist
 * ein Fehler mit dem Weg, ihn zu beschaffen.
 */
export function setzeEin(adresse, wert) {
  return adresse.replace(PLATZHALTER, (_, art, name) => {
    const w = wert(art, name)
    if (w == null || w === '') throw new Error(FEHLT[art](name))
    return encodeURIComponent(String(w))
  })
}

// ── Bilder in die Hilfe einsetzen (Schritt 20) ───────────────────────────────────────────────────

/** Ordner der Hilfe-Bilder und die Adresse, unter der die Hilfe sie lädt. */
export const HILFE_ORDNER = 'frontend/static/help-images/'
const HILFE_URL = '/help-images/'

/** Unsichtbare Marke aus der Durchsicht: `<!-- bild: chat/kontext — Beschreibung -->`. */
const MARKE = /^([ \t]*)<!-- bild: ([a-z0-9/_-]+) — [^\n]*?-->[ \t]*$/gm
/** Alter Platzhalter: Zitatzeile „📷 Screenshot folgt“ und darunter der Kommentar mit dem Ziel. */
const PLATZHALTER_BILD = /^([ \t]*)> 📷 \*Screenshot folgt:[^\n]*\n[ \t]*<!-- Ersetzen durch: !\[[^\]]*\]\(\/help-images\/([^)]+)\.png\) -->[ \t]*$/gm

/** Alle Bildstellen eines Hilfetexts als Pfad unter help-images ohne Endung (`chat/kontext`). */
export function bildStellen(text) {
  return [...text.matchAll(MARKE)].map((m) => m[2]).concat([...text.matchAll(PLATZHALTER_BILD)].map((m) => m[2]))
}

/**
 * Setzt für jede Bildstelle, zu der es ein Bild gibt, `![Alternativtext](/help-images/….png)` ein.
 * `bild(pfad)` liefert den Alternativtext oder null (keine Szene, noch kein Foto) — dann bleibt die
 * Stelle, wie sie ist. Gibt den neuen Text und die eingesetzten Pfade zurück.
 */
export function setzeBilderEin(text, bild) {
  const eingesetzt = []
  const ersetze = (ganz, einzug, pfad) => {
    const alt = bild(pfad)
    if (!alt) return ganz
    eingesetzt.push(pfad)
    return `${einzug}![${alt.replace(/[[\]]/g, '')}](${HILFE_URL}${pfad}.png)`
  }
  const neu = text.replace(PLATZHALTER_BILD, ersetze).replace(MARKE, ersetze)
  return { text: neu, eingesetzt }
}

/** Pfad unter help-images ohne Endung für das Ziel einer Szene — oder null, wenn es kein Hilfe-Bild ist. */
export function hilfePfad(ziel) {
  return ziel?.startsWith(HILFE_ORDNER) && ziel.endsWith('.png') ? ziel.slice(HILFE_ORDNER.length, -4) : null
}
