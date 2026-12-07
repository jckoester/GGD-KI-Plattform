// @vitest-environment jsdom
// renderMarkdown nutzt DOMPurify → braucht im Test ein DOM (Produktion: Browser).
import { describe, it, expect } from 'vitest'
import { formelVorschau, renderInlineMath, renderMarkdown } from './markdown.js'

// KaTeX schreibt class="katex" in seine Ausgabe — verlässlicher Marker.
const hasKatex = (html) => html.includes('katex')

describe('renderMarkdown — Markdown-Grundlagen', () => {
    it('leerer Text → ""', () => {
        expect(renderMarkdown('')).toBe('')
    })

    it('rendert Standard-Markdown', () => {
        expect(renderMarkdown('Hallo **Welt**')).toContain('<strong>Welt</strong>')
    })

    it('Text ohne Mathe enthält kein KaTeX', () => {
        expect(hasKatex(renderMarkdown('Nur ganz normaler Text.'))).toBe(false)
    })

    it('entfernt gefährliches HTML weiterhin (Sanitisierung)', () => {
        const html = renderMarkdown('Hallo <script>alert(1)</script> Welt')
        expect(html).not.toContain('<script>')
    })
})

describe('renderMarkdown — URL-Allowlist (Audit #16)', () => {
    it('javascript:-Link wird entschärft', () => {
        const html = renderMarkdown('[klick](javascript:alert(1))')
        expect(html).not.toContain('javascript:')
    })

    it('data:text/html in einem Link wird blockiert', () => {
        // <a href="data:…"> ist ein Vektor (Top-Level-Navigation) → von der Allowlist erfasst.
        // (data: auf <img> ist DOMPurify-Default und kein XSS-Vektor, daher hier nicht geprüft.)
        const html = renderMarkdown('[x](data:text/html;base64,PHNjcmlwdD4=)')
        expect(html).not.toContain('data:text/html')
    })

    it('vbscript:-Link wird blockiert', () => {
        const html = renderMarkdown('[x](vbscript:msgbox(1))')
        expect(html).not.toContain('vbscript:')
    })

    it('https-Link bleibt erhalten', () => {
        const html = renderMarkdown('[GGD](https://example.de/seite)')
        expect(html).toContain('href="https://example.de/seite"')
    })

    it('mailto-Link bleibt erhalten', () => {
        const html = renderMarkdown('[Mail](mailto:info@example.de)')
        expect(html).toContain('href="mailto:info@example.de"')
    })

    it('relativer Pfad bleibt erhalten', () => {
        const html = renderMarkdown('[Hilfe](/help/chat)')
        expect(html).toContain('href="/help/chat"')
    })

    it('Anchor-Link (#) bleibt erhalten', () => {
        const html = renderMarkdown('[Abschnitt](#ziele)')
        expect(html).toContain('href="#ziele"')
    })
})

describe('renderMarkdown — Mathe (KaTeX)', () => {
    it('Inline-Mathe $…$ wird gerendert', () => {
        const html = renderMarkdown('Die Formel $E=mc^2$ ist berühmt.')
        expect(hasKatex(html)).toBe(true)
        expect(html).not.toContain('$E=mc^2$')
    })

    it('Block-Mathe $$…$$ wird gerendert (displayMode)', () => {
        const html = renderMarkdown('$$\\int_0^1 x\\,dx$$')
        expect(hasKatex(html)).toBe(true)
        expect(html).toContain('katex-display')
    })

    it('\\(…\\) als Inline-Delimiter (Bildungsplan-Notation)', () => {
        const html = renderMarkdown('Kreiszahl \\(\\pi\\) und \\(\\frac{a}{b}\\).')
        expect(hasKatex(html)).toBe(true)
        expect(html).not.toContain('\\(')
    })

    it('\\[…\\] als Block-Delimiter', () => {
        const html = renderMarkdown('\\[a^2 + b^2 = c^2\\]')
        expect(hasKatex(html)).toBe(true)
        expect(html).toContain('katex-display')
    })

    // Ein abgesetzter Block beginnt nur am Zeilenanfang. Bis 0.86 meldete `katexBlock.start` jedes `$$`
    // im Text als möglichen Blockanfang: marked brach den Absatz dort ab — mitten in einem Code-Span —
    // und setzte den Rest als abgesetzte Formel (Hilfe „Chat nutzen“, Absatz „Weiterverwenden“).
    it('$$ in Inline-Code mitten im Satz bleibt Code, der Absatz bleibt ganz', () => {
        const html = renderMarkdown('In der Zwischenablage landet die Schreibweise `$$…$$`, die sich wieder einfügen lässt.')
        expect(html).toContain('<code>$$…$$</code>')
        expect(html).not.toContain('katex-display')
        expect(html.match(/<p>/g)).toHaveLength(1)
    })

    it('$$…$$ mitten im Satz wird Formel im Absatz, kein eigener Block', () => {
        const html = renderMarkdown('Vorher $$x^2$$ nachher.')
        expect(hasKatex(html)).toBe(true)
        expect(html.match(/<p>/g)).toHaveLength(1)
        expect(html).toContain('nachher.')
    })

    it('$$…$$ am Zeilenanfang nach einem Absatz bleibt ein Block', () => {
        const html = renderMarkdown('Ergibt\n$$\\int_0^1 x\\,dx$$\nund weiter.')
        expect(html).toContain('katex-display')
    })

    it('sanitisiert umgebendes Markdown trotz Mathe', () => {
        const html = renderMarkdown('$x$ <script>alert(1)</script>')
        expect(hasKatex(html)).toBe(true)
        expect(html).not.toContain('<script>')
    })
})

