# Frontend-Konventionen

## Svelte 5

Das Projekt verwendet **Svelte 5** mit der Runes-API. Svelte-4-Syntax ist
veraltet und darf in neuem Code nicht mehr verwendet werden.

### Verwenden

```svelte
<script>
  // Props
  let { value, onChange } = $props()

  // Reaktiver Zustand
  let count = $state(0)

  // Berechneter Wert
  let doubled = $derived(count * 2)

  // Seiteneffekt (reagiert auf Abhängigkeiten)
  $effect(() => {
    document.title = `Zähler: ${count}`
  })
</script>

<!-- Event-Handler -->
<button onclick={() => count++}>+</button>

<!-- Slots in Layouts: -->
{@render children()}
```

### Nicht mehr verwenden

```svelte
<!-- ❌ Svelte 4 — nicht in neuem Code -->
export let value          → let { value } = $props()
let x = $state(...)       → korrekt
$: doubled = x * 2        → let doubled = $derived(x * 2)
on:click={fn}             → onclick={fn}
<slot />                  → {@render children()}
```

## Seitenrahmen: `PageBody`

Jede Seite unter `(app)` und seit 0.48 auch unter `(admin)` bekommt ihren Rahmen von
`$lib/components/PageBody.svelte`. Es gibt **zwei Breiten und keine weiteren** (festgelegt 0.48,
Päckchen N; vorher waren es neun):

```svelte
<PageBody breit>   <!-- max-w-7xl: Tabellen, Listen, Kachelraster (Vorbild /knowledge/all) -->
<PageBody>         <!-- max-w-4xl: Formulare, Detail, Einstellungen, Hilfe (Vorbild /knowledge/[id]) -->
```

Beide sind zentriert. Auch „breit“ hat eine Grenze, weil eine Tabellenzeile über einen 27-Zoll-Schirm
nicht mehr zu lesen ist.

⚠️ **Der Scroll-Rahmen ist Pflicht.** Beide Layouts geben `<main>` ein `flex-1 overflow-hidden`; eine
Seite ohne `h-full overflow-y-auto` wird unten **abgeschnitten**, statt zu scrollen. Der Fehler
sieht nicht kaputt aus — er fällt erst auf, wenn der Inhalt lang wird, und ist mehrfach passiert. In
der Komponente kann er einer Seite nicht mehr unterlaufen. Bis 0.47 scrollte im Admin-Bereich das
Layout selbst; deshalb brachte dort jede Seite ihren eigenen Rahmen mit.

**Ausnahmen — Seiten mit eigener Struktur.** Chat, Graph, Suche, Curriculum-Ansicht und -Editor,
Planer, Stundenentwurf, die Assistenten- und Sammlungs-Editoren, „Assistenten verwalten“, Startseite
und Login verwalten ihren Scrollbereich selbst. Wo sie einen zentrierten Rahmen haben, nimmt er eine
der zwei Breiten.

**Hilfe und Infoseiten** haben eigene Layouts (Inhaltsverzeichnis bzw. außerhalb der App) und deshalb
eigene Rahmen. Der Rahmen ist schmal; die Textspalte darin bleibt mit `max-w-prose` auf Lesebreite.

Der Wächter `src/lib/seitenbreiten.test.js` findet jeden zentrierten Seitenrahmen außerhalb dieser
Regeln.

## Ansprache: „Mein…“ und „du“

Die Oberfläche duzt (siehe CLAUDE.md, „Anrede: du“). Für Namen gilt eine Ausnahme
(entschieden 04.12.2026, Profilseite aufräumen):

- **Namen von Orten und Überschriften** sprechen aus Sicht der Person: „Meine Bausteine“,
  „Meine Fächer“, „Meine Daten“, „Mein Verbrauch“, „Alle meine Inhalte löschen“. So heißt
  der Ort überall gleich, ob im Menü, in der Überschrift oder in der Hilfe („unter **Meine
  Daten**“).
- **Fließtext, Beschriftungen und Meldungen** sprechen die Person an: „Deine Kennung: …“,
  „Welche deiner Fächer …“, „Deine Inhalte wurden gelöscht.“

