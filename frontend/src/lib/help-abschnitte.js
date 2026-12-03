/**
 * Die Texte der Hilfe und ihre `##`-Abschnitte (Päckchen BN, 0.82).
 *
 * Seite und Verzeichnis brauchen beide den Text: die Seite zum Anzeigen, das Verzeichnis
 * für die Sprungmarken unter dem aktiven Eintrag (E3: nur `##`). Die Anker entstehen mit
 * `ueberschriftId` — derselben Funktion, die die Überschriften im Text bekommen. Sonst
 * führten die Sprungmarken ins Leere.
 */
import { ueberschriftId } from './markdown.js'
import { mitPlattformname } from './help-nav.js'

/**
 * Alle Dokumente auf einmal — `eager`, damit der Wechsel zwischen Hilfeseiten ohne
 * Nachladen auskommt. Es sind kurze Markdown-Dateien, und sie stehen zur Bauzeit fest.
 */
const dokumente = import.meta.glob('$docs/*.md', { query: '?raw', import: 'default', eager: true })

/**
 * Dateiname ohne Endung → Inhalt. ⚠️ Nicht über den ganzen Schlüssel: Vite gibt die Pfade
 * so zurück, wie das Muster sie erzeugt — eine Form, die sich mit der Konfiguration ändern
 * kann. Der Dateiname ist das, was `hilfe.yaml` kennt.
 */
const nachDatei = Object.fromEntries(
    Object.entries(dokumente).map(([pfad, text]) => [pfad.split('/').pop().replace(/\.md$/, ''), text]),
)

/** Text einer Hilfeseite mit eingesetztem Plattformnamen; `null`, wenn es die Datei nicht gibt. */
export function hilfeText(file) {
    return file in nachDatei ? mitPlattformname(nachDatei[file]) : null
}

const ZAUN = /^\s*(```|~~~)/

/** Die `##`-Überschriften eines Markdown-Texts als `{ id, titel }`, ohne Codeblöcke. */
export function abschnitteAus(markdown) {
    const ergebnis = []
    let imCode = false
    for (const zeile of (markdown ?? '').split('\n')) {
        if (ZAUN.test(zeile)) {
            imCode = !imCode
            continue
        }
        if (imCode) continue
        const m = /^##\s+(.+?)\s*#*\s*$/.exec(zeile)
        if (!m) continue
        ergebnis.push({ id: ueberschriftId(m[1]), titel: m[1].replace(/[*_`]/g, '').trim() })
    }
    return ergebnis
}

/** Die Abschnitte einer Hilfeseite (Dateiname ohne `.md`). */
export function abschnitteDerSeite(file) {
    return abschnitteAus(hilfeText(file))
}