describe('renderMarkdown — Chemie (mhchem)', () => {
    // mhchem muss geladen sein, sonst rendert KaTeX \ce/\pu als Fehler (class="katex-error").
    // Die TeX-Quelle (\ce…) steht bewusst in der MathML-<annotation> — das ist korrekt;
    // entscheidend ist die Abwesenheit von katex-error.
    it('rendert eine Reaktionsgleichung \\ce{…} fehlerfrei', () => {
        const html = renderMarkdown('Knallgas: $\\ce{2 H2 + O2 -> 2 H2O}$')
        expect(hasKatex(html)).toBe(true)
        expect(html).not.toContain('katex-error')
    })

    it('rendert \\pu{…} (physikalische Einheit) fehlerfrei', () => {
        const html = renderMarkdown('Energie $\\pu{1.2e3 J//mol}$')
        expect(hasKatex(html)).toBe(true)
        expect(html).not.toContain('katex-error')
    })

    it('Zustände/Pfeile: \\ce{CaCO3 ->[\\Delta] CaO + CO2 ^} fehlerfrei', () => {
        const html = renderMarkdown('$\\ce{CaCO3 ->[\\Delta] CaO + CO2 ^}$')
        expect(hasKatex(html)).toBe(true)
        expect(html).not.toContain('katex-error')
    })
})

describe('renderMarkdown — Code-Kontext bleibt Quelltext', () => {
    it('Inline-Code mit $…$ wird nicht als Mathe gerendert', () => {
        const code = '`' + '$x$' + '`'
        const html = renderMarkdown(code)
        expect(hasKatex(html)).toBe(false)
        expect(html).toContain('<code>$x$</code>')
    })

    it('Bash-Codeblock mit $VAR bleibt unverändert', () => {
        const html = renderMarkdown('```bash\necho $HOME $PATH\n```')
        expect(hasKatex(html)).toBe(false)
        expect(html).toContain('$HOME')
    })
})

describe('renderMarkdown — Mermaid-Platzhalter', () => {
    it('```mermaid wird zu einem .mermaid-block-Platzhalter (nicht hervorgehoben)', () => {
        const html = renderMarkdown('```mermaid\ngraph TD\n A --> B\n```')
        expect(html).toContain('mermaid-block')
        expect(html).not.toContain('hljs') // kein Syntax-Highlighting für Mermaid
        expect(html).toContain('graph TD') // Quelle bleibt als Textinhalt erhalten
    })

    it('normale Codeblöcke werden weiterhin hervorgehoben (Regression)', () => {
        const html = renderMarkdown('```python\nprint("hi")\n```')
        expect(html).toContain('hljs')
        expect(html).not.toContain('mermaid-block')
    })

    it('Mermaid-Block überlebt die Sanitisierung', () => {
        const html = renderMarkdown('```mermaid\nflowchart LR\n X-->Y\n```')
        expect(html).toContain('class="mermaid-block"')
    })
})

