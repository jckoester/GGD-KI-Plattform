// Marke „über KI-Programm geändert“ an Stunden und Einheiten (0.75, Päckchen BC, F3): gesetzt vom
// MCP-Server (`app/mcp/planung_schreiben.py`), entfernt, sobald die Lehrkraft die Stunde speichert.

/** Text des Hinweises im Stundenentwurf. */
export function geaendertText(marke) {
  if (!marke) return ''
  const am = marke.am ? new Date(marke.am) : null
  const wann = am && !Number.isNaN(am.getTime())
    ? ` am ${am.toLocaleDateString('de-DE')} um ${am.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })}`
    : ''
  return `Geändert über ${marke.programm || 'ein KI-Programm'}${wann}. Der Hinweis verschwindet, sobald du hier etwas `
    + 'änderst; den Stand davor findest du im Verlauf des Planers.'
}
