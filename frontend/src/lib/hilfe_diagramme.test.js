// Diagramme in der Hilfe: Steht in `docs/user` ein Mermaid-Block, muss die Hilfe ihn rendern.
// Bis 0.86 hatte keine Hilfeseite `use:renderDiagrams` — es gab auch kein Diagramm. Das erste
// (`chat.md`, „Formeln, Chemie und Diagramme“, Päckchen BL Schritt 16) erschien deshalb als Quelltext,
// auf der Produktseite dagegen als Bild.
import { describe, expect, it } from 'vitest';
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HIER = dirname(fileURLToPath(import.meta.url));
const DOCS = join(HIER, '..', '..', '..', 'docs', 'user');
const ROUTEN = join(HIER, '..', 'routes', '(app)', 'help');

// Ein Zaun ```mermaid am Zeilenanfang (auch eingerückt in einer Liste); Beispiele mit vier
// Backticks drumherum zählen mit — dann rendert die Hilfe eben auch nichts Falsches.
const MERMAID = /^[ \t]*```mermaid[ \t]*$/m;

describe('Diagramme in der Hilfe', () => {
    it('die Hilfe enthält mindestens ein Diagramm (sonst prüft dieser Test nichts)', () => {
        const mit = readdirSync(DOCS).filter((f) => f.endsWith('.md') && MERMAID.test(readFileSync(join(DOCS, f), 'utf8')));
        expect(mit.length).toBeGreaterThan(0);
    });

    it.each([
        ['Hilfeseite', join(ROUTEN, '[seite]', '+page.svelte')],
        ['Übersicht', join(ROUTEN, '+page.svelte')],
    ])('%s rendert Mermaid-Blöcke', (_, datei) => {
        const quelle = readFileSync(datei, 'utf8');
        expect(quelle).toMatch(/import \{ renderDiagrams \} from '\$lib\/diagrams\.js'/);
        expect(quelle).toMatch(/use:renderDiagrams/);
    });
});