describe('renderMarkdown — False-Positive-Disziplin & Robustheit', () => {
    it('Währungsbeträge lösen kein Mathe aus', () => {
        expect(hasKatex(renderMarkdown('Das kostet 5 $ und nochmal 10 $.'))).toBe(false)
    })

    it('$5 und $10 bleiben Text', () => {
        expect(hasKatex(renderMarkdown('Ich habe $5 und du hast $10.'))).toBe(false)
    })

    it('unvollständige Formel (Streaming) wirft nicht und bleibt Text', () => {
        let html
        expect(() => {
            html = renderMarkdown('Gerade tippe ich $x^2 +')
        }).not.toThrow()
        expect(hasKatex(html)).toBe(false)
        expect(html).toContain('$x^2 +')
    })

    it('fehlerhafte TeX in $…$ wirft nicht (throwOnError:false)', () => {
        expect(() => renderMarkdown('$\\frac{1}{$')).not.toThrow()
    })
})

describe('renderInlineMath — Formeln in Titeln', () => {
    // Bildungsplan-Kompetenzen tragen ihre Formeln im Titel; Titel stehen in Bäumen und
    // Listen, wo Markdown-Blockstruktur nichts zu suchen hat.
    const BP_TITEL = '3.1.2(10) die Zahl \\(\\pi\\) als Verhältnis von Umfang erklären'

    it('rendert \\(…\\) aus einem echten Bildungsplan-Titel', () => {
        expect(hasKatex(renderInlineMath(BP_TITEL))).toBe(true)
    })

    it('erzeugt keinen Absatz — anders als renderMarkdown', () => {
        expect(renderInlineMath(BP_TITEL)).not.toContain('<p>')
        expect(renderMarkdown(BP_TITEL)).toContain('<p>')
    })

    it('lässt Markdown-Zeichen Text bleiben', () => {
        // Ein Titel wie „Wachstum a_1 * q^n" darf nicht kursiv werden.
        const html = renderInlineMath('Der Wert _n_ und *m* bleiben Text')
        expect(html).not.toContain('<em>')
        expect(html).toContain('_n_')
    })

    it('escapet HTML im umgebenden Text', () => {
        const html = renderInlineMath('<script>alert(1)</script> und \\(x\\)')
        expect(html).not.toContain('<script>')
        expect(html).toContain('&lt;script&gt;')
        expect(hasKatex(html)).toBe(true)
    })

    it('escapet auch, wenn gar keine Formel vorkommt', () => {
        expect(renderInlineMath('a < b & c')).toBe('a &lt; b &amp; c')
    })

    it('rendert mehrere Formeln in einem Titel', () => {
        const html = renderInlineMath('\\(a^2\\) plus \\(b^2\\)')
        expect(html.match(/class="katex"/g)?.length).toBe(2)
        expect(html).toContain('plus')
    })

    it('beherrscht auch $…$', () => {
        expect(hasKatex(renderInlineMath('Formel $x^2$ hier'))).toBe(true)
    })

    it('lässt ein einzelnes Dollarzeichen in Ruhe', () => {
        const html = renderInlineMath('Das kostet 5 $ pro Stück')
        expect(hasKatex(html)).toBe(false)
        expect(html).toContain('5 $ pro')
    })

    it('leerer Text → ""', () => {
        expect(renderInlineMath('')).toBe('')
        expect(renderInlineMath(null)).toBe('')
        expect(renderInlineMath(undefined)).toBe('')
    })

    it('kaputte Formel zerstört den Titel nicht', () => {
        const html = renderInlineMath('Anfang \\(\\frac{1 offen und Text danach')
        expect(html).toContain('Anfang')
        expect(html).toContain('Text danach')
    })
})

