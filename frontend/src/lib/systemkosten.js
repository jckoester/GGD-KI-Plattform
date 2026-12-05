/**
 * Die Zeile „System" unter `/budget` und `/statistics/costs` (0.12, AP3).
 *
 * Was die Plattform für sich selbst verbraucht: Aufgabenerkennung und Assistenten-Vorschlag
 * im Schüler-Chat, Einbettungen für Suche und Import. Keinem Nutzerbudget angerechnet und
 * deshalb neben den Zahlen der Personen; im Haushaltsansatz ein eigener Posten (seit 0.86).
 */
import { betrag } from "./kostendiagramm.js";

export const SYSTEM_BESCHREIBUNG = "Aufgabenerkennung, Assistenten-Vorschlag, Einbettungen";

/** „0,0012 € in 1.234 Anfragen" — oder „keine Anfragen". */
export function systemText(eur, anfragen) {
    if (!anfragen) return "keine Anfragen";
    const wort = anfragen === 1 ? "Anfrage" : "Anfragen";
    return `${betrag(eur, "€")} in ${anfragen.toLocaleString("de-DE")} ${wort}`;
}