Nicht mischen: Eine Überschrift „Deine Daten“ auf der Seite „Meine Daten“ liest sich wie
ein zweiter Ort. Eine Überschrift, die ein ganzer Satz ist („Deine Daten ansehen,
herunterladen, löschen“ in der Hilfe), ist Fließtext und bleibt beim „du“.

## CSS: Semantische Farb-Tokens

`frontend/src/routes/layout.css` definiert zwei Abstraktionsebenen:

1. **Rohe Palette** (`--color-base-100`, `--color-blue-600`, …) — das konkrete
   Farbschema (aktuell: fexoki). Wird ausgetauscht, wenn das Schema wechselt.
2. **Semantische Tokens** (`--color-light-tx`, `--color-dark-bg`, …) — abstrahieren
   Bedeutung von konkreten Farben.

**Regel: Komponenten verwenden ausschließlich semantische Tokens.**

| Verwendung | Light-Klasse | Dark-Klasse |
|-----------|-------------|------------|
| Seitenhintergrund | `bg-light-bg` | `dark:bg-dark-bg` |
| Erhöhter Hintergrund | `bg-light-bg-2` | `dark:bg-dark-bg-2` |
| Primärer Text | `text-light-tx` | `dark:text-dark-tx` |
| Sekundärer Text | `text-light-tx-2` | `dark:text-dark-tx-2` |
| Blasser Text (Platzhalter, Nebenangaben; ≈ 3:1) | `text-light-tx-3` | `dark:text-dark-tx-3` |
| Rahmen / UI-Elemente | `border-light-ui-3` | `dark:border-dark-ui-3` |
| Primärfarbe (Buttons) | `bg-primary` | `dark:bg-primary-dark` |
| Schrift auf gefüllter Fläche Primär/Rot | `text-on-fill` (weiß) | (gleich, ohne `dark:`; wird schwarz) |
| Schrift auf frei gewählter Farbe (`style`) | `text-on-color` | (gleich, bleibt weiß) |
| Links / Akzent | `text-light-bl` | `dark:text-dark-bl` |
| Fehler | `text-light-re` | `dark:text-dark-re` |
| Gefüllte rote Fläche (Löschen-Knopf, Warnbalken) | `bg-light-re` | `dark:bg-dark-re-fill` |

Im Dunkelmodus sind gefüllte Flächen **hell mit dunkler Schrift** (seit 0.84, Päckchen BU, wie
Material Design): `primary-dark` ist blue-300, `dark-re-fill` red-300, und `text-on-fill` wird im
Dunkelmodus schwarz (`--fill-schrift` in `:root`/`.dark`). Schrift darauf 6,3–6,8:1, Fläche gegen den
Seitengrund ebenso. Vorher stand Weiß auf blue-400/red-400 (3,93 bzw. 4,33:1). Folgen:

- `text-on-fill` nur auf `bg-primary dark:bg-primary-dark` oder `bg-light-re dark:bg-dark-re-fill` —
  nie ohne eigene Fläche im Dunkelmodus (Schwarz auf blue-600: 2,93:1).
- Auf einer frei gewählten Farbe per `style` (Fachfarbe, Priorität) steht `text-on-color`, in beiden
  Modi weiß.
- Hover: `hover:bg-primary/90 dark:hover:bg-primary-dark/90`; `hover:bg-primary-dark` ohne `dark:` gibt es
  nicht (im hellen Modus Weiß auf blue-300).
- `text-primary-dark` gibt es nicht: Schrift in Primärfarbe ist `dark:text-dark-bl`.

Die Kontraste rechnet `lib/farbregeln.test.js` aus `layout.css` nach.

### Auswahlfelder und sekundäre Knöpfe (seit 0.84)

Zwei Klassen in `routes/layout.css` (Ebene `components`) statt Handgestaltung an jeder Stelle:

- **`auswahl`** für jedes `<select>`: Rahmen `ui-3`, Fläche `bg`, Schrift `tx`, Fokusring, `disabled`.
  Größe, Innenabstand und Breite setzt die Stelle (`px-3 py-2 text-sm w-full`). Den Platz für den Pfeil
  von `@tailwindcss/forms` hält eine Regel außerhalb der Ebenen frei (`select.auswahl`), damit ein `px-2`
  ihn nicht wegnimmt — so stand der Pfeil bis 0.83 im Text.