describe('renderInlineMath — echte Bildungsplan-Titel', () => {
    // Wörtlich aus der Datenbank; sie decken die Makros ab, die im BP tatsächlich
    // vorkommen (\frac, \cdot, \mathrm, Hoch-/Tiefstellung, mehrere Formeln je Titel).
    const ECHT = [
        '3.6.2.1(6) die Kapazität eines Kondensators erläutern ( \\(C = \\frac{Q}{U}\\) )',
        '3.2.2(6) die Lageenergie berechnen ( \\(E_\\mathrm{Lage} = m \\cdot g \\cdot h\\) , Nullniveau)',
        '3.4.4(3) charakteristische Eigenschaften der Funktion \\(f\\) mit \\(f(x)=e^{x}\\) beschreiben',
        '3.3.3(4) die Beziehungen \\(sin^2(\\alpha) + cos^2(\\alpha) = 1\\) , \\(sin(90° - \\alpha) = cos(\\alpha)\\)',
    ]

    it.each(ECHT)('rendert: %s', (titel) => {
        const html = renderInlineMath(titel)
        expect(hasKatex(html)).toBe(true)
        // Die Quell-Notation darf nicht mehr sichtbar sein …
        expect(html).not.toContain('\\(')
        // … und der umgebende Text bleibt erhalten.
        expect(html).toContain(titel.slice(0, 10))
    })

    it('rendert jede Formel eines Titels einzeln', () => {
        const html = renderInlineMath(ECHT[3])
        expect(html.match(/class="katex"/g)?.length).toBe(2)
    })
})

// ── Sanitisierungs-Durchgang 17.09.2026 ─────────────────────────────────────
// Die älteren Zusagen oben prüfen auf `not.toContain('<script>')`. Das ist die schwache
// Form: Sie übersieht jeden Vektor, der ohne dieses Tag auskommt. Die folgenden Tests
// bauen die Ausgabe deshalb zu echtem DOM und schauen nach, was darin steht.

/** Rendert und gibt das aufgebaute DOM zurück. */
function alsDom(md) {
    const wurzel = document.createElement('div')
    wurzel.innerHTML = renderMarkdown(md)
    return wurzel
}

/** Alle Event-Handler-Attribute (`on…`) im Ergebnis. */
function handler(wurzel) {
    return [...wurzel.querySelectorAll('*')].flatMap((el) =>
        [...el.attributes].filter((a) => /^on/i.test(a.name)).map((a) => `${el.tagName}/${a.name}`),
    )
}

describe('renderMarkdown — kein aktiver Inhalt (am DOM geprüft)', () => {
    const NUTZLASTEN = [
        ['img onerror', '<img src=x onerror=alert(1)>'],
        ['svg onload', '<svg onload=alert(1)></svg>'],
        ['iframe srcdoc', '<iframe srcdoc="<script>alert(1)</script>"></iframe>'],
        ['title-Ausbruch', '[x](https://a.de "t\\" onmouseover=\\"alert(1)")'],
        ['mXSS noscript', '<noscript><p title="</noscript><img src=x onerror=alert(1)>"></noscript>'],
        ['mXSS math/mtext', '<math><mtext><table><mglyph><style><!--</style><img src=x onerror=alert(1)>'],
    ]

    for (const [name, nutzlast] of NUTZLASTEN) {
        it(`${name} hinterlässt keinen Handler`, () => {
            expect(handler(alsDom(nutzlast))).toEqual([])
        })
    }

    it('DOM-Clobbering über name="nodeName" wird entschärft', () => {
        const dom = alsDom('<form><input name="nodeName"></form>')
        expect(dom.querySelector('input')?.getAttribute('name')).toBeNull()
    })

    it('KaTeX \\href erzeugt keinen Link (trust:false)', () => {
        const dom = alsDom('$\\href{javascript:alert(1)}{klick}$')
        expect(dom.querySelector('a')).toBeNull()
        // Die Quelle bleibt im MathML-`annotation`-Element stehen — als Text, nicht als
        // URL. Geprüft wird deshalb, dass KEIN Attribut das Schema trägt.
        const attribute = [...dom.querySelectorAll('*')].flatMap((el) =>
            [...el.attributes].map((a) => a.value),
        )
        expect(attribute.some((v) => v.includes('javascript:'))).toBe(false)
    })
})

describe('renderMarkdown — `style` ist kein Kanal nach draußen', () => {
    it('entfernt style mit externer URL', () => {
        const html = renderMarkdown('<p style="background:url(https://fremd.example/beacon)">x</p>')
        expect(html).not.toContain('fremd.example')
        expect(html).not.toContain('style=')
    })

    it('entfernt style, das die Seite überdecken würde', () => {
        const html = renderMarkdown('<div style="position:fixed;inset:0;z-index:9999">X</div>')
        expect(html).not.toContain('position:fixed')
    })

    it('die Inline-Styles von KaTeX bleiben — sie kommen erst nach der Sanitisierung', () => {
        // Sonst wäre die Formeldarstellung zerstört: KaTeX setzt Höhen und Abstände
        // ausschließlich über style.
        expect(renderMarkdown('$x^2$')).toContain('style="height')
    })
})

