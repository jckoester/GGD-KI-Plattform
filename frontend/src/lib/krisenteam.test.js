/**
 * ⚠️ Wächter: Krisenfälle (Päckchen BV, 0.85).
 *
 * Das Krisenteam (Rolle `review`) sieht die Meldungen und liest; der Admin bekommt nur Aufträge
 * zur Identifizierung, ohne Inhalt, Kategorie oder Pseudonym (F3, F4). Die Zweitfreigabe gibt es
 * nicht mehr. Geprüft wird an den Quellen, weil ein versehentlicher Import der falschen
 * Funktion auf der Admin-Seite sonst erst im Betrieb auffiele.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const SRC = dirname(dirname(fileURLToPath(import.meta.url)));
const lies = (rel) => readFileSync(join(SRC, rel), "utf8");

describe("⚠️ Wächter: Krisenfälle", () => {
    it("die Admin-Seite lädt keine Meldungen und keine Inhalte", () => {
        const seite = lies("routes/(admin)/flags/+page.svelte");
        for (const verboten of ["getCrisisFlags", "getReaderConversation", "exportReaderConversation", "crisis_labels", "pseudonym}"]) {
            expect(seite, verboten).not.toContain(verboten);
        }
        expect(seite).toContain("getIdentificationOrders");
    });

    it("die Zweitfreigabe gibt es nicht mehr", () => {
        const api = lies("lib/api.js");
        for (const alt of ["approveAccessRequest", "denyAccessRequest", "getAccessRequests", "pending-count", "createAccessRequest", "/admin/flags?"]) {
            expect(api, alt).not.toContain(alt);
        }
    });

    it("die Seite des Krisenteams öffnet mit erneuter Anmeldung, gebunden an die Meldung", () => {
        const seite = lies("routes/(app)/review/+page.svelte");
        expect(seite).toMatch(/<StepUpDialog action="open" resourceId=\{oeffnen\.id\}/);
    });

    it("abschließen darf das Krisenteam, nicht nur der Admin", () => {
        const einsicht = lies("routes/(app)/access-requests/[id]/+page.svelte");
        expect(einsicht).not.toContain("isAdmin");
        expect(einsicht).toContain("requestIdentification");
    });
});