- **`knopf-zweit`** für sekundäre Knöpfe (Rahmen, keine Fläche): Rahmen `ui-4` (hell base-500, dunkel
  base-600; dunkel 3,75:1 gegen den Grund, `ui-3` nur 1,8:1), Schrift `tx`. Rundung, Abstand und Hover
  setzt die Stelle; eine eigene Schriftfarbe dort (rot für Löschen) geht vor.

**Kästchen und Optionsfelder** (`checkbox`, `radio`) brauchen keine Klasse: Eine Regel in `@layer base`
gibt ihnen Rahmen `ui-4`, Fläche `light-karte` bzw. dunkel `bg-2` und angehakt die Primärfarbe.
`@tailwindcss/forms` malte sie sonst auch im Dunkelmodus weiß.

**Grundschrift:** `html` trägt `tx`, `html.dark` `dark-tx`. Text ohne eigene Farbe (auch Ausklapp-Pfeile
von `<summary>`) ist damit im Dunkelmodus nicht mehr schwarz.

`ui-3` bleibt der Rahmen von Karten, Feldern und Trennlinien. Wächter: `lib/bedienelemente.test.js`
(erkennt sekundäre Knöpfe an Rahmen `ui-3` mit kleinem Innenabstand; Karten mit `p-3` und mehr nicht).

```svelte
<!-- ✅ Richtig -->
<p class="text-light-tx dark:text-dark-tx">...</p>

<!-- ❌ Falsch — Palette direkt oder Tailwind-Standardfarben -->
<p class="text-gray-900 dark:text-gray-100">...</p>
<p class="text-base-content">...</p>
```

### Karten, Bilder, Überschriften (seit 0.84)

- **Weiße Karte** im Hellmodus: `bg-light-karte` (weiß, heller als `light-bg`), dazu `dark:bg-dark-bg`
  oder `dark:bg-dark-bg-2`. **Grund unter Bildern und Zeichnungen**, in beiden Modi weiß: `bg-bild-grund`.
- **Erfolg, Fehler, Warnung als Fläche:** `bg-light-gr-bg dark:bg-dark-gr-bg` usw.; Rahmen in der Akzentfarbe
  mit Deckkraft (`border-light-re/30 dark:border-dark-re/40`) oder `-2`.
- **Primärfarbe** nie ohne Dunkel-Gegenstück: `focus:ring-primary dark:focus:ring-primary-dark`, als Schrift
  `text-light-bl dark:text-dark-bl`.
- **Seitenüberschrift** (`h1`): `text-2xl font-semibold`; Ausnahmen Kopfzeile und Willkommen.
- Erlaubt bleiben `black/NN` und `white/NN` mit Deckkraft (Abdunklung hinter Dialogen, Schimmer auf Flächen).

Wächter: `lib/einheitliche_oberflaeche.test.js` (rohe Palettenfarben, Primärfarbe ohne `dark:`, `h1`).

## Routing

Alle Route-Pfade sind **englisch**, Kleinschreibung, Bindestriche statt Unterstriche.

```
(app)/          → normale Nutzerrouten (Auth-Guard im Layout)
(admin)/        → Admin-only-Routen (zusätzliche Rollen-Prüfung)
info/[key]/     → statische Texte (impressum, datenschutz, regeln)
```

Die vollständige Routen-Tabelle steht in `CLAUDE.md`.

### Zurück

Ein Zurück ist **`ZurueckLink`**, ein Link mit festem Ziel (festgelegt 0.48, Päckchen N). Es gibt
kein `history.back()` in Seiten; der Wächter dafür steht in `zurueck.test.js`. Dabei gilt:

- **Seiten mit eigenem Eintrag in der Seitenleiste** (`/settings`, `/operations`, `/budget`,
  `/flags`, `/statistics`, `/history`) haben **kein** Zurück. Navigiert wird über die Seitenleiste.
- **Seiten aus dem Nutzermenü** (`/profile`, `/teaching`) haben „Schließen“ (`schliessen`), das
  auf die Startseite führt.