describe('renderMarkdown — Formeln brechen kein Attribut auf', () => {
    it('Formel im alt-Text bleibt Klartext statt HTML', () => {
        const dom = alsDom('![$x^2$](/b.png)')
        const img = dom.querySelector('img')
        expect(img?.getAttribute('alt')).toBe('$x^2$')
        // Nichts ist aus dem Tag herausgerutscht: das Bild ist das einzige Element.
        expect(dom.querySelectorAll('span.katex')).toHaveLength(0)
    })

    it('auch mit einem `>` im alt-Text davor', () => {
        // Das `>` bleibt im Attributwert unescaped — ein naiver Tag-Scanner hielte das
        // Tag hier für beendet und setzte den Rest als HTML ein.
        const dom = alsDom('![a > b $x^2$](/b.png)')
        expect(dom.querySelector('img')?.getAttribute('alt')).toBe('a > b $x^2$')
        expect(dom.querySelectorAll('span.katex')).toHaveLength(0)
    })

    it('im Textfluss wird weiterhin echtes KaTeX eingesetzt', () => {
        const dom = alsDom('Text $x^2$ und ![bild](/b.png)')
        expect(dom.querySelectorAll('span.katex').length).toBeGreaterThan(0)
        expect(dom.querySelector('img')?.getAttribute('alt')).toBe('bild')
    })

    it('Anführungszeichen in der Formel sprengen das Attribut nicht', () => {
        const dom = alsDom('![$\\text{a"b}$](/b.png)')
        expect(dom.querySelectorAll('img')).toHaveLength(1)
        expect(handler(dom)).toEqual([])
    })
})

describe("Verweise zwischen Hilfeseiten", () => {
    it("⚠️ `datei.md` wird in der Hilfe zur Hilfe-Adresse", () => {
        // Die Übersichtsseite der Hilfe ist `docs/user/README.md`; ihre Verweise sind
        // Dateinamen, weil die Doku auch außerhalb der Anwendung gelesen wird. In der
        // Anwendung landete ein Klick bis zum 26.09.2026 auf `/help/erste-schritte.md`
        // — in einem neuen Tab, mit 404. Das Inhaltsverzeichnis führte also ins Leere.
        const html = renderMarkdown("[Start](erste-schritte.md)", { dokuLinks: true })
        expect(html).toContain('href="/help/erste-schritte"')
        expect(html).not.toContain("target=")
    })

    it("nimmt den Anker mit und kennt die Übersicht", () => {
        const mitAnker = renderMarkdown("[Archiv](faecher.md#archiv)", { dokuLinks: true })
        expect(mitAnker).toContain('href="/help/faecher#archiv"')
        const uebersicht = renderMarkdown("[Zurück](README.md)", { dokuLinks: true })
        expect(uebersicht).toContain('href="/help"')
    })

    it("⚠️ **nur** in der Hilfe — sonst ist `foo.md` ein Dateiname", () => {
        // Dieselbe Funktion rendert Chat-Antworten und Wissensknoten. Dort auf eine
        // Hilfeseite umzuleiten wäre schlicht falsch.
        const html = renderMarkdown("[Anhang](anleitung.md)")
        expect(html).toContain('href="anleitung.md"')
        expect(html).toContain("target=")
    })

    it("lässt echte Adressen unberührt", () => {
        const html = renderMarkdown("[Extern](https://example.org/a.md)", { dokuLinks: true })
        expect(html).toContain('href="https://example.org/a.md"')
        expect(html).toContain("target=")
    })
})

