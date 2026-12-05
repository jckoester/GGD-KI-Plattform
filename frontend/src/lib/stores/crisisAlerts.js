import { writable, derived, get } from "svelte/store";
import { getCrisisSummary, getIdentificationCount } from "$lib/api.js";
import { user } from "./user.js";

// Zähler noch nicht abgeschlossener Krisenfälle, rollenabhängig (seit 0.85, Päckchen BV):
// review (Krisenteam): neue (open) und laufende (under_review) Meldungen
// admin:               offene Aufträge zur Identifizierung — keine Meldungen (F3, F4)
export const openFlagCount = writable(0); // status 'open'
export const inReviewFlagCount = writable(0); // status 'under_review'
export const identificationCount = writable(0);

// Gesamtzahl für den dezenten Marker am Avatar — sinkt erst, wenn ein Fall
// tatsächlich abgeschlossen bzw. ein Auftrag erledigt ist.
export const crisisAlertTotal = derived(
  [openFlagCount, inReviewFlagCount, identificationCount],
  ([$open, $inReview, $ident]) => $open + $inReview + $ident,
);

export async function refreshCrisisAlerts() {
  const u = get(user);
  if (!u?.roles) return;
  if (u.roles.includes("review")) {
    try {
      const s = await getCrisisSummary();
      openFlagCount.set(s.open ?? 0);
      inReviewFlagCount.set(s.in_review ?? 0);
    } catch {
      // Hinweis ist nur informativ — Fehler still ignorieren
    }
  }
  if (u.roles.includes("admin")) {
    try {
      identificationCount.set((await getIdentificationCount()).count ?? 0);
    } catch {
      // s. o.
    }
  }
}
