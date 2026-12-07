import { marked } from 'marked';
import markedFootnote from 'marked-footnote';
import { hilfeAusChat } from './hilfe_link.js';
import { ohneSymbole, symbolHtml } from './hilfe_symbole.js';
import DOMPurify from 'dompurify';
import { fremdeQuellenSperren } from './fremde_quellen.js';
import hljs from 'highlight.js/lib/core';
import katex from 'katex';
import 'katex/contrib/mhchem'; // registriert \ce{} und \pu{} (Chemie) auf der katex-Instanz

// Sprachimporte
import javascript from 'highlight.js/lib/languages/javascript';
import typescript from 'highlight.js/lib/languages/typescript';
import python from 'highlight.js/lib/languages/python';
import bash from 'highlight.js/lib/languages/bash';
import sql from 'highlight.js/lib/languages/sql';
import yaml from 'highlight.js/lib/languages/yaml';
import json from 'highlight.js/lib/languages/json';
import css from 'highlight.js/lib/languages/css';
import xml from 'highlight.js/lib/languages/xml';
import markdown from 'highlight.js/lib/languages/markdown';
import plaintext from 'highlight.js/lib/languages/plaintext';

hljs.registerLanguage('javascript', javascript);
hljs.registerLanguage('typescript', typescript);
hljs.registerLanguage('python', python);
hljs.registerLanguage('bash', bash);
hljs.registerLanguage('shell', bash); // Alias
hljs.registerLanguage('sql', sql);
hljs.registerLanguage('yaml', yaml);
hljs.registerLanguage('json', json);
hljs.registerLanguage('css', css);
hljs.registerLanguage('xml', xml);
hljs.registerLanguage('html', xml); // Alias
hljs.registerLanguage('markdown', markdown);
hljs.registerLanguage('plaintext', plaintext);

marked.use({ gfm: true, breaks: true });

// Kein Nachladen fremder Quellen aus angezeigtem Text (Schritt 10, `lib/fremde_quellen.js`).
fremdeQuellenSperren(DOMPurify);

// Code-Block-Renderer
const renderer = new marked.Renderer();

/**
 * Anker-Kennung einer Überschrift — kleingeschrieben, Satzzeichen weg, Leerzeichen zu
 * Bindestrichen. Umlaute bleiben.
 *
 * ⚠️ **Ohne `id` an der Überschrift ist jeder Seitenanker tot.** `marked` erzeugt von
 * sich aus keine; die Anwenderdoku trug am 24.09.2026 acht `](#…)`-Links, von denen
 * **keiner** funktionierte — sie sahen wie ein Weg aus und führten nirgendwohin.
 */
export function ueberschriftId(text) {
    return String(text)
        .toLowerCase()
        .trim()
        .replace(/<[^>]*>/g, '')
        .replace(/[^\p{L}\p{N}\s-]/gu, '')
        .replace(/\s+/g, '-');
}

renderer.heading = ({ text, depth, tokens }) => {
    const inhalt = tokens ? marked.Parser.parseInline(tokens) : text;
    return `<h${depth} id="${ueberschriftId(text)}">${inhalt}</h${depth}>`;
};

/**
 * Ob `datei.md`-Verweise auf Hilfe-Adressen umgeschrieben werden.
 *
 * ⚠️ **Nur in der Hilfe.** Dieselbe Funktion rendert Chat-Antworten und Wissensknoten;
 * dort ist `foo.md` ein Dateiname und keine Seite dieser Plattform. Die Umschreibung ist
 * deshalb ein Schalter und keine Regel.
 */
let _dokuLinks = false;

/** Chat-Antwort: Hilfe-Links bekommen `?von=chat` (BN Schritt 5, `hilfe_link.js`). */
let _ausChat = false;
// Zeilenumbruch der Quelle = <br> (Chat), nicht aber in der Hilfe: Deren Quelltext ist
// fest umbrochen, dort hieße das ein Umbruch mitten im Satz (Jan, 04.12.2026). Ebenso
// Bausteine (`festUmbrochen`): Bildungsplan-Import und Seeds brechen mitten im Satz um
// (BU-Durchgang 05.12.2026) — dort gilt wie in der Hilfe nur die Leerzeile als Absatz.
let _breaks = true;

