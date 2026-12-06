// Formeln der Produktseite (Päckchen BL) mit KaTeX — von dieser Seite ausgeliefert, nicht von
// einem CDN (der Vorbau kopiert KaTeX aus frontend/node_modules, dieselbe Fassung wie die App).
//
// `pymdownx.arithmatex` (generic) setzt jede Formel als `<span class="arithmatex">\(…\)</span>`
// bzw. `<div class="arithmatex">\[…\]</div>`. Gerendert wird nur dort — anderer Text mit `$`
// bleibt unberührt. `document$` ist das Signal des Themes für jeden Seitenwechsel
// (`navigation.instant` lädt Seiten ohne Neuladen).
document$.subscribe(function () {
  document.querySelectorAll('.arithmatex').forEach(function (el) {
    var text = el.textContent.trim()
    var block = text.startsWith('\\[')
    var tex = text.replace(/^\\[([]/, '').replace(/\\[)\]]$/, '')
    katex.render(tex, el, { displayMode: block, throwOnError: false })
  })
})
