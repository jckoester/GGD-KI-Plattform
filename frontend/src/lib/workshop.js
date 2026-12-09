/** Reine Helfer für die Material-Werkstatt (Phase 19). */

/**
 * Leitet einen Dokumenttitel aus Markdown ab: erste Überschrift, sonst erste nicht-leere
 * Zeile (ohne Markup-Rauschen), sonst „Arbeitsblatt". Auf 80 Zeichen gekürzt.
 */
export function deriveDocTitle(markdown) {
    const lines = (markdown || '').split('\n');
    const heading = lines.find((l) => /^#{1,6}\s+/.test(l));
    if (heading) {
        return kuerzen(klartext(heading.replace(/^#{1,6}\s+/, ''))) || 'Arbeitsblatt';
    }
    const first = lines.find((l) => l.trim());
    if (!first) return 'Arbeitsblatt';
    // Führendes Listen-/Zitat-Markup entfernen für einen sauberen Titel.
    return kuerzen(klartext(first.replace(/^\s*([-*+>]|\d+\.)\s+/, ''))) || 'Arbeitsblatt';
}

/** Auf 80 Zeichen, am Wortende: „… weil s“ wird „… weil …“ (09.12.2026). */
function kuerzen(text, max = 80) {
    if (text.length <= max) return text;
    const schnitt = text.slice(0, max - 1);
    const leer = schnitt.lastIndexOf(' ');
    return `${(leer > max / 2 ? schnitt.slice(0, leer) : schnitt).replace(/[\s,;:–-]+$/, '')}…`;
}

/** Eine Formel als Klartext: `\frac{3}{4}\mathrm{l}` → „3/4 l“, `\ce{CuO}` → „CuO“. */
function formelText(tex) {
    let t = tex;
    for (let i = 0; i < 5 && /\\frac\{/.test(t); i++) {
        t = t.replace(/\\frac\{([^{}]*)\}\{([^{}]*)\}/g, '$1/$2');
    }
    return t
        .replace(/\\(?:mathrm|text|textrm|ce|mathbf|operatorname)\{([^{}]*)\}/g, ' $1')
        .replace(/\\(?:cdot|times)/g, '·')
        .replace(/\\[,;:! ]/g, ' ')
        .replace(/\\[a-zA-Z]+/g, '')
        .replace(/[{}^_]/g, '')
        .replace(/\s+/g, ' ')
        .replace(/(\S)\s+(\/)/g, '$1$2')
        .trim();
}

/**
 * Was im Titel steht, ohne Auszeichnung: Formeln (`$…$`, `\(…\)`) als Klartext, kein `**`, `__`,
 * `` ` ``. Bis 09.12.2026 stand im Titel einer aus dem Chat gespeicherten Antwort rohes LaTeX
 * („$\frac{3}{4}\mathrm{l}$“) — Fund der Bildschirmfotos.
 */
function klartext(zeile) {
    return zeile
        .replace(/\$\$([^$]+)\$\$|\$([^$]+)\$|\\\(([\s\S]+?)\\\)/g, (_, a, b, c) => formelText(a ?? b ?? c))
        .replace(/\*\*|__|`/g, '')
        .replace(/\s+/g, ' ')
        .trim();
}

/**
 * Was die Übernahme einer Antwort mitnimmt — und was nicht.
 *
 * Werkstatt und Bausteinübernahme legen beide ein **Markdown-Dokument** an; sie
 * bekommen `message.content` und sonst nichts. Ein erzeugtes Bild ist kein Text und
 * bleibt deshalb zurück.
 *
 * ⚠️ Der stille Verlust, den das sichtbar macht: Bei einer Bildantwort schreibt das
 * Modell meist einen Satz dazu („Hier ist dein Bild:"). Der Knopf erschien also,
 * das Dokument bestand aus dieser einen Zeile, und das Bild war weg — ohne dass
 * irgendwo stand, dass es so gemeint war.
 *
 * Der Knopf bleibt trotzdem: Eine ausführliche Erklärung mit illustrierendem Bild
 * ist ein berechtigter Fall, und „Bildunterschrift" von „Erklärung" zu
 * unterscheiden hieße raten (eine Längenschwelle wäre genau das).
 *
 * @param {{images?: Array}|null} message
 * @returns {string|null} Zusatz für den Tooltip, oder `null`
 */
export function nurTextHinweis(message) {
    if (!message?.images?.length) return null;
    return (
        "Übernimmt nur den Text dieser Antwort. Das Bild speicherst du mit dem " +
        "Knopf am Bild."
    );
}
