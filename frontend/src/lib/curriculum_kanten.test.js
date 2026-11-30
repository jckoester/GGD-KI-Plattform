import { describe, expect, it } from "vitest";
import { deriveRefsFromEntries } from "./curriculum_kanten.js";

describe("deriveRefsFromEntries", () => {
    it("IK mit partiell, PK, Verweise in den Hinweisen", () => {
        const id = (n) => `0000000${n}-0000-0000-0000-000000000000`;
        const r = deriveRefsFromEntries([
            { ik: [{ node_id: "a", partiell: true }, { node_id: "a" }], pk: [{ node_id: "p" }],
              hinweise: `@[BNE](lp:${id(1)}) #[PH](ik:${id(2)})` },
        ]);
        expect(r.ik).toEqual([{ node_id: "a", partiell: false }]);
        expect(r.pk).toEqual([{ node_id: "p" }]);
        expect(r.references).toEqual([{ node_id: id(1) }, { node_id: id(2) }]);
    });

    it("ganze Bereiche (0.74): IK-Bereich als references, PK-Bereich als develops", () => {
        const r = deriveRefsFromEntries([
            { ik: [], pk: [{ node_id: "p" }],
              bereiche: [{ node_id: "b1", nr: "3.2.1.1", art: "ik" }, { node_id: "b2", nr: "2.1", art: "pk" }] },
            { bereiche: [{ node_id: "b1", art: "ik" }, { nr: "ohne Knoten" }] },
        ]);
        expect(r.pk).toEqual([{ node_id: "p" }, { node_id: "b2" }]);
        expect(r.references).toEqual([{ node_id: "b1" }]);
        expect(r.ik).toEqual([]);
    });
});
