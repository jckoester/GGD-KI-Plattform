/**
 * Hinweis bei Dateien im Chat (0.72.1, Plan „Hinweis beim Hochladen“, F1–F3).
 *
 * Die Warnung vor persönlichen Daten prüft nur den getippten Text, keine Anhänge. Beim
 * Hochladen bleibt die Datei auf dem Schulserver; an den KI-Anbieter geht sie erst mit dem
 * Senden. Deshalb ein Hinweis neben der Datei, kein Dialog: Er kommt rechtzeitig und hält
 * nichts auf. Abschaltbar in den Einstellungen; „Alle meine Inhalte löschen“ setzt ihn zurück.
 */

/** Schlüssel in den Einstellungen (`user.preferences`); `false` = abgeschaltet. */
export const ANHANG_HINWEIS_SCHLUESSEL = "hinweis_anhaenge";

export const ANHANG_HINWEIS_TITEL = "Schau in die Datei, bevor du sendest.";
export const ANHANG_HINWEIS_TEXT =
    "Namen, Adressen, Noten oder Fotos von anderen gehören nicht hinein. Die Warnung vor " +
    "persönlichen Daten prüft nur deinen getippten Text, keine Dateien. Was du sendest, geht " +
    "an den KI-Anbieter.";

/** Ist der Hinweis eingeschaltet? Fehlt die Einstellung, ja. */
export function anhangHinweisAn(preferences) {
    return preferences?.[ANHANG_HINWEIS_SCHLUESSEL] !== false;
}

/** Zeigen, wenn eingeschaltet und mindestens eine Datei angehängt ist (auch fehlerhafte). */
export function zeigeAnhangHinweis(preferences, anhaenge) {
    return anhangHinweisAn(preferences) && (anhaenge?.length ?? 0) > 0;
}
