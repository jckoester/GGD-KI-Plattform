/**
 * Zahlen an den Admin-Einträgen (Päckchen BK, Schritt 3): ein Ort zum Laden, eine Farbe je Art.
 *
 * Regel: Eine Zahl für Offenes steht in der Seitenleiste **und** im Nutzermenü. Geladen werden
 * alle Zähler beim Start beider Bereiche (`routes/(app)/+layout.svelte`, `routes/(admin)/+layout.svelte`);
 * die Seiten, die etwas erledigen, holen ihren Zähler danach selbst neu. Bis 19.12.2026 lud die
 * Zahl am Feedback nur die Admin-Seitenleiste — im Nutzermenü des normalen Bereichs stand sie auf 0.
 */
import { refreshCrisisAlerts } from "./crisisAlerts.js"
import { refreshBetriebAlerts } from "./betriebAlerts.js"
import { refreshFeedbackAlerts } from "./feedbackAlerts.js"
import { refreshPendingCount } from "./pendingAssistants.js"

/** Farbe je Art: Krise rot, Krise in Bearbeitung blau, Feedback blau, Betrieb und Freigabe gelb. */
export const ZAEHLER_FARBE = {
    krise: "rot",
    laufend: "blau",
    feedback: "blau",
    betrieb: "gelb",
    freigabe: "gelb",
}

const KLASSEN = {
    rot: "bg-light-re/20 dark:bg-dark-re/20 text-light-re dark:text-dark-re",
    blau: "bg-light-bl/20 dark:bg-dark-bl/20 text-light-bl dark:text-dark-bl",
    gelb: "bg-light-ye/30 dark:bg-dark-ye/30 text-light-ye dark:text-dark-ye",
}

/** Farbklassen der Marke für eine Art; eine unbekannte Art ist ein Fehler im Code. */
export function markenFarbe(art) {
    const farbe = ZAEHLER_FARBE[art]
    if (!farbe) throw new Error(`Unbekannte Art einer Zahlenmarke: ${art}`)
    return KLASSEN[farbe]
}

/** Alle Zähler holen. Jeder prüft die Rolle selbst und ignoriert Fehler (die Zahl ist informativ). */
export function ladeAdminZaehler() {
    refreshCrisisAlerts()
    refreshBetriebAlerts()
    refreshFeedbackAlerts()
    refreshPendingCount()
}
