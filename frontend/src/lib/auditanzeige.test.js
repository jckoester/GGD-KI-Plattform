import { describe, expect, it } from "vitest";
import { datenText, zielText } from "./auditanzeige.js";

describe("datenText", () => {
    it("reiht Schlüssel und Werte", () => {
        expect(datenText({ von: "open", nach: "done", anhang_behalten: false }))
            .toBe("von: open · nach: done · anhang behalten: nein");
    });
    it("zeigt Listen als Aufzählung und Gebilde als JSON", () => {
        expect(datenText({ teams: ["a", "b"], leer: [], x: { y: { z: 1 } } }))
            .toBe('teams: a, b · leer: — · x: {"y":{"z":1}}');
    });
    it("zeigt eine Ebene Verschachtelung lesbar", () => {
        expect(datenText({ geloescht: { auth: 0, admin: 2 } })).toBe("geloescht: auth 0, admin 2");
    });
    it("übersetzt rohe Werte in die Worte der Oberfläche", () => {
        expect(datenText({ kategorie: "mobbing", schwere: "warning" })).toBe("kategorie: mobbing · schwere: Warnung");
        expect(datenText({ audience: "student", scope: "teaching_group" }))
            .toBe("zielgruppe: Schüler:innen · freigabe: Unterrichtsgruppe");
        expect(datenText({ von: "open", nach: "done" }, "feedback_status_changed")).toBe("von: offen · nach: erledigt");
        expect(datenText({ von: "none", nach: "teacher" }, "feedback_public_changed"))
            .toBe("von: nicht öffentlich · nach: Lehrkräfte");
        expect(datenText({ schwere: "neu" })).toBe("schwere: neu");
    });
    it("bleibt bei leeren Daten leer", () => {
        expect(datenText({})).toBe("");
        expect(datenText(null)).toBe("");
    });
});

describe("zielText", () => {
    it("verbindet Typ und Kennung", () => {
        expect(zielText("assistant", "12")).toBe("Assistent 12");
        expect(zielText("conversation", "8c01")).toBe("Chat 8c01");
        expect(zielText("site_text", null)).toBe("Seitentext");
        expect(zielText("unbekannt", "1")).toBe("unbekannt 1");
        expect(zielText(null, null)).toBe("");
    });
});
