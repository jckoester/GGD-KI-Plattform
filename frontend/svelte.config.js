import adapter from '@sveltejs/adapter-node'

export default {
  kit: {
    adapter: adapter(),
    // Neue Version erkennen (Päckchen BU, Schritt 3): alle fünf Minuten `/_app/version.json`
    // abfragen; Anzeige und stilles Neuladen in `lib/components/NeueVersionHinweis.svelte`.
    // Muss zu `PRUEF_ABSTAND_MS` in `lib/neue_version.js` passen (Wächter).
    version: { pollInterval: 300000 },
  },
}