describe('renderMarkdown — Fußnoten (0.12, AP6b)', () => {
    const DOK = 'Wasser siedet bei 100 °C.[^1]\n\n[^1]: Bei Normaldruck.'

    it('macht aus [^1] eine Verweisnummer und eine Liste — kein Rohtext', () => {
        const html = renderMarkdown(DOK)
        expect(html).not.toContain('[^1]')
        expect(html).toMatch(/<sup><a [^>]*href="#fn-[a-z0-9]+-1"[^>]*>1<\/a><\/sup>/)
        expect(html).toContain('<section class="footnotes"')
        expect(html).toContain('Bei Normaldruck.')
    })

    it('Verweis und Ziel passen zusammen, und jede Ausgabe hat eigene Anker', () => {
        const a = renderMarkdown(DOK)
        const b = renderMarkdown(DOK)
        const ziel = (html) => /href="#(fn-[a-z0-9]+-1)"/.exec(html)[1]
        expect(a).toContain(`<li id="${ziel(a)}"`)
        // Im Chat stehen viele Antworten untereinander — gleiche Anker sprängen in die erste.
        expect(ziel(a)).not.toBe(ziel(b))
    })

    it('lässt keinen Platzhalter zurück', () => {
        expect(renderMarkdown(DOK)).not.toMatch(/fnplatzhalter/i)
        expect(renderMarkdown(DOK)).toContain('data-footnote-ref')
    })

    it('ohne Fußnote kein Fußnotenabschnitt — und nichts vom vorigen Aufruf', () => {
        renderMarkdown(DOK)
        const html = renderMarkdown('Nur Text.')
        expect(html).not.toContain('footnotes')
        expect(html).not.toContain('Normaldruck')
    })

    it('rendert Formeln auch in der Fußnote', () => {
        expect(hasKatex(renderMarkdown('Satz.[^1]\n\n[^1]: Mit $x^2$.'))).toBe(true)
    })
})

describe('ohneFett (Schüler-Assistenten, 0.26 B1)', () => {
    it('zeigt Fettdruck als einfachen Text, Kursiv und Code bleiben', () => {
        const html = renderMarkdown('Das ist **wichtig** und __auch__, *kursiv*, `2**3` und\n\n```python\nx = 2**3\n```', { ohneFett: true });
        expect(html).not.toContain('<strong>');
        expect(html).toContain('wichtig');
        expect(html).toContain('<em>kursiv</em>');
        expect(html).toContain('2**3');
    });
    it('lässt Fettdruck ohne Schalter stehen', () => {
        expect(renderMarkdown('**wichtig**')).toContain('<strong>wichtig</strong>');
    });
});

describe('renderMarkdown — Formel, die KaTeX nicht versteht (0.30)', () => {
    // Der Fall von Prod (02.11.2026): TikZ in einer abgesetzten Formel.
    const tikz = 'Phenolat:\n\n\\[\n\\begin{tikzpicture}\n\\draw (0,0) -- (1,0);\n\\end{tikzpicture}\n\\]'

    it('abgesetzt: Hinweis und Quelle zum Aufklappen statt roter TeX-Wand', () => {
        const dom = document.createElement('div')
        dom.innerHTML = renderMarkdown(tikz)
        const details = dom.querySelector('details.formel-fehler')
        expect(details).not.toBeNull()
        expect(details.querySelector('summary').textContent).toBe('Formel nicht darstellbar')
        expect(details.querySelector('pre').textContent).toContain('\\begin{tikzpicture}')
        expect(details.open).toBe(false)
        expect(details.getAttribute('title')).toMatch(/tikzpicture/)
        expect(dom.querySelector('.katex-error')).toBeNull()
    })

    it('im Fließtext: markierte Quelle, Absatz bleibt ganz', () => {
        const dom = document.createElement('div')
        dom.innerHTML = renderMarkdown('Vorher $\\gibtsnicht{x}$ nachher.')
        expect(dom.querySelectorAll('p')).toHaveLength(1)
        const code = dom.querySelector('p > code.formel-fehler')
        expect(code.textContent).toBe('$\\gibtsnicht{x}$')
        expect(code.getAttribute('title')).toMatch(/^Formel nicht darstellbar/)
    })

    it('escapet die Quelle', () => {
        const html = renderMarkdown('\\[ \\fehler <img src=x onerror=alert(1)> \\]')
        expect(html).not.toContain('<img')
        expect(html).toContain('&lt;img')
    })

    it('eine gültige Formel daneben rendert weiter', () => {
        const html = renderMarkdown('$x^2$ und $\\gibtsnicht$')
        expect(html).toContain('class="katex"')
        expect(html).toContain('formel-fehler')
    })
})

