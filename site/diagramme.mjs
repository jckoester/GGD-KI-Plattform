// Mermaid → SVG für die Produktseite (Päckchen BL), beim Bau statt im Browser.
//
// Ohne diesen Schritt lädt das Theme Mermaid zur Laufzeit von unpkg.com — eine Anfrage an einen
// fremden Server, und rund 3 MB JavaScript. Pele läuft ohne DOM (wie im Render-Sidecar,
// `render-sidecar/mermaid.mjs`); genommen wird die Fassung des Frontends samt seinen Helfern, damit
// ein Diagramm auf der Seite so aussieht wie in der App.
//
// Eingabe (stdin): JSON-Liste von Mermaid-Quellen. Ausgabe (stdout): JSON-Liste, je Quelle
// `{ "svg": … }` oder `{ "fehler": … }`. Aufgerufen von `vorbau.py`, einmal je Bau.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WURZEL = join(dirname(fileURLToPath(import.meta.url)), '..');
const FRONTEND = join(WURZEL, 'frontend');

const pele = await import(pathToFileURL(join(FRONTEND, 'node_modules', 'pele', 'dist', 'pele.js')).href);
const { festeFarben, mermaidReparieren } = await import(
  pathToFileURL(join(FRONTEND, 'src', 'lib', 'peleHilfen.js')).href
);

// Breite des Textbereichs der Seite; ein zu breites Diagramm setzt Pele neu, statt es zu schrumpfen.
const BREITE = 680;

const quellen = JSON.parse(readFileSync(0, 'utf-8'));
const ergebnis = quellen.map((quelle, i) => {
  try {
    const { svg } = pele.render(mermaidReparieren(quelle), {
      links: false, images: false, idPrefix: `diagramm-${i}-`, maxWidth: BREITE,
    });
    return { svg: festeFarben(svg) };
  } catch (fehler) {
    return { fehler: String(fehler?.message ?? fehler) };
  }
});
process.stdout.write(JSON.stringify(ergebnis));