- **Unterseiten** führen auf ihre Oberseite und nennen sie (`label="Einstellungen"`); die Bereiche
  der Bibliothek führen auf `/knowledge`.
- **Seiten mit `?back=`** setzen `href={rueckwegAus(…) ?? <Oberseite>}`.
- **`echt`** nur dort, wo man von Seite zu Seite derselben Art geht (Baustein zu Baustein). Der
  Klick geht dann per `history.back()`, sofern die vorige Seite genau das Ziel des Links ist
  (`istVorigeSeite` in `lib/rueckweg.js`, seit 0.84); sonst gilt der Link. Vorher genügte irgendeine
  Seite der Plattform — nach Baustein → Graphansicht → „Zurück zum Knoten“ führte „Zurück“ so wieder
  in den Graphen.

### Pfade der Verwaltung

Die Route-Gruppe `(admin)` bündelt die Admin-Seiten im Code: eigenes Layout, eigene Seitenleiste,
Rollenprüfung. In der Adresse taucht sie nicht auf. Für die Pfade gilt (festgelegt 18.11.2026, Päckchen N):

| Art der Seite | Pfad | Beispiele |
|---|---|---|
| Verwaltung einer Funktion, die alle nutzen | `/<funktion>/manage` | `/assistants/manage`, `/feedback/manage` |
| Was nur Admins kennen | flach auf der Wurzel | `/budget`, `/flags`, `/statistics/…`, `/settings/…`, `/operations/…` |

Ein eigener Bereich `/admin/…` ist bewusst verworfen. Er brächte Ordnung in der Adresse, aber keinen
Nutzen auf der Seite, und verlangte bei jedem Umzug Links, Doku, Weiterleitungen und neue Lesezeichen.

### Rückweg `?back=`

Eine Seite, die den Weg zurück aus der Adresse übernimmt, liest `back` **nur** über
`rueckwegAus($page.url.searchParams)` aus `$lib/rueckweg.js` und setzt ihren Rückfall mit `??`.
Der Wert stammt von wem auch immer den Link gebaut hat. Ungeprüft im `href` war
`?back=javascript:…` ausführbar, und `//fremde.seite` war eine offene Weiterleitung (behoben 0.47.1).
Durchgelassen werden nur Pfade der Plattform. Der Wächter in `rueckweg.test.js` findet jedes
ungeprüfte `searchParams.get('back')`. `lokalesZiel` (Rücksprung nach dem Login) folgt derselben
Regel.

Umgekehrt: Wer **auf** einen Baustein verlinkt, nimmt den Rückweg mit. Dafür gibt es
`bausteinPfad(id, $page.url)`, allgemein `mitRueckweg(pfad, $page.url)`; beide hängen Pfad und
Query der aktuellen Seite an (seit 0.48). Ein Wächter in `rueckweg.test.js` findet Links der Form
`/knowledge/{id}` ohne Rückweg. Die wenigen Ausnahmen stehen dort mit Grund.

Neue Routen brauchen eine `+page.js` (oder `+page.server.js`) mit mindestens:
```js
export function load() {
  return { title: 'Seitentitel' }
}
```

## API-Calls (`frontend/src/lib/api.js`)

Alle Backend-Anfragen laufen über `api.js`. Kein direktes `fetch` in Komponenten.

```js
// Alle Calls gehen gegen /api (Vite-Dev-Proxy / nginx in Produktion)
const BASE = '/api'

// Fehlerbehandlung
class ApiError extends Error {
  constructor(status, detail) { ... }
}

// credentials: 'include' immer setzen — JWT als HttpOnly-Cookie
const res = await fetch(`${BASE}/endpoint`, {
  credentials: 'include',
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(payload),
})
```

## SSE-Streaming (`streamChat` in api.js)

`streamChat()` ist ein **async generator** — er liefert Event-Objekte:

```js
for await (const event of streamChat(messages, conversationId, modelId)) {
  if (event.type === 'start')  { /* conversationId aus Header */ }
  if (event.type === 'token')  { /* Token anhängen */ }
  if (event.type === 'title')  { /* Gesprächstitel aktualisieren */ }
  if (event.type === 'cost')   { /* Kosten anzeigen */ }
}
```

