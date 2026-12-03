import { describe, it, expect } from "vitest";
import { wochenBalken, tabelle, schuljahrTexte } from "./verbrauch_statistik.js";

// Kurs 1, 10.000 Einheiten je Euro → 0,01 USD = 100 Einheiten
const K = 1;
const F = 10000;

describe("wochenBalken", () => {
    it("Höhe relativ zur stärksten Woche, leere Woche 0", () => {
        const b = wochenBalken([
            { montag: "2026-11-23", verbrauch_usd: 0, nachrichten: 0 },
            { montag: "2026-11-30", verbrauch_usd: 0.02, nachrichten: 3 },
            { montag: "2026-12-07", verbrauch_usd: 0.01, nachrichten: 1 },
        ], K, F);
        expect(b.map((x) => x.anteil)).toEqual([0, 1, 0.5]);
        expect(b[1].beschriftung).toBe("30.11.");
        expect(b[1].text).toBe("200 Einheiten");
    });

    it("ohne Verbrauch keine Division durch 0", () => {
        expect(wochenBalken([{ montag: "2026-11-30", verbrauch_usd: 0 }], K, F)[0].anteil).toBe(0);
        expect(wochenBalken(null, K, F)).toEqual([]);
    });
});

describe("tabelle", () => {
    it("ohne Assistent bekommt einen Namen", () => {
        const t = tabelle([{ assistent: null, verbrauch_usd: 0.01, nachrichten: 2 }], "assistent", K, F);
        expect(t).toEqual([{ name: "Ohne Assistent", text: "100 Einheiten", nachrichten: 2 }]);
    });
});

describe("schuljahrTexte", () => {
    it("Proxy-Summe und Gelöschtes", () => {
        const t = schuljahrTexte({ verbrauch_usd: 0.05, in_chats_usd: 0.03, nicht_mehr_in_chats_usd: 0.02 }, K, F);
        expect(t.summe).toBe("In diesem Schuljahr hast du 500 Einheiten verbraucht.");
        expect(t.geloescht).toBe("Davon 200 Einheiten in Chats, die nicht mehr da sind.");
    });

    it("kennt der Proxy weniger als die Chats, zählen die Chats", () => {
        const t = schuljahrTexte({ verbrauch_usd: 0, in_chats_usd: 0.03, nicht_mehr_in_chats_usd: null }, K, F);
        expect(t.summe).toBe("In diesem Schuljahr hast du 300 Einheiten verbraucht.");
    });

    it("ohne Proxy die Chats, kein Gelöscht-Satz", () => {
        const t = schuljahrTexte({ verbrauch_usd: null, in_chats_usd: 0.03, nicht_mehr_in_chats_usd: null }, K, F);
        expect(t.summe).toBe("In diesem Schuljahr hast du 300 Einheiten verbraucht.");
        expect(t.geloescht).toBe(null);
    });
});
