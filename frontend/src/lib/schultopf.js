/**
 * Schultopf auf `/budget` (seit 0.86, Päckchen AI Teil B): Reserve und Korrektur von Hand.
 *
 * Die Reserve ist die Startfüllung des Topfs. Vorschlag nach E6: `reserve_wochen`
 * Wochenbeträge je Person — mit dem mittleren Wochenbetrag des Topfs und einer Personenzahl,
 * die sich überschreiben lässt (E25). Gebucht wird ein fester Euro-Betrag.
 */
import { zahl } from "./haushaltsansatz.js";

export const TOPF_NAME = { schueler: "Schüler:innen", lehrkraefte: "Lehrkräfte" };
export const ART_NAME = {
    reserve: "Reserve",
    verfall: "Verfall",
    nachschlag: "Nachschläge",
    korrektur: "Korrekturen",
};

/** Reserve nach der Formel, auf ganze Euro aufgerundet; `null` bei unbrauchbarer Personenzahl. */
export function reserveVorschlag(reserveWochen, schnittEur, personen) {
    const n = zahl(personen);
    if (n === null || n < 0 || !Number.isInteger(n)) return null;
    return Math.ceil(reserveWochen * schnittEur * n);
}

/**
 * Buchung aus den Eingaben oder `{ fehler }`. Reserve nur positiv, Korrektur auch negativ,
 * nie 0; ein Grund mit mindestens drei Zeichen.
 */
export function buchungAus({ topf, art, betrag, grund }) {
    const b = zahl(betrag);
    if (b === null || b === 0) return { fehler: "Betrag in Euro eintragen." };
    if (art === "reserve" && b < 0) return { fehler: "Eine Reserve ist positiv — zum Abziehen eine Korrektur buchen." };
    if (Math.abs(b) > 100000) return { fehler: "Der Betrag ist unplausibel hoch." };
    const g = (grund ?? "").trim();
    if (g.length < 3) return { fehler: "Einen Grund angeben (steht bei der Buchung)." };
    return { buchung: { topf, art, betrag_eur: b, grund: g } };
}