Die zugehörigen SSE-Events und ihr Format sind in
[chat-streaming.md](chat-streaming.md) dokumentiert.

## Rich-Rendering im Markdown (KaTeX, Mermaid/Pele)

Ein **zentraler** Renderer `frontend/src/lib/markdown.js` (`renderMarkdown`) speist Chat
(`MessageBubble`), Bibliothek (`/knowledge/[id]`), Curriculum-Tabelle und Hilfeseiten —
eine Erweiterung dort wirkt überall. Pipeline: `marked` → `DOMPurify.sanitize`
(+ highlight.js für Codeblöcke).

### Mathematik & Chemie (KaTeX, synchron)

- KaTeX als **marked-Extension** (Tokenizer) — respektiert den Code-Kontext, d. h. Formeln
  in Inline-Code/`` ``` ``-Blöcken bleiben Quelltext. Delimiter: `\(…\)`/`\[…\]` und `$…$`/`$$…$$`.
  Eine Formel, die KaTeX nicht versteht (`ParseError`), bricht das Rendering nicht, sondern
  wird zur Fehleranzeige (seit 0.30): abgesetzt „Formel nicht darstellbar“ mit der Quelle in
  einem zugeklappten `<details class="formel-fehler">`, im Fließtext die Quelle als
  `<code class="formel-fehler">` mit der Meldung im `title`. Unvollständige Formeln beim
  Streamen erreichen KaTeX gar nicht — die Tokenizer greifen erst beim schließenden Delimiter.
  `renderInlineMath` (Titel) bleibt bei `throwOnError: false`.
- **Chemie:** `import 'katex/contrib/mhchem'` registriert `\ce{}`/`\pu{}` (Reaktionsgleichungen).
- **Sicherheit — „protect-and-reinsert":** Die von KaTeX **erzeugte** Ausgabe ist
  vertrauenswürdig (KaTeX parst TeX, schleust kein HTML durch; `trust:false`-Default) und soll
  die strikte Markdown-Sanitisierung nicht aufweichen. Formeln werden vor `marked`+DOMPurify
  durch einen Platzhalter ersetzt und erst **nach** der Sanitisierung wieder eingesetzt —
  DOMPurify bleibt strikt fürs Markdown und zerschießt die KaTeX-Inline-Styles nicht.

### Formeln eingeben (MathLive, seit 0.38)

- **Eigene Nachrichten** zeigen Formeln gesetzt: `MessageBubble` rendert den Text der
  Nutzer:in mit `renderInlineMath` (Formeln über KaTeX, alles andere escapet, kein Markdown).
  Begrenzer und Währungsschutz wie bei den Antworten.
- **Formel-Dialog** (`FormelDialog.svelte`, Σ-Knopf neben dem Eingabefeld): MathLive
  (`<math-field>`) liefert LaTeX; die Nachricht bleibt Text. Die Logik liegt testbar außerhalb
  der Komponente:
  - `formel.js`: `formelAmCursor` (welche Formel steht am Cursor — gleiche Begrenzer wie
    `markdown.js`), `formelEinsetzen` (setzt `\(…\)` bzw. `\[…\]`, ersetzt oder entfernt),
    `bereinigeLatex` (Platzhalter raus, MathLive-Befehle ohne KaTeX-Gegenstück ersetzen).
  - `formel_editor.js`: `mathliveLaden` (einmal, per `import('mathlive')` — eigener Chunk,
    rund 230 KB gzip, erst beim ersten Öffnen), `einstellen`, `feldEinrichten`,
    `tottasteAbfangen`.
- **Ausgabe:** `getValue('latex-expanded')` statt `latex` — das löst `\exponentialE`,
  `\imaginaryI`, `\differentialD` auf. Was danach noch fehlt, ersetzt `bereinigeLatex`; die
  Vorschau (`formelVorschau` in `markdown.js`, `throwOnError: true`) zeigt, ob KaTeX die
  Formel setzt, und sperrt sonst „Einfügen“.
- ⚠️ **Keine Anfragen nach außen:** MathLive lädt Schriften und Klänge relativ zum eigenen
  Skript. `einstellen` setzt `fontsDirectory`, `soundsDirectory`, `keypressSound` und
  `plonkSound` auf `null`; die Schriften kommen aus `katex.min.css` (gleiche Namen). Die
  Adressen `esm.run` und `aws-sdk` stehen in MathLive nur in Fehlermeldungen (Compute Engine
  und Sprachausgabe über Amazon werden nie geladen). Ein Test hält die Einstellungen fest.
- ⚠️ **Tottasten (`^` auf deutscher Tastatur) in Chrome:** Chrome meldet `keydown key="Dead"`
  vor der Zusammensetzung. MathLive leitet daraus über den Tastencode ein Zeichen ab
  (`IntlBackslash` ist bei US-Belegung `\`), wechselt in den LaTeX-Modus, und aus `^2` wird
  `\^`. Außerdem liefert `compositionend` das `^` samt Folgezeichen (`"^("`), was MathLive
  falsch auswertet. `tottasteAbfangen` hält das Dead-keydown von MathLive fern und gibt
  mehrteilige Zusammensetzungen Zeichen für Zeichen weiter. Safari ist nicht betroffen.
- Escape schaltet in MathLive in den LaTeX-Modus; `feldEinrichten` nimmt die Belegung heraus,
  damit Escape den Dialog schließt. Das Kontextmenü ist auf Ausschneiden, Kopieren,
  Einfügen und Alles auswählen gekürzt.

### Diagramme (Mermaid-Schreibweise, gerendert mit Pele seit 0.36)

- Das Rendern ist **asynchron** (lazy geladen) und passt nicht in den synchronen `renderMarkdown`. Der
  Code-Renderer erzeugt für ```mermaid daher nur einen **Platzhalter**
  `<div class="mermaid-block">QUELLE</div>`; die Svelte-Action
  `frontend/src/lib/diagrams.js → renderDiagrams` rendert ihn nach dem Mount im DOM.
