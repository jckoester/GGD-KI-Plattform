/**
 * Anzeige des Audit-Logs (0.28, seit 0.76 `/operations/audit`).
 *
 * Die Nutzdaten sind kleine flache Objekte (`{ grund: "anmeldedaten" }`, `{ teams: [...] }`);
 * sie stehen als eine Zeile „Schlüssel: Wert · …“ in der Tabelle. Gebilde darin werden knapp
 * als „Schlüssel Wert, …“ gezeigt, tiefere als JSON — sie sind selten und sollen die Zeile
 * nicht sprengen.
 */

function wert(v) {
    if (v === null || v === undefined) return "—";
    if (typeof v === "boolean") return v ? "ja" : "nein";
    if (Array.isArray(v)) return v.every((x) => typeof x !== "object" || x === null)
        ? v.join(", ") || "—"
        : JSON.stringify(v);
    if (typeof v === "object") {
        // Verschachtelt nur eine Ebene tief, etwa `geloescht: { auth: 0, … }`.
        const teile = Object.entries(v);
        return teile.every(([, x]) => typeof x !== "object" || x === null)
            ? teile.map(([k, x]) => `${k} ${wert(x)}`).join(", ") || "—"
            : JSON.stringify(v);
    }
    return String(v);
}

// Was das Backend roh schreibt, in den Worten der Oberfläche (Fund der Bildschirmfotos, 09.12.2026:
// „conversation 8c01…“, „schwere: warning“). Unbekanntes bleibt stehen, wie es ist.

/** Zieltypen (`ziel=(…)` in `app/core/audit.py`). */
const ZIELTYPEN = {
    assistant: "Assistent",
    conversation: "Chat",
    curriculum: "Curriculum",
    feedback: "Rückmeldung",
    flag: "Meldung",
    group: "Gruppe",
    haushaltsjahr: "Haushaltsjahr",
    site_text: "Seitentext",
    topf: "Schultopf",
    user: "Konto",
};

/** Englische Schlüssel der Nutzdaten — die übrigen sind schon deutsch. */
const SCHLUESSEL = { audience: "zielgruppe", scope: "freigabe" };

const ZIELGRUPPE = { all: "alle", student: "Schüler:innen", teacher: "Lehrkräfte" };

/** Werte je (umbenanntem) Schlüssel. */
const WERTE = {
    schwere: { info: "Hinweis", warning: "Warnung", alert: "Alarm" },
    zielgruppe: ZIELGRUPPE,
    freigabe: {
        private: "privat", teaching_group: "Unterrichtsgruppe", subject_department: "Fachschaft",
        activity_group: "AG/Kurs", teachers: "alle Lehrkräfte", all_students: "alle Schüler:innen", all: "alle",
    },
};

/** `von`/`nach` hängen am Ereignis: Status oder Sichtbarkeit einer Rückmeldung. */
const VON_NACH = {
    feedback_status_changed: { open: "offen", in_progress: "in Bearbeitung", done: "erledigt", declined: "nicht umgesetzt" },
    feedback_public_changed: { none: "nicht öffentlich", ...ZIELGRUPPE },
};

/**
 * `{ von: "open", nach: "done" }` → `"von: offen · nach: erledigt"` (mit dem Ereignis);
 * leer → `""`.
 */
export function datenText(payload, ereignis = null) {
    return Object.entries(payload ?? {})
        .map(([k, v]) => {
            const schluessel = SCHLUESSEL[k] ?? k;
            const namen = (schluessel === "von" || schluessel === "nach") ? VON_NACH[ereignis] : WERTE[schluessel];
            const text = typeof v === "string" && namen?.[v] ? namen[v] : wert(v);
            return `${schluessel.replaceAll("_", " ")}: ${text}`;
        })
        .join(" · ");
}

/** `("assistant", "12")` → `"Assistent 12"`; ohne Ziel `""`. */
export function zielText(typ, id) {
    if (!typ) return "";
    const name = ZIELTYPEN[typ] ?? typ;
    return id ? `${name} ${id}` : name;
}