describe('renderInlineMath — die eigene Nachricht im Chat (0.38)', () => {
    it('rendert selbst getipptes TeX und eingefügte Formeln', () => {
        expect(hasKatex(renderInlineMath('Ist $x^2$ gerade?'))).toBe(true)
        expect(hasKatex(renderInlineMath('Ist \\(\\frac{1}{2x}\\) definiert?'))).toBe(true)
    })

    it('lässt Dollar als Währung Text', () => {
        expect(renderInlineMath('Das kostet 5 $ und 10 $.')).toBe('Das kostet 5 $ und 10 $.')
        expect(renderInlineMath('zwischen $5 und $10')).toBe('zwischen $5 und $10')
    })

    it('behält Zeilenumbrüche (die Blase setzt whitespace-pre-wrap)', () => {
        expect(renderInlineMath('Zeile 1\nZeile 2 mit $a$')).toMatch(/^Zeile 1\nZeile 2 mit /)
    })

    it('rendert eine abgesetzte Formel über mehrere Zeilen', () => {
        expect(renderInlineMath('$$\na+b\n$$')).toContain('katex-display')
    })
})

describe('formelVorschau — Vorschau im Formel-Dialog', () => {
    it('liefert HTML für eine gültige Formel', () => {
        const v = formelVorschau('\\frac{1}{2}')
        expect(v.fehler).toBeNull()
        expect(hasKatex(v.html)).toBe(true)
    })

    it('liefert die Meldung für eine Formel, die KaTeX nicht kennt', () => {
        const v = formelVorschau('\\placeholder{}')
        expect(v.html).toBeNull()
        expect(v.fehler).toMatch(/placeholder/)
    })
})

describe('renderMarkdown — rohes HTML wie im Export (0.39, wieImExport)', () => {
    const quelle = 'a<br/>b H<sub>2</sub>O x<SUP>2</SUP> <u>unter</u>\n\n| A |\n|---|\n| x<br>y |'

    it('lässt nur br, sub und sup wirken; andere Tags fallen weg, ihr Text bleibt', () => {
        const html = renderMarkdown(quelle, { wieImExport: true })
        expect(html).toContain('a<br>b')
        expect(html).toContain('H<sub>2</sub>O')
        expect(html).toContain('x<sup>2</sup>')
        expect(html).toContain('x<br>y')
        expect(html).not.toContain('<u>')
        expect(html).toContain('unter')
    })

    it('lässt Tags im Code als Text stehen', () => {
        expect(renderMarkdown('`<u>x</u>`', { wieImExport: true })).toContain('&lt;u&gt;')
    })

    it('ändert im Chat nichts', () => {
        expect(renderMarkdown(quelle)).toContain('<u>unter</u>')
    })
})

describe('Bild-Platzhalter im Chat (28.11.2026)', () => {
    it('lässt erfundene Quellen weg, echte bleiben', async () => {
        const { renderMarkdown } = await import('./markdown.js')
        const text = 'Hier:\n\n![Skizze](bild)\n\n![B](bild.png) ![E](https://example.org/a.png) ![I](/api/images/1)'
        const chat = renderMarkdown(text, { ohneBildPlatzhalter: true })
        expect(chat).not.toContain('src="bild')
        // Fremde Adressen lädt der Chat nicht (Schritt 10, `fremde_quellen.js`) — ein Link statt Bild.
        expect(chat).not.toContain('src="https://example.org/a.png"')
        expect(chat).toContain('Externes Bild — nicht geladen: E')
        expect(chat).toContain('src="/api/images/1"')
        expect(renderMarkdown(text)).toContain('src="bild"')     // außerhalb des Chats unverändert
    })
})

describe("renderMarkdown: fest umbrochene Bausteine (BU-Durchgang 05.12.2026)", () => {
    const text = "Die Schülerinnen und Schüler entwickeln\ntragfähige Grundvorstellungen.\n\nZweiter Absatz."
    it("ohne Schalter wird ein Zeilenumbruch zu <br> (Chat)", () => {
        expect(renderMarkdown(text)).toContain("<br")
    })
    it("mit `festUmbrochen` bleibt der Satz zusammen, die Leerzeile trennt Absätze", () => {
        const html = renderMarkdown(text, { festUmbrochen: true })
        expect(html).not.toContain("<br")
        expect(html.match(/<p>/g)).toHaveLength(2)
    })
})
