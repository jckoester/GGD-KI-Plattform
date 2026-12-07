/**
 * Keine fremden Quellen im angezeigten Text (Hilfe-Durchsicht Teil D, Schritt 10; Jan 07.12.2026).
 *
 * **Anlass:** Ein Bild-Assistent (Mistral Small) rief `generate_image` auf und schrieb danach
 * zusätzlich `![Testbild](https://image.pollinations.ai/prompt/…)` in seine Antwort — trotz der
 * Anweisung im Werkzeugergebnis. Der Browser lud die Adresse bei jedem Öffnen des Chats; der
 * Dienst erzeugte jedes Mal ein neues Bild. Damit gingen Bild-Prompt, IP-Adresse und Browser an
 * einen Dritten — vorbei an der Regel, dass nur der LiteLLM-Proxy mit Anbietern spricht.
 *
 * **Die Regel:** Text aus Chat, Bausteinen, Werkstatt und Hilfe lädt nur Eigenes nach. Ein Bild
 * mit fremder Adresse wird ein Link („Externes Bild — nicht geladen“) — erst ein Klick der
 * Person ruft die Adresse auf. Andere Attribute, die von selbst nachladen (`srcset`, `poster`,
 * `background`, SVG-`href`), verlieren eine fremde Adresse ersatzlos. `style` ist ohnehin
 * verboten (`markdown.js`). Zweite Sicherung auf Prod: CSP `img-src 'self' data: blob:`.
 *
 * Als DOMPurify-Haken, nicht nur im Markdown-Renderer: Er greift auch bei rohem HTML im Text
 * (`<img src="https://…">`).
 */

/** Hat die Adresse ein fremdes Ziel? Relativ, `data:`, `blob:` und die eigene Herkunft nicht. */
export function istFremd(adresse) {
    const a = String(adresse ?? '').trim()
    if (!a) return false
    if (/^(?:data|blob):/i.test(a)) return false
    // Absolut mit Schema („https://…“) oder protokollrelativ („//…“).
    if (!/^(?:[a-z][a-z0-9+.-]*:)?\/\//i.test(a)) return false
    if (typeof location !== 'undefined' && location.origin) {
        try {
            return new URL(a, location.href).origin !== location.origin
        } catch {
            return true
        }
    }
    return true
}

/** Attribute, über die ein Element von selbst etwas lädt — außer `src` an Bildern (s. u.). */
const NACHLADEND = ['src', 'srcset', 'poster', 'background', 'href', 'xlink:href', 'data']

let eingerichtet = false

/** Haken an einer DOMPurify-Instanz einrichten (einmal je Instanz). */
export function fremdeQuellenSperren(DOMPurify) {
    // Ohne DOM (Node, SSR) ist DOMPurify nur eine Fabrik ohne Haken — und sanitisiert dort auch nicht.
    if (eingerichtet || typeof DOMPurify?.addHook !== 'function') return
    eingerichtet = true

    DOMPurify.addHook('uponSanitizeElement', (node, data) => {
        if (data.tagName !== 'img') return
        const src = node.getAttribute?.('src')
        if (!istFremd(src) && !istFremd(node.getAttribute?.('srcset')?.split(/\s+/)[0])) return
        const link = node.ownerDocument.createElement('a')
        link.setAttribute('href', src || '#')
        link.setAttribute('target', '_blank')
        link.setAttribute('rel', 'noopener noreferrer')
        link.setAttribute('class', 'bild-extern')
        const alt = (node.getAttribute('alt') || '').trim()
        link.textContent = `Externes Bild — nicht geladen${alt ? `: ${alt}` : ''}`
        node.parentNode?.replaceChild(link, node)
    })

    DOMPurify.addHook('afterSanitizeAttributes', (node) => {
        // Links (<a href>) sind kein Nachladen — sie öffnet erst ein Klick.
        if (node.nodeName?.toLowerCase() === 'a') return
        for (const name of NACHLADEND) {
            if (!node.hasAttribute?.(name)) continue
            const wert = node.getAttribute(name)
            const fremd = name === 'srcset'
                ? wert.split(',').some((teil) => istFremd(teil.trim().split(/\s+/)[0]))
                : istFremd(wert)
            if (fremd) node.removeAttribute(name)
        }
    })
}
