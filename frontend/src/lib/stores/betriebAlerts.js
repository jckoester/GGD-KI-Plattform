import { writable, get } from "svelte/store";
import { getBetrieb } from "$lib/api.js";
import { user } from "./user.js";

/**
 * Wie viele Probleme der Betrieb hat (0.76): gescheiterte oder überfällige Läufe, dazu knapper
 * Speicherplatz als eins. Für die Zahl an „Betrieb“ in Seitenleiste und Nutzermenü.
 */
export const betriebProbleme = writable(0);

/** Ohne Abfrageschleife: Die Läufe ändern sich nachts, nicht im Minutentakt. */
export async function refreshBetriebAlerts() {
  if (!get(user)?.roles?.includes("admin")) return;
  try {
    betriebProbleme.set((await getBetrieb()).probleme ?? 0);
  } catch {
    // Die Zahl ist informativ — ein Fehler darf die Navigation nicht aufhalten.
  }
}
