/**
 * Persönliche Verbrauchsstatistik im Profil (Päckchen AI, E29) — Rechnung ohne Oberfläche.
 *
 * Grundlage: `GET /budget/me/statistik`, nur die eigenen Chats. Beträge kommen in USD und
 * werden hier in Einheiten umgerechnet, mit demselben Kurs wie das Budget daneben.
 */
import { ausUsd, text as einheitenText } from "./einheiten.js";

/** „30.11.“ aus „2026-11-30“. */
function tagMonat(iso) {
    const [, m, t] = String(iso).split("-");
    return t && m ? `${t}.${m}.` : String(iso);
}

/**
 * Die Wochenbalken: Höhe relativ zur stärksten Woche, Beschriftung mit Montag.
 *
 * @returns {{ montag: string, beschriftung: string, einheiten: number, text: string,
 *   nachrichten: number, anteil: number }[]}
 */
export function wochenBalken(wochen, kurs, faktor) {
    const zeilen = (wochen ?? []).map((w) => ({
        montag: w.montag,
        beschriftung: tagMonat(w.montag),
        einheiten: ausUsd(w.verbrauch_usd, kurs, faktor) ?? 0,
        nachrichten: w.nachrichten ?? 0,
    }));
    const max = Math.max(0, ...zeilen.map((z) => z.einheiten));
    return zeilen.map((z) => ({
        ...z,
        text: einheitenText(z.einheiten),
        anteil: max > 0 ? z.einheiten / max : 0,
    }));
}

/**
 * Tabelle je Modell oder Assistent. `null` als Name heißt beim Assistenten „ohne Assistent“.
 *
 * @param {"modell"|"assistent"} schluessel
 */
export function tabelle(zeilen, schluessel, kurs, faktor) {
    return (zeilen ?? []).map((z) => ({
        name: z[schluessel] ?? (schluessel === "assistent" ? "Ohne Assistent" : "Unbekannt"),
        text: einheitenText(ausUsd(z.verbrauch_usd, kurs, faktor)) ?? "–",
        nachrichten: z.nachrichten ?? 0,
    }));
}

/**
 * Die Summe des Schuljahres: der größere Wert aus Proxy (kennt auch Gelöschtes) und Chats.
 * Der Proxy kann weniger kennen, wenn sein Zähler erst nach Schuljahresbeginn zurückgesetzt
 * wurde (später erster Montagslauf) — dann wäre seine Zahl eine falsche Auskunft.
 *
 * @returns {{ summe: string|null, geloescht: string|null } | null}
 */
export function schuljahrTexte(s, kurs, faktor) {
    if (!s) return null;
    const werte = [s.verbrauch_usd, s.in_chats_usd].filter((x) => typeof x === "number");
    const usd = werte.length ? Math.max(...werte) : null;
    const summe = einheitenText(ausUsd(usd, kurs, faktor));
    const weg = s.nicht_mehr_in_chats_usd > 0
        ? einheitenText(ausUsd(s.nicht_mehr_in_chats_usd, kurs, faktor))
        : null;
    return {
        summe: summe ? `In diesem Schuljahr hast du ${summe} verbraucht.` : null,
        geloescht: weg ? `Davon ${weg} in Chats, die nicht mehr da sind.` : null,
    };
}
