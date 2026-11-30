import { redirect } from "@sveltejs/kit";

/**
 * Seit 0.76 liegt das Audit-Log im Bereich „Betrieb“ (`/operations/audit`): Einzustellen gibt
 * es dort nichts. Die Weiterleitung hält Lesezeichen und Links aus der Doku am Leben — samt Filter.
 */
export function load({ url }) {
  throw redirect(301, `/operations/audit${url.search}`);
}
