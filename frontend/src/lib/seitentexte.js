/**
 * Seitentexte der Schule (`/settings/texts`): Schlüssel, Namen und Gruppen.
 *
 * Jede Gruppe ist ein Eintrag der Seitenleiste; eine Gruppe mit mehreren Texten bekommt auf der Seite
 * Reiter (Durchgang BU, 05.12.2026). Die Seite liest den Text aus `?tab=`.
 */

export const SEITENTEXTE = {
    impressum: "Impressum",
    datenschutz: "Datenschutzerklärung",
    regeln: "Nutzungsregeln",
    hilfe: "Hilfe",
    einrichtung_hinweis: "Einrichtung (Lehrkräfte)",
    einrichtung_hinweis_schueler: "Einrichtung (Schüler:innen)",
    zugang_abgeschaltet: "Zugang nach Widerspruch",
    nutzungsvereinbarung_mcp: "Nutzungsvereinbarung KI-Programme",
};

export const TEXTGRUPPEN = [
    { id: "impressum", titel: "Impressum", schluessel: ["impressum"] },
    { id: "datenschutz", titel: "Datenschutz", schluessel: ["datenschutz"] },
    { id: "regeln", titel: "Nutzungsregeln", schluessel: ["regeln"] },
    {
        id: "hinweise",
        titel: "Hinweise",
        schluessel: ["hilfe", "einrichtung_hinweis", "einrichtung_hinweis_schueler", "zugang_abgeschaltet"],
    },
    { id: "nutzungsvereinbarung", titel: "Nutzungsvereinbarung", schluessel: ["nutzungsvereinbarung_mcp"] },
];

/** Gültiger Schlüssel aus `?tab=`, sonst das Impressum. */
export function textAusTab(tab) {
    return typeof tab === "string" && Object.hasOwn(SEITENTEXTE, tab) ? tab : "impressum";
}

/** Die Gruppe, zu der ein Text gehört. */
export function gruppeVon(schluessel) {
    return TEXTGRUPPEN.find((g) => g.schluessel.includes(schluessel)) ?? TEXTGRUPPEN[0];
}