/**
 * `erste-schritte.md` → `/help/erste-schritte`, `faecher.md#archiv` → `/help/faecher#archiv`.
 *
 * ⚠️ **Das Inhaltsverzeichnis der Hilfe hat bis zum 26.09.2026 ins Leere geführt.** Die
 * Übersichtsseite ist `docs/user/README.md`; ihre Verweise sind Dateinamen, weil die
 * Doku auch außerhalb der Anwendung gelesen wird (im Repository, später auf einer
 * Webseite). In der Anwendung landete ein Klick auf `/help/erste-schritte.md` — in einem
 * **neuen Tab**, mit 404. Aufgefallen beim Umbau auf die dynamische Route.
 */
function alsHilfepfad(href) {
    const treffer = /^([a-z0-9-]+)\.md(#.*)?$/i.exec(String(href || ''));
    if (!treffer) return null;
    const [, datei, anker = ''] = treffer;
    return datei.toLowerCase() === 'readme' ? `/help${anker}` : `/help/${datei}${anker}`;
}

renderer.link = ({ href, title, text }) => {
    const titleAttr = title ? ` title="${title}"` : '';
    const hilfepfad = _dokuLinks ? alsHilfepfad(href) : null;
    // ⚠️ **Seitenanker bleiben im Tab.** `target="_blank"` galt für *jeden* Link — ein
    // `#abschnitt` öffnete damit eine neue Seite, und zwar ohne Sprungziel. Dasselbe
    // gilt für Verweise auf andere Hilfeseiten: Sie führen innerhalb der Anwendung
    // weiter.
    const intern = hilfepfad !== null || String(href || '').startsWith('#');
    const ziel = intern ? '' : ' target="_blank" rel="noopener noreferrer"';
    const adresse = hilfepfad ?? (_ausChat ? hilfeAusChat(href) : href);
    return `<a href="${adresse}"${titleAttr}${ziel}>${text}</a>`;
};

/**
 * Bild-Platzhalter im Chat (28.11.2026, Bild-Assistent): Das Modell schrieb nach einem
 * erzeugten Bild selbst `![Skizze](bild)` oder `(bild.png)` in den Text — eine Quelle, die es
 * nicht gibt; das echte Bild hängt der Chat ohnehin unter die Antwort. Mit `ohneBildPlatzhalter`
 * fallen Bilder ohne echte Quelle (nicht `https:`/`http:`/`data:`, nicht `/…`) weg. Nur im Chat —
 * Bausteine und Hilfe bleiben, wie sie sind.
 */
let _ohneBildPlatzhalter = false;
const _echteBildquelle = /^(?:https?:|data:image\/|\/)/i;
renderer.image = function(token) {
    if (_ohneBildPlatzhalter && !_echteBildquelle.test(String(token.href || '').trim())) return '';
    return marked.Renderer.prototype.image.call(this, token);
};

/**
 * Ob Fettdruck als einfacher Text erscheint (0.26, Arbeitsanweisung Lauf 3, B1).
 *
 * Antworten von Schüler-Assistenten: Die Regel „keine Fettungen“ im Prompt hielt in den
 * Messungen nicht; die Plattform erzwingt die Form, statt den Prompt zu verlängern. Nur
 * `**…**`/`__…__` außerhalb von Code — Code-Blöcke und Inline-Code bleiben, wie sie sind
 * (`2**3`, `__init__`), und Kursiv bleibt.
 */
let _ohneFett = false;

renderer.strong = function({ tokens }) {
    const inhalt = this.parser.parseInline(tokens);
    return _ohneFett ? inhalt : `<strong>${inhalt}</strong>`;
};

/**
 * Rohes HTML in Werkstatt-Dokumenten (0.39, Plan F5): `wieImExport` lässt nur `<br>`, `<sub>`
 * und `<sup>` wirken, jedes andere Tag fällt weg, sein Text bleibt — dieselbe Regel wie im
 * PDF (`app/render/export.py`) und in DOCX/ODT (`app/export/pandoc.py`). Sonst zeigte die
 * Vorschau `<u>` unterstrichen, und im Export verschwand es. Im Chat bleibt alles, wie es war.
 */
let _wieImExport = false;
const EXPORT_TAG = /^<\/?(br|sub|sup)\b[^<>]*>$/i;

renderer.html = function({ text }) {
    if (!_wieImExport) return text;
    return text.replace(/<\/?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?\/?>/g, (tag) => {
        if (!EXPORT_TAG.test(tag)) return '';
        const name = tag.match(/[A-Za-z]+/)[0].toLowerCase();
        return name === 'br' ? '<br>' : tag.startsWith('</') ? `</${name}>` : `<${name}>`;
    });
};

function escapeHtml(s) {
    return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

renderer.code = function({ text, lang }) {
    // Mermaid: synchroner Platzhalter; das async Rendern macht die Svelte-Action
    // `renderDiagrams` (siehe diagrams.js). Quelle als (escaptes) Textinhalt — die
    // Action liest sie via textContent zurück.
    // Fence-Tag normalisieren (case-insensitiv, getrimmt) — LLMs variieren die
    // Schreibweise (CircuiTikZ, circuittikz-Tippfehler, …).
    const langNorm = (lang || '').trim().toLowerCase();

    if (langNorm === 'mermaid') {
        return `<div class="mermaid-block">${escapeHtml(text)}</div>`;
    }
    // Server-Render (Phase 17): synchroner Platzhalter; das async Rendern (POST an
    // /render/circuit) übernimmt die Svelte-Action `renderServerBlocks` (serverRender.js).
    // Quelle als escaptes textContent — die Action liest sie zurück. Gängige Tag-Varianten
    // mitnehmen (nicht `latex`/`tex` — das wären auch Nicht-Schaltplan-Inhalte).
    if (langNorm === 'circuitikz' || langNorm === 'circuittikz' || langNorm === 'circuit') {
        return `<div class="circuit-block">${escapeHtml(text)}</div>`;
    }
    // Funktionsgraph (Phase 17, Schritt 6): ```plot-Block → Platzhalter; dieselbe
    // renderServerBlocks-Action holt das SVG (POST /render/plot).
    if (langNorm === 'plot') {
        return `<div class="plot-block">${escapeHtml(text)}</div>`;
    }
    // Strukturformel (0.30, Päckchen AH): ```smiles-Block → Platzhalter; der Server zeichnet
    // mit RDKit (POST /render/smiles), samt berechneter freier Elektronenpaare.
    if (langNorm === 'smiles') {
        return `<div class="smiles-block">${escapeHtml(text)}</div>`;
    }
    const language = lang && hljs.getLanguage(lang) ? lang : null;
    const highlighted = language
        ? hljs.highlight(text, { language }).value
        : hljs.highlightAuto(text).value;
    const displayLang = language ?? '';

    return `<div class="code-block" data-lang="${displayLang}">` +
        `<pre><code class="hljs">${highlighted}</code></pre>` +
        `</div>`;
};

/**
 * Hinweiskästen in der Schreibweise der GitHub-Hinweise (Päckchen BN, Schritt 8, E7):
 * `> [!NOTE]` allein in der ersten Zeile des Zitats, darunter der Text. Obsidian liest
 * dieselbe Form. Fünf Arten, je mit Symbol und deutschem Namen — die Farbe ist nie die
 * einzige Auskunft. Ein Zitat ohne Marke bleibt ein Zitat.
 *
 * ⚠️ Titel hinter der Marke (`> [!NOTE] Titel`, Obsidian) kennt GitHub nicht; der Wächter
 * `hinweiskaesten.test.js` hält die Hilfe davon frei. Den Titel schreibt man fett an den Textanfang.
 */
const _SVG = (pfad) =>
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" ` +
    `stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${pfad}</svg>`;
export const HINWEIS_ARTEN = {
    NOTE: { name: 'Hinweis', symbol: _SVG('<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>') },
    TIP: { name: 'Tipp', symbol: _SVG('<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>') },
    IMPORTANT: { name: 'Wichtig', symbol: _SVG('<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M12 7v2"/><path d="M12 13h.01"/>') },
    WARNING: { name: 'Achtung', symbol: _SVG('<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>') },
    CAUTION: { name: 'Vorsicht', symbol: _SVG('<path d="M12 16h.01"/><path d="M12 8v4"/><path d="M15.312 2a2 2 0 0 1 1.414.586l4.688 4.688A2 2 0 0 1 22 8.688v6.624a2 2 0 0 1-.586 1.414l-4.688 4.688a2 2 0 0 1-1.414.586H8.688a2 2 0 0 1-1.414-.586l-4.688-4.688A2 2 0 0 1 2 15.312V8.688a2 2 0 0 1 .586-1.414l4.688-4.688A2 2 0 0 1 8.688 2z"/>') },
};
const _HINWEIS = /^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*\n([\s\S]*)$/;

renderer.blockquote = function (token) {
    const m = _HINWEIS.exec(String(token.text ?? '').replace(/^\s+/, ''));
    if (!m) return `<blockquote>\n${this.parser.parse(token.tokens)}</blockquote>\n`;
    const art = HINWEIS_ARTEN[m[1]];
    const inhalt = this.parser.parse(marked.lexer(m[2], { ...marked.defaults, breaks: _breaks }));
    return `<div class="hinweis hinweis-${m[1].toLowerCase()}" role="note">` +
        `<p class="hinweis-titel">${art.symbol}<span>${art.name}</span></p>${inhalt}</div>\n`;
};

marked.use({ renderer });

// ── KaTeX (Mathe + Chemie via mhchem) ───────────────────────────────────────
// Strategie (Plan Phase 15, D2): KaTeX-Ausgabe wird von uns aus der Quell-Notation
// ERZEUGT (vertrauenswürdig, KaTeX rendert TeX in eine feste span/MathML-Struktur,
// `trust:false` per Default → kein \href javascript:). Sie soll die strikte
// DOMPurify-Sanitisierung des Markdowns NICHT aufweichen. Deshalb: marked-Extension
// liefert nur einen Platzhalter, die echte KaTeX-Ausgabe wird erst NACH DOMPurify
// wieder eingesetzt — so bleibt DOMPurify strikt und zerschießt KaTeX-Styles nicht.
//
// Die Extension respektiert über marked den Code-Kontext: Formeln in `…`-Spans und
// ```-Blöcken bleiben Quelltext (wichtig z. B. für `$VAR` in Bash-Snippets).

// Per-Aufruf-Speicher. marked.parse läuft synchron und nicht-reentrant, daher ist
// das modulweite Zurücksetzen am Anfang von renderMarkdown sicher.
let _mathStore = {};
let _mathCount = 0;
let _mathNonce = '';

/** KaTeX-Ausgabe für eine Formel, oder ``null``, wenn selbst KaTeX aufgibt. */
function katexHtml(tex, display) {
    try {
        return katex.renderToString(tex, {
            displayMode: !!display,
            throwOnError: false, // fehlerhafte/unvollständige Formeln (Streaming!) nicht werfen
            output: 'htmlAndMathml',
        });
    } catch {
        // Sollte mit throwOnError:false praktisch nicht auftreten.
        return null;
    }
}

/**
 * Lesbare Anzeige einer Formel, die KaTeX nicht versteht (0.30, Schritt 6).
 *
 * Mit `throwOnError: false` setzt KaTeX die ganze Quelle rot in die Antwort — bei einer
 * abgesetzten Formel mit `tikzpicture` darin eine Wand aus TeX (Prod, 02.11.2026). Statt
 * dessen: ein Hinweis und die Quelle zum Aufklappen. Im Fließtext bleibt die (meist kurze)
 * Quelle sichtbar, markiert; ein `<details>` würde dort den Absatz aufbrechen.
 */
function formelFehlerHtml(tex, display, meldung) {
    const titel = escapeAttr(`Formel nicht darstellbar: ${meldung}`);
    if (!display) {
        return `<code class="formel-fehler" title="${titel}">${escapeHtml('$' + tex + '$')}</code>`;
    }
    return (
        `<details class="formel-fehler" title="${titel}">` +
        '<summary>Formel nicht darstellbar</summary>' +
        `<pre>${escapeHtml(tex.trim())}</pre></details>`
    );
}

/** Wie `katexHtml`, aber eine fehlerhafte Formel wird zur lesbaren Fehleranzeige. */
function katexOderFehler(tex, display) {
    try {
        return katex.renderToString(tex, {
            displayMode: !!display,
            throwOnError: true,
            output: 'htmlAndMathml',
        });
    } catch (e) {
        if (e instanceof katex.ParseError) {
            return formelFehlerHtml(tex, display, String(e.rawMessage ?? e.message).slice(0, 200));
        }
        return null;
    }
}

function renderKatexPlaceholder(tex, display) {
    const html = katexOderFehler(tex, display);
    if (html === null) {
        // Rohtext zurückgeben — DOMPurify escapet ihn im weiteren Verlauf.
        const d = display ? '$$' : '$';
        return d + tex + d;
    }
    const id = _mathCount++;
    const d = display ? '$$' : '$';
    // Die Quellnotation wird mitgeführt: Landet der Platzhalter in einem ATTRIBUT
    // (Bild-`alt`), tritt sie an die Stelle der HTML-Ausgabe — siehe renderMarkdown.
    _mathStore[id] = { html, quelle: d + tex + d };
    return `KMATH${_mathNonce}X${id}X`;
}

// Display-Mathe ($$…$$, \[…\]) — auch als Inline-Fallback verwendet.
function matchDisplayMath(src) {
    let m;
    if ((m = /^\$\$([\s\S]+?)\$\$/.exec(src))) return { raw: m[0], text: m[1], display: true };
    if ((m = /^\\\[([\s\S]+?)\\\]/.exec(src))) return { raw: m[0], text: m[1], display: true };
    return null;
}

// Inline-Mathe: Display zuerst, dann \(…\) und $…$.
// $…$-Heuristik gegen Währungs-Fehltreffer (D1): öffnendes $ nicht von Space/$ gefolgt,
// schließendes $ nicht von einer Ziffer gefolgt ($5 … $10 bleibt so Text).
function matchInlineMath(src) {
    const d = matchDisplayMath(src);
    if (d) return d;
    let m;
    if ((m = /^\\\(([\s\S]+?)\\\)/.exec(src))) return { raw: m[0], text: m[1], display: false };
    if ((m = /^\$(?![\s$])((?:\\.|[^$\\\n])+?)\$(?!\d)/.exec(src)))
        return { raw: m[0], text: m[1], display: false };
    return null;
}

// Ein abgesetzter Block beginnt nur am Zeilenanfang (höchstens drei Leerzeichen davor, wie jeder
// Block in CommonMark). Bis 0.86 meldete `start` jedes `$$` im Text: marked brach den Absatz dort ab —
// auch mitten in einem Code-Span — und setzte den Rest als abgesetzte Formel. `$$…$$` mitten im Satz
// übernimmt `katexInline` (das Code-Spans respektiert).
const _BLOCK_ANFANG = /(^|\n)[ \t]{0,3}(?=\$\$|\\\[)/;

const katexBlockExt = {
    name: 'katexBlock',
    level: 'block',
    start(src) {
        const m = _BLOCK_ANFANG.exec(src);
        return m ? m.index + m[1].length : undefined;
    },
    tokenizer(src) {
        const einzug = /^[ \t]{0,3}/.exec(src)[0];
        const t = matchDisplayMath(src.slice(einzug.length));
        if (t) return { type: 'katexBlock', raw: einzug + t.raw, text: t.text, display: t.display };
    },
    renderer(token) {
        return renderKatexPlaceholder(token.text, token.display);
    },
};

const katexInlineExt = {
    name: 'katexInline',
    level: 'inline',
    start(src) {
        const i = src.search(/\$|\\[([]/);
        return i < 0 ? undefined : i;
    },
    tokenizer(src) {
        const t = matchInlineMath(src);
        if (t) return { type: 'katexInline', raw: t.raw, text: t.text, display: t.display };
    },
    renderer(token) {
        return renderKatexPlaceholder(token.text, token.display);
    },
};

/**
 * `{{abbildung:EN_H2O.svg}}` — eine Abbildung an genau dieser Stelle im Knotentext.
 *
 * Der Platzhalter ist die Absprache zwischen drei Stellen (Paket 9): Das Seed-Skript
 * setzt ihn anstelle der Obsidian-Einbettung `![[…]]` (AP5), `_fuer_modell` im Backend
 * macht daraus die Bildbeschreibung fürs Modell (AP3), und hier wird er zu einer leeren
 * Hülle, die die Svelte-Action `renderAbbildungen` (abbildungen.js) mit dem SVG füllt.
 *
 * ⚠️ **Hier nur die Hülle, kein SVG.** Das SVG steht in `metadata.illustrationen` des
 * Knotens; `renderMarkdown` bekommt nur den Text und kennt den Knoten nicht. Dasselbe
 * Muster wie bei Mermaid und den server-gerenderten Blöcken: synchroner Platzhalter,
 * Inhalt nach dem Mount.
 *
 * `<span>`, nicht `<div>`: Der Platzhalter kann mitten in einem Absatz stehen, und ein
 * `<div>` im `<p>` ist ungültiges HTML. Die Blockdarstellung macht das Stylesheet.
 */
const abbildungExt = {
    name: 'abbildung',
    level: 'inline',
    start(src) {
        const i = src.indexOf('{{abbildung:');
        return i < 0 ? undefined : i;
    },
    tokenizer(src) {
        const treffer = /^\{\{abbildung:([^{}]+)\}\}/.exec(src);
        if (treffer) {
            return { type: 'abbildung', raw: treffer[0], datei: treffer[1].trim() };
        }
    },
    renderer(token) {
        // Nur der Dateiname, nicht der Pfad — dieselbe Regel wie im Backend: Im Vault
        // steht im Text die bare Form, im Frontmatter eine Pfadangabe.
        const datei = token.datei.split('/').pop();
        return `<span class="abbildung-block" data-datei="${escapeAttr(datei)}"></span>`;
    },
};

/**
 * `{{symbol:voll}}` — ein Symbol der Oberfläche in der Hilfe (`lib/hilfe_symbole.js`).
 * Gezeichnet nur auf Hilfeseiten (`dokuLinks`); in Chat und Bausteinen steht das Wort — eine
 * Antwort des Modells soll keine Bedienelemente nachahmen können.
 */
const symbolExt = {
    name: 'hilfesymbol',
    level: 'inline',
    start(src) {
        const i = src.indexOf('{{symbol:');
        return i < 0 ? undefined : i;
    },
    tokenizer(src) {
        const treffer = /^\{\{symbol:([a-z]+)\}\}/.exec(src);
        if (treffer) return { type: 'hilfesymbol', raw: treffer[0], name: treffer[1] };
    },
    renderer(token) {
        if (_dokuLinks) return symbolHtml(token.name) ?? escapeAttr(token.raw);
        return escapeAttr(ohneSymbole(token.raw));
    },
};

marked.use({ extensions: [katexBlockExt, katexInlineExt, abbildungExt, symbolExt] });

// ── Fußnoten (0.12, AP6b) ───────────────────────────────────────────────────
// `[^1]` im Text, `[^1]: …` darunter. Beide Exporte setzen sie um (PDF über das
// Fußnoten-Plugin von markdown-it, DOCX/ODT über Pandoc) — ohne diese Extension zeigte
// allein die Vorschau Rohtext und damit etwas anderes als die fertige Datei.
//
// ⚠️ **Die Anker brauchen eine Kennung je Ausgabe.** Im Chat stehen viele Antworten auf
// einer Seite; mit festem Präfix hätte jede ihre `footnote-1`, und ein Klick spränge
// in die erste. Der Platzhalter wird in `renderMarkdown` durch die Nonce ersetzt.
const FUSSNOTE_PLATZHALTER = 'FNPLATZHALTER';
marked.use(markedFootnote({
    prefixId: `${FUSSNOTE_PLATZHALTER}-`,
    description: 'Fußnoten',
    backRefLabel: 'Zurück zur Stelle {0}',
}));

// Explizite URL-Allowlist (Sicherheits-Audit #16): nur http(s)/mailto sowie relative bzw.
// Anchor-URLs (kein Schema). Bewusst version-UNABHÄNGIG — statt auf DOMPurifys sich änderndes
// Default-Verhalten zu vertrauen. Blockiert javascript:, data:, tel:, vbscript: usw. Es ist die
// DOMPurify-Default-Regex mit auf `https?|mailto` verengter Schema-Liste; der zweite Zweig
// (`[^a-z]|[a-z+.\-]+(?:[^a-z+.\-:]|$)`) lässt schema-lose relative Pfade und #Anker weiter zu.
// Das `\-` ist wortgleich aus DOMPurify übernommen und dort so geschrieben. Nicht
// "aufräumen" — die Regex soll gegen die Upstream-Fassung diffbar bleiben.
// eslint-disable-next-line no-useless-escape
const ALLOWED_URI_REGEXP = /^(?:(?:https?|mailto):|[^a-z]|[a-z+.\-]+(?:[^a-z+.\-:]|$))/i;

/** Escapet einen Wert für die Verwendung INNERHALB eines Attributs. */
function escapeAttr(s) {
    return escapeHtml(s).replace(/"/g, '&quot;');
}

// Ein vollständiges Tag der sanitisierten Ausgabe — inklusive Attributwerten, die ein
// `>` enthalten dürfen (`alt="a>b"`). DOMPurify serialisiert Werte stets in doppelten
// Anführungszeichen, `"[^"]*"` deckt sie deshalb ab.
const TAG = '<(?:[^>"]|"[^"]*")*>';

export function renderMarkdown(text, { dokuLinks = false, ohneFett = false, wieImExport = false, ohneBildPlatzhalter = false, ausChat = false, festUmbrochen = false } = {}) {
    if (!text) return '';
    _dokuLinks = dokuLinks;
    _ausChat = ausChat;
    _breaks = !dokuLinks && !festUmbrochen;
    _ohneBildPlatzhalter = ohneBildPlatzhalter;
    _ohneFett = ohneFett;
    _wieImExport = wieImExport;
    // Per-Aufruf-Speicher zurücksetzen; Nonce verhindert Kollision mit echtem Inhalt.
    _mathStore = {};
    _mathCount = 0;
    _mathNonce = Math.random().toString(36).slice(2, 10);

    const clean = DOMPurify.sanitize(marked.parse(text, { breaks: _breaks }), {
        ADD_TAGS: ['div'],
        ADD_ATTR: ['data-lang', 'class', 'target', 'rel'],
        // `style` ist DOMPurify-Voreinstellung, hier aber unerwünscht: Eine LLM-Antwort
        // oder ein schulweiter Wissensknoten könnte damit `url(https://fremd/…)` laden
        // (Ruf nach draußen, den diese Plattform gerade vermeidet) oder sich per
        // `position:fixed` über die Seite legen. KaTeX ist nicht betroffen — seine
        // Inline-Styles werden erst NACH der Sanitisierung eingesetzt.
        FORBID_ATTR: ['style'],
        ALLOWED_URI_REGEXP,
    });

    // DOMPurify schreibt Attributnamen klein — `data-fnplatzhalter-ref` wird zum
    // gewohnten `data-footnote-ref`, die Anker bekommen die Nonce.
    const sauber = clean
        .replaceAll(`data-${FUSSNOTE_PLATZHALTER.toLowerCase()}-`, 'data-footnote-')
        .replaceAll(FUSSNOTE_PLATZHALTER, `fn-${_mathNonce}`);
    if (_mathCount === 0) return sauber;
    // Platzhalter durch die (vertrauenswürdige) KaTeX-Ausgabe ersetzen — aber **nur im
    // Textfluss**. `![$x^2$](bild.png)` legt den Platzhalter im `alt`-ATTRIBUT ab; rohes
    // HTML bricht es dort auf, die Spans rutschen aus dem Tag heraus und der alt-Text,
    // den ein Screenreader vorliest, wird zu `<span class=`. Innerhalb eines Tags tritt
    // deshalb die Quellnotation als escapeter Klartext an die Stelle der Ausgabe.
    const platzhalter = `KMATH${_mathNonce}X(\\d+)X`;
    const imTag = new RegExp(platzhalter, 'g');
    return sauber.replace(new RegExp(`${TAG}|${platzhalter}`, 'g'), (treffer, id) =>
        id !== undefined
            ? _mathStore[id]?.html ?? ''
            : treffer.replace(imTag, (_, tagId) => escapeAttr(_mathStore[tagId]?.quelle ?? '')),
    );
}

/**
 * Vorschau einer einzelnen Formel (Formel-Dialog, 0.38): HTML oder die Fehlermeldung von
 * KaTeX — mit denselben Einstellungen wie im Chat, damit die Vorschau hält, was sie zeigt.
 *
 * @returns {{html: string, fehler: null} | {html: null, fehler: string}}
 */
export function formelVorschau(tex, abgesetzt = false) {
    try {
        return {
            html: katex.renderToString(tex, { displayMode: !!abgesetzt, throwOnError: true, output: 'htmlAndMathml' }),
            fehler: null,
        };
    } catch (e) {
        return { html: null, fehler: String(e.rawMessage ?? e.message).slice(0, 200) };
    }
}

/**
 * Nur Formeln rendern, kein Markdown — für Titel und andere einzeilige Felder.
 *
 * Bildungsplan-Kompetenzen führen ihre Formeln **im Titel**
 * (`3.1.2(10) die Zahl \(\pi\) als Verhältnis …`), und Titel stehen in Listen, Bäumen und
 * Auswahlfeldern, wo Markdown-Blockstruktur nichts zu suchen hat: `renderMarkdown` würde
 * einen `<p>` erzeugen und ein `_` oder `*` im Titel als Kursivschrift deuten.
 *
 * Deshalb hier: Text außerhalb der Formeln wird nur escapet, die Formeln übernimmt
 * KaTeX. Beides ist unbedenklich — escapeter Text kann kein Markup erzeugen, und die
 * KaTeX-Ausgabe ist dieselbe vertrauenswürdige Quelle wie in `renderMarkdown`.
 *
 * @param {string} text
 * @returns {string} HTML — als `{@html …}` einzusetzen
 */
export function renderInlineMath(text) {
    if (!text) return '';
    const quelle = String(text);
    let rest = quelle;
    let out = '';
    let gefunden = false;

    while (rest) {
        const i = rest.search(/\$|\\[([]/);
        if (i < 0) break;
        const treffer = matchInlineMath(rest.slice(i));
        if (!treffer) {
            // Kein gültiger Formelanfang — das Zeichen ist gewöhnlicher Text.
            out += escapeHtml(rest.slice(0, i + 1));
            rest = rest.slice(i + 1);
            continue;
        }
        const html = katexHtml(treffer.text, treffer.display);
        out += escapeHtml(rest.slice(0, i)) + (html ?? escapeHtml(treffer.raw));
        rest = rest.slice(i + treffer.raw.length);
        gefunden = true;
    }

    return gefunden ? out + escapeHtml(rest) : escapeHtml(quelle);
}
