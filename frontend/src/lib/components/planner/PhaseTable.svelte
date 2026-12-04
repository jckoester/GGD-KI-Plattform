<script>
    import { geplanteMinuten, istGestrichen, startzeiten } from "$lib/phasendauer.js";
    import { PRIO_COLORS } from "$lib/planner.js";
    import PhaseRow from "./PhaseRow.svelte";

    /**
     * Props:
     * - phasen: array of phase objects
     * - verfuegbareMin: available minutes from slot (default 45)
     * - onChange(newPhasen)
     * - onMaterialCreate(phase, index) — called when ✦ is clicked on missing material
     * - reviewMode: bool — aktiviert Nachbereiten-Modus (Status-Buttons statt Aktionen)
     * - reviewStatus: Map<phase_id, 'erledigt'|'offen'|'gestrichen'> — aktueller Status
     * - onReviewStatusChange(newMap) — callback wenn Status geändert
     */
    const {
        phasen = [],
        verfuegbareMin = 45,
        onChange,
        onMaterialCreate = null,
        subjectId = null,
        reviewMode = false,
        reviewStatus = {},
        onReviewStatusChange = null,
    } = $props();

    // Welcher Status gilt: in der Nachbereitung der gerade gewählte, sonst der gespeicherte.
    // So zeigt der Balken schon beim Anklicken von „gestrichen", was übrig bleibt.
    const statusVon = $derived(
        reviewMode
            ? (p) => reviewStatus[p?.id ?? ""] ?? p?.status
            : (p) => p?.status,
    );

    // Gestrichene Phasen zählen nicht (phasendauer.js, 0.19).
    const gesamtMin = $derived(geplanteMinuten(phasen, statusVon));
    const ueberhang = $derived(gesamtMin - verfuegbareMin);

    // Beginn je Phase — `null` nach einer Phase ohne Dauer und für gestrichene
    const kumMinutes = $derived(startzeiten(phasen, statusVon));

    // Prio-Segmente für Zeitbudget-Balken
    const prioSegments = $derived(() => {
        const totals = { kern: 0, uebung: 0, vertiefung: 0 };
        for (const p of phasen || []) {
            if (istGestrichen(p, statusVon)) continue;
            totals[p.prio || "kern"] =
                (totals[p.prio || "kern"] || 0) + (p.dauer_min || 0);
        }
        return totals;
    });

    function addPhase() {
        const newPhase = {
            id: crypto.randomUUID(),
            name: "",
            dauer_min: 15,
            beschreibung: null,
            prio: "kern",
            sozialform: null,
            methode: null,
            material: [],
        };
        onChange([...(phasen || []), newPhase]);
    }

    function updatePhase(i, updated) {
        const next = [...phasen];
        next[i] = updated;
        onChange(next);
    }

    function deletePhase(i) {
        onChange(phasen.filter((_, j) => j !== i));
    }

    function movePhase(i, direction) {
        const next = [...phasen];
        const j = direction === "up" ? i - 1 : i + 1;
        if (j < 0 || j >= next.length) return;
        [next[i], next[j]] = [next[j], next[i]];
        onChange(next);
    }

    function handleLinkMaterial(phase) {
        if (onMaterialCreate) onMaterialCreate(phase);
    }
</script>

<div class="space-y-2">
    <!-- Zeitbudget-Balken -->
    <div>
        <div class="flex items-baseline gap-2 mb-1">
            <span class="text-sm font-medium text-light-tx dark:text-dark-tx">
                {gesamtMin}′ geplant
            </span>
            <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                / {verfuegbareMin}′ verfügbar
            </span>
            {#if ueberhang > 0}
                <span
                    class="text-xs font-semibold text-light-re dark:text-dark-re"
                >
                    +{ueberhang}′ Überhang
                </span>
            {/if}
        </div>

        <div
            class="h-2.5 rounded-full overflow-hidden flex bg-light-ui-2 dark:bg-dark-ui-2 relative"
        >
            {#if gesamtMin > 0}
                {@const ref = Math.max(gesamtMin, verfuegbareMin)}
                {#each ["kern", "uebung", "vertiefung"] as prio}
                    {@const min = prioSegments()[prio] || 0}
                    {#if min > 0}
                        <div
                            class="h-full transition-all"
                            style="width: {(min / ref) *
                                100}%; background-color: {PRIO_COLORS[prio][0]}"
                            title="{prio}: {min}′"
                        ></div>
                    {/if}
                {/each}
                {#if ueberhang > 0}
                    <div
                        class="h-full bg-light-re dark:bg-dark-re-fill"
                        style="width: {(ueberhang / gesamtMin) * 100}%"
                        title="Überhang: {ueberhang}′"
                    ></div>
                {/if}
            {/if}
            <!-- Soll-Markierung -->
            {#if gesamtMin > 0}
                {@const ref = Math.max(gesamtMin, verfuegbareMin)}
                <div
                    class="absolute top-0 h-full w-0.5 bg-light-tx dark:bg-dark-tx opacity-40"
                    style="left: {(verfuegbareMin / ref) * 100}%"
                    title="{verfuegbareMin}′ verfügbar"
                ></div>
            {/if}
        </div>
    </div>

    <!-- Tabelle -->
    {#if phasen.length > 0}
        <div class="overflow-x-auto">
            <table class="w-full text-sm border-collapse">
                <thead>
                    <tr
                        class="border-b-2 border-light-ui-3 dark:border-dark-ui-3
                     text-xs font-semibold uppercase tracking-wide text-light-tx-2 dark:text-dark-tx-2"
                    >
                        <th class="px-2 py-1.5 text-left w-20">Zeit</th>
                        <th class="px-2 py-1.5 text-left w-24">Prio</th>
                        <th class="px-2 py-1.5 text-left">Phase</th>
                        <th class="px-2 py-1.5 text-left w-20">Min</th>
                        <th class="px-2 py-1.5 text-left">Sozialform / Methode</th>
                        <th class="px-2 py-1.5 text-left">Material</th>
                        <th class="px-1 py-1.5 w-14"></th>
                    </tr>
                </thead>
                <tbody>
                    {#each phasen as phase, i (phase.id ?? i)}
                        <PhaseRow
                            {phase}
                            kumMin={kumMinutes[i]}
                            gestrichen={istGestrichen(phase, statusVon)}
                            canMoveUp={i > 0}
                            canMoveDown={i < phasen.length - 1}
                            onChange={(updated) => updatePhase(i, updated)}
                            onDelete={() => deletePhase(i)}
                            onMove={(dir) => movePhase(i, dir)}
                            onLinkMaterial={() => handleLinkMaterial(phase)}
                            {subjectId}
                            {reviewMode}
                            reviewPhaseStatus={reviewStatus[phase.id ?? ""] ??
                                "erledigt"}
                            onReviewStatusChange={(status) => {
                                if (onReviewStatusChange) {
                                    onReviewStatusChange({
                                        ...reviewStatus,
                                        [phase.id ?? ""]: status,
                                    });
                                }
                            }}
                        />
                    {/each}
                </tbody>
            </table>
        </div>
    {:else}
        <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 italic py-2">
            Noch keine Phasen — erste Phase hinzufügen.
        </p>
    {/if}

    <!-- Neue Phase -->
    <button
        onclick={addPhase}
        class="text-sm text-light-bl dark:text-dark-bl hover:opacity-80 font-medium"
    >
        + Phase hinzufügen
    </button>
</div>