- **Lazy:** `import('pele/lazy')` (`renderAsync`) → kleine Teile je Diagrammtyp, erst beim ersten
  Diagramm geladen.
- Vorher `mermaidReparieren` (`peleHilfen.js`), danach **`sanitizeSvg`** wie bei den
  Server-Diagrammen (Pele schreibt kein `<foreignObject>`); `links: false`, `images: false`.
  **Farben** über `--pele-*` aus den Tokens (`hljs-theme.css`, hell und `.dark`) — der
  Themawechsel braucht kein neues Rendern. Dateien (SVG-Download) bekommen `festeFarben`. **Debounce
  (250 ms)** gegen Streaming-Flackern (rendert erst, wenn der Inhalt zur Ruhe kommt);
  `data-processed` vor dem `await` gegen Doppel-Render; Fehlerfall → `.mermaid-error` + Quelltext.
- Eingehängt via `use:renderDiagrams` in `MessageBubble` (neben `use:copyButtons`) und
  `knowledge/[id]`.

### Schaltpläne (CircuiTikZ) — bewusst NICHT client-seitig

Elektrische Schaltpläne brauchen eine TeX-Engine (CircuiTikZ); ein Spike + Browser-PoC ergab,
dass es **kein sauberes Browser-npm-Paket mit circuitikz** gibt (`node-tikzjax` kann es, ist
aber reines Node). Entscheidung: **Server-Render in Phase 17** (`node-tikzjax`), gemeinsam mit
dem LaTeX-PDF-Export. Hintergrund: `frontend/scripts/circuit_spike/DECISION.md`.

## Stores (`frontend/src/lib/stores/`)

| Store | Typ | Inhalt |
|-------|-----|--------|
| `user.js` | Svelte writable | `{ pseudonym, roles, grade, display_name, preferences }` |
| `budget.js` | Svelte writable | `{ remaining_eur, max_budget_eur, budget_duration }` |
| `theme.js` | Custom Store | Aktive Theme-Präferenz (`light`/`dark`/`system`) |
| `pageTitle.js` | Svelte writable | Aktueller Seitentitel (für AppHeader) |
| `conversations.js` | Svelte writable | Konversationsliste (History-Sidebar) |

`display_name` im User-Store kommt aus `sessionStorage` — er wird beim
Neuladen der Seite aus `sessionStorage.getItem('display_name')` geladen,
nicht vom Backend.
