import adapter from '@sveltejs/adapter-node'

export default {
  kit: {
    adapter: adapter(),
    // Neue Version erkennen (Päckchen BU, Schritt 3): alle fünf Minuten `/_app/version.json`
    // abfragen; Anzeige und stilles Neuladen in `lib/components/NeueVersionHinweis.svelte`.
    // Muss zu `PRUEF_ABSTAND_MS` in `lib/neue_version.js` passen (Wächter).
    version: { pollInterval: 300000 },
    // Inhaltsrichtlinie (BX Teil 1). SvelteKit schickt sie als Antwortkopf des HTML-Dokuments
    // und setzt für sein Startskript je Antwort den Hash ein; nginx setzt keine eigene CSP mehr
    // (sonst gälten zwei Köpfe nebeneinander). Stile bleiben erlaubt: Svelte setzt 89
    // `style`-Attribute zur Laufzeit (Entscheidung F1).
    csp: {
      mode: 'hash',
      directives: {
        'default-src': ['self'],
        'script-src': ['self'],
        'style-src': ['self', 'unsafe-inline'],
        'img-src': ['self', 'data:', 'blob:'],
        'font-src': ['self', 'data:'],
        'connect-src': ['self'],
        'frame-ancestors': ['none'],
        'base-uri': ['self'],
        'object-src': ['none'],
        'form-action': ['self'],
      },
    },
  },
}
