<script>
    import { page } from "$app/stores";
    import { beforeNavigate, goto } from "$app/navigation";
    import {
        getCurriculum,
        updateCurriculumMeta,
        updateContextNode,
        createContextNode,
        deleteContextNode,
        createEdge,
        deleteEdge,
        getNodeEdges,
        getCurriculumVerlauf,
        sichereCurriculum,
        nimmCurriculumZurueck,
    } from "$lib/api.js";
    import { kannZuruecknehmen, rueckgaengigTitel, zurueckgenommenMeldung } from "$lib/curriculum_verlauf.js";
    import { kapitelStd, curriculumStd, ENTWURF_HINWEIS, toteVerweiseBeschriftungen, vorlageHinweis, verlassenArt, quelleText } from "$lib/curriculum.js";
    import Dialog from "$lib/components/Dialog.svelte";
    import { deriveRefsFromEntries } from "$lib/curriculum_kanten.js";
    import CurriculumTable from "$lib/components/CurriculumTable.svelte";
    import CurriculumRahmen from "$lib/components/CurriculumRahmen.svelte";
    import CurriculumBandWahl from "$lib/components/CurriculumBandWahl.svelte";
    import CurriculumAssistentKnopf from "$lib/components/CurriculumAssistentKnopf.svelte";
    import HilfeLink from "$lib/components/HilfeLink.svelte";
    import SuccessBanner from "$lib/components/SuccessBanner.svelte";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import InfoBanner from "$lib/components/InfoBanner.svelte";
    import WarningBanner from "$lib/components/WarningBanner.svelte";
    import CurriculumFreigabe from "$lib/components/CurriculumFreigabe.svelte";
    import LoadingBanner from "$lib/components/LoadingBanner.svelte";
    import { ArrowLeft, Check, Save, Undo2, X } from "@lucide/svelte";

    let curriculum = $state(null);
    let draft = $state(null);
    let dirty = $state(false);
    let loading = $state(true);
    let saving = $state(false);
    let saveError = $state(null);
    let saveSuccess = $state(false);
    let canEdit = $state(false);
    // Rückgängig (0.46): Verlauf aus dem Backend, gesichert vor jedem Speichern.
    let verlauf = $state(null);
    let zuruecknehmend = $state(false);
    let undoMeldung = $state(null);
    const totalStd = $derived(curriculumStd(draft));

    // Repräsentative Jahrgangsstufe (Int) aus der jahrgangsstufe-Angabe des
    // Curriculums (kann ein Band sein, z. B. "8/9/10" oder "8-10"). Wird für die
    // editionsbewusste IK/PK-Auflösung und den Stufenfilter der Suche gebraucht —
    // die Endpunkte erwarten eine Ganzzahl, kein Band-String.
    const gradeInt = $derived.by(() => {
        const m = String(curriculum?.metadata?.jahrgangsstufe ?? "").match(/\d+/);
        return m ? Number(m[0]) : null;
    });

    // Sticky-Footer: nur sichtbar, wenn die oberen Aktionen aus dem Scrollbereich sind
    let scrollEl = $state(null);
    let topActionsEl = $state(null);
    let showStickyFooter = $state(false);

    $effect(() => {
        if (!scrollEl || !topActionsEl) return;
        const obs = new IntersectionObserver(
            ([entry]) => {
                showStickyFooter = !entry.isIntersecting;
            },
            { root: scrollEl, threshold: 0 },
        );
        obs.observe(topActionsEl);
        return () => obs.disconnect();
    });

    // Lade Curriculum und prüfe Berechtigungen.
    // Der Effekt selbst ist synchron (liest $page.params.id als Dependency,
    // damit er bei Routenwechsel erneut läuft); die async-Arbeit passiert in
    // einer inneren Funktion. Ein cancelled-Flag verwirft veraltete Antworten,
    // falls die ID wechselt, bevor der Request zurückkommt.
    $effect(() => {
        const id = $page.params.id;
        let cancelled = false;

        loading = true;
        (async () => {
            try {
                const data = await getCurriculum(id);
                if (cancelled) return;
                curriculum = data;
                // Prüfe ob User editieren darf
                if (!data?.can_edit) {
                    // Weiterleitung zur Read-only-Ansicht
                    goto(`/knowledge/curriculum/${id}`, { replaceState: true });
                    return;
                }
                canEdit = true;
                draft = $state.snapshot(curriculum);
                getCurriculumVerlauf(id)
                    .then((v) => { if (!cancelled) verlauf = v; })
                    .catch(() => {});
            } catch (e) {
                if (!cancelled) saveError = e.message;
            } finally {
                if (!cancelled) loading = false;
            }
        })();

        return () => {
            cancelled = true;
        };
    });

    // Speichern-Funktion
    async function save() {
        if (!dirty || saving) return;

        saving = true;
        saveError = null;
        saveSuccess = false;

        toteIds = new Set();
        undoMeldung = null;
        try {
            // Erst den Stand sichern — scheitert das, wird nichts gespeichert.
            verlauf = await sichereCurriculum(draft.id);
            await flushDraftToApi(draft, curriculum);
            toteVerweise = toteVerweiseBeschriftungen(draft, [...toteIds]);
            // Aktualisiere Original nach dem Speichern
            curriculum = await getCurriculum($page.params.id);
            draft = $state.snapshot(curriculum);
            dirty = false;
            saveSuccess = true;
            setTimeout(() => {
                saveSuccess = false;
            }, 3000);
        } catch (e) {
            saveError = e.message;
        } finally {
            saving = false;
        }
    }

    // Letzte Speicherung zurücknehmen (0.46) — nur ohne ungespeicherte Änderungen.
    async function zuruecknehmen() {
        if (dirty || saving || zuruecknehmend || !kannZuruecknehmen(verlauf)) return;
        zuruecknehmend = true;
        saveError = null;
        saveSuccess = false;
        toteVerweise = [];
        try {
            const antwort = await nimmCurriculumZurueck(draft.id);
            verlauf = { anzahl: antwort.anzahl, letzter: antwort.letzter };
            curriculum = await getCurriculum($page.params.id);
            draft = $state.snapshot(curriculum);
            undoMeldung = zurueckgenommenMeldung(antwort);
        } catch (e) {
            saveError = e.message;
        } finally {
            zuruecknehmend = false;
        }
    }

    // Speicher-Logik: Vergleicht draft mit original und führt API-Calls aus
    async function flushDraftToApi(draft, original) {
        // 1. Kopfdaten: Titel und Jahrgangsband über den eigenen Endpunkt.
        // Nicht über updateContextNode — das Band steht auch in min_grade/max_grade und in
        // den import_keys des ganzen Baums; nur der Curriculum-Endpunkt zieht beides nach.
        const bandAlt = original.metadata?.jahrgangsstufe ?? "";
        const bandNeu = draft.metadata?.jahrgangsstufe ?? "";
        // Quelle (5.4): frei wie der Titel; leer entfernt sie.
        const quelleAlt = quelleText(original);
        const quelleNeu = quelleText(draft);
        if (draft.title !== original.title || bandNeu !== bandAlt || quelleNeu !== quelleAlt) {
            await updateCurriculumMeta(draft.id, {
                ...(draft.title !== original.title ? { title: draft.title } : {}),
                ...(bandNeu !== bandAlt ? { jahrgangsstufe: bandNeu } : {}),
                ...(quelleNeu !== quelleAlt ? { quelle: quelleNeu } : {}),
            });
        }

        // Übrige Metadaten des Curriculum-Knotens (ohne die Kopfdaten, die oben schon
        // geschrieben wurden). Der generische Weg ersetzt das ganze Metadatum — er bekommt
        // die Kopfdaten deshalb im neuen Stand mit, sonst überschriebe er sie wieder.
        const restAlt = { ...original.metadata };
        const restNeu = { ...draft.metadata };
        for (const k of ["jahrgangsstufe", "quelle"]) {
            delete restAlt[k];
            delete restNeu[k];
        }
        if (JSON.stringify(restAlt) !== JSON.stringify(restNeu)) {
            await updateContextNode(draft.id, {
                metadata: { ...restNeu, jahrgangsstufe: bandNeu, ...(quelleNeu ? { quelle: quelleNeu } : {}) },
            });
        }

        // 2. Kapitel verarbeiten
        const origKapMap = new Map(
            original.kapitel?.map((k) => [k.id, k]) || [],
        );
        const draftKapMap = new Map(draft.kapitel?.map((k) => [k.id, k]) || []);

        // Gelöschte Kapitel
        for (const origKap of original.kapitel || []) {
            if (!draftKapMap.has(origKap.id)) {
                // Kapitel und alle untergeordneten Knoten löschen (cascading)
                await deleteContextNode(origKap.id);
            }
        }

        // Neue oder aktualisierte Kapitel
        for (const draftKap of draft.kapitel || []) {
            // Kapitel-Stundenzahl = Summe der Lernsequenz-Stunden (abgeleitet, nie manuell)
            draftKap.metadata = {
                ...draftKap.metadata,
                std: kapitelStd(draftKap),
            };

            const origKap = origKapMap.get(draftKap.id);

            if (!origKap) {
                // Neues Kapitel erstellen
                const newKap = await createContextNode({
                    category: "knowledge",
                    content_type: "kapitel",
                    title: draftKap.title,
                    content: draftKap.metadata?.einleitung || "",
                    read_scope: "school",
                    // Teil eines Entwurfs ist selbst Entwurf (0.45) — gleich beim Anlegen,
                    // damit ein abgebrochenes Speichern nichts Sichtbares hinterlässt.
                    ...(draft.status === "draft" ? { status: "draft" } : {}),
                    write_scope: "subject",
                    write_scope_group_id: original.write_scope_group_id,
                    subject_id: original.subject_id,
                    metadata: {
                        std: draftKap.metadata?.std || "",
                        reihenfolge: draftKap.metadata?.reihenfolge || 0,
                        einleitung: draftKap.metadata?.einleitung || "",
                        breadcrumb: draftKap.metadata?.breadcrumb || "",
                    },
                });
                draftKap.id = newKap.id;
                draftKap.metadata.import_key = `temp_${newKap.id}`;

                // part_of-Kante zum Curriculum
                await createEdge({
                    from_node_id: newKap.id,
                    to_node_id: draft.id,
                    relation: "part_of",
                    metadata: {},
                });
            } else if (
                draftKap.title !== origKap.title ||
                JSON.stringify(draftKap.metadata) !==
                    JSON.stringify(origKap.metadata)
            ) {
                // Kapitel aktualisieren
                await updateContextNode(draftKap.id, {
                    title: draftKap.title,
                    content: draftKap.metadata?.einleitung || "",
                    metadata: draftKap.metadata,
                });
            }

            // Lernsequenzen im Kapitel verarbeiten
            const origLsMap = new Map(
                origKap?.lernsequenzen?.map((ls) => [ls.id, ls]) || [],
            );
            const draftLsMap = new Map(
                draftKap.lernsequenzen?.map((ls) => [ls.id, ls]) || [],
            );

            // Gelöschte Lernsequenzen
            for (const origLs of origKap?.lernsequenzen || []) {
                if (!draftLsMap.has(origLs.id)) {
                    await deleteContextNode(origLs.id);
                }
            }

            // Neue oder aktualisierte Lernsequenzen
            for (const draftLs of draftKap.lernsequenzen || []) {
                const origLs = origLsMap.get(draftLs.id);

                if (!origLs) {
                    // Neue Lernsequenz erstellen
                    const newLs = await createContextNode({
                        category: "knowledge",
                        content_type: "lernsequenz",
                        title: draftLs.title || "",
                        content: null,
                        read_scope: "school",
                        ...(draft.status === "draft" ? { status: "draft" } : {}),
                        write_scope: "subject",
                        write_scope_group_id: original.write_scope_group_id,
                        subject_id: original.subject_id,
                        metadata: {
                            bp_leitidee: draftLs.metadata?.bp_leitidee || "",
                            reihenfolge: draftLs.metadata?.reihenfolge || 0,
                            std: draftLs.metadata?.std ?? 0,
                            eintraege: draftLs.metadata?.eintraege || [],
                        },
                    });
                    draftLs.id = newLs.id;
                    draftLs.metadata.import_key = `temp_${newLs.id}`;

                    // part_of-Kante zum Kapitel
                    await createEdge({
                        from_node_id: newLs.id,
                        to_node_id: draftKap.id,
                        relation: "part_of",
                        metadata: {},
                    });
                } else if (
                    draftLs.title !== origLs.title ||
                    JSON.stringify(draftLs.metadata) !==
                        JSON.stringify(origLs.metadata)
                ) {
                    // Lernsequenz aktualisieren
                    await updateContextNode(draftLs.id, {
                        title: draftLs.title || "",
                        metadata: draftLs.metadata,
                    });
                }

                // Kanten für IK/PK/Leitperspektiven aktualisieren
                await updateEdgesForLernsequenz(
                    draftLs,
                    origLs || {
                        id: null,
                        ik_refs: [],
                        pk_refs: [],
                        leitperspektive_refs: [],
                    },
                );
            }
        }
    }

    // Aktualisiert Kanten für eine Lernsequenz.
    // Soll-Menge wird aus den Einträgen abgeleitet, nicht aus LS-Top-Level-Feldern.
    // Nur 'references'- und 'develops'-Kanten werden verwaltet; 'part_of' bleibt unangetastet.
    // Tote Verweise (0.45): Ein Hinweis kann auf einen Baustein zeigen, den es nicht mehr gibt
    // (etwa ein Bildungsplan-Abschnitt, den ein späterer Import ersetzt hat). Bis 0.45 brach das
    // Speichern daran ab — für das ganze Curriculum, weil jede Lernsequenz abgeglichen wird.
    // Jetzt wird der Rest gespeichert und der Verweis danach genannt.
    let toteVerweise = $state([]);
    let toteIds = new Set();

    async function kanteAnlegen(kante) {
        try {
            return await createEdge(kante);
        } catch (e) {
            if (e?.status !== 404) throw e;
            toteIds.add(kante.to_node_id);
        }
    }

    async function updateEdgesForLernsequenz(draftLs, _origLs) {
        const lsId = draftLs.id;

        const derived = deriveRefsFromEntries(draftLs.metadata?.eintraege);

        // Bestehende Kanten laden (nur die verwalteten Relationen)
        const allEdges = await getNodeEdges(lsId);
        const managedEdges = allEdges.filter(
            (e) =>
                e.relation === "references" ||
                e.relation === "develops" ||
                (e.relation === "used_with" && e.metadata?.via === "material"),
        );

        const processedEdgeIds = new Set();

        // IK → 'references' mit partiell-Metadata
        for (const ikRef of derived.ik) {
            const existing = managedEdges.find(
                (e) =>
                    e.relation === "references" &&
                    e.to_node_id === ikRef.node_id,
            );
            if (existing) {
                if (existing.metadata?.partiell !== String(ikRef.partiell)) {
                    await deleteEdge(existing.id);
                    await kanteAnlegen({
                        from_node_id: lsId,
                        to_node_id: ikRef.node_id,
                        relation: "references",
                        metadata: { partiell: String(ikRef.partiell) },
                    });
                } else {
                    processedEdgeIds.add(existing.id);
                }
            } else {
                await kanteAnlegen({
                    from_node_id: lsId,
                    to_node_id: ikRef.node_id,
                    relation: "references",
                    metadata: { partiell: String(ikRef.partiell) },
                });
            }
        }

        // PK → 'develops'
        for (const pkRef of derived.pk) {
            const existing = managedEdges.find(
                (e) =>
                    e.relation === "develops" && e.to_node_id === pkRef.node_id,
            );
            if (existing) {
                processedEdgeIds.add(existing.id);
            } else {
                await kanteAnlegen({
                    from_node_id: lsId,
                    to_node_id: pkRef.node_id,
                    relation: "develops",
                    metadata: {},
                });
            }
        }

        // LP + Cross-IK → 'references' ohne partiell-Metadata
        for (const ref of derived.references) {
            const existing = managedEdges.find(
                (e) =>
                    e.relation === "references" && e.to_node_id === ref.node_id,
            );
            if (existing) {
                processedEdgeIds.add(existing.id);
            } else {
                await kanteAnlegen({
                    from_node_id: lsId,
                    to_node_id: ref.node_id,
                    relation: "references",
                    metadata: {},
                });
            }
        }

        // Material-Knoten → 'used_with' mit via:'material'
        for (const ref of derived.usedWith) {
            const existing = managedEdges.find(
                (e) =>
                    e.relation === "used_with" &&
                    e.to_node_id === ref.node_id &&
                    e.metadata?.via === "material",
            );
            if (existing) {
                processedEdgeIds.add(existing.id);
            } else {
                await kanteAnlegen({
                    from_node_id: lsId,
                    to_node_id: ref.node_id,
                    relation: "used_with",
                    metadata: { via: "material" },
                });
            }
        }

        // Veraltete Kanten entfernen (nur verwaltete Relationen, nie part_of)
        for (const edge of managedEdges) {
            if (!processedEdgeIds.has(edge.id)) {
                await deleteEdge(edge.id);
            }
        }
    }

    // Zurück-Navigation
    function goBack() {
        goto(`/knowledge/curriculum/${$page.params.id}`);
    }

    // Rückfrage beim Verlassen mit ungespeicherten Änderungen (Hilfe-Durchsicht D, Schritt 5.3).
    // Gilt für jeden Weg hinaus: „Abbrechen“, Zurück-Taste, Links in der Seitenleiste. Beim
    // Schließen des Tabs bleibt nur die Rückfrage des Browsers.
    let verlassenZiel = $state(null);
    let verlassenBestaetigt = false;
    beforeNavigate((nav) => {
        const art = verlassenArt(nav, { dirty, bestaetigt: verlassenBestaetigt });
        if (!art) return;
        nav.cancel();
        if (art === "dialog") verlassenZiel = nav.to.url;
    });
    function verwerfenUndGehen() {
        const ziel = verlassenZiel;
        verlassenZiel = null;
        verlassenBestaetigt = true;
        goto(ziel);
    }

    // Beschriftung der Schließen-Schaltfläche. Sie tut immer dasselbe — zurück zur
    // Leseansicht — bedeutet aber je nach Stand etwas anderes: Bei ungespeicherten
    // Änderungen gehen die verloren, das ist ein Abbruch. Ist alles gespeichert, gibt
    // es nichts zu verwerfen; „Abbrechen" liest sich dann, als nähme man die eben
    // gespeicherte Arbeit zurück.
    const closeLabel = $derived(dirty ? "Abbrechen" : "Fertig");
    const closeTitle = $derived(
        dirty
            ? "Bearbeitung beenden — ungespeicherte Änderungen gehen verloren"
            : "Bearbeitung beenden",
    );
</script>

<div class="h-full flex flex-col relative">
    <!-- Scrollbarer Inhaltsbereich -->
    <div
        bind:this={scrollEl}
        class="flex-1 overflow-y-auto p-6 pb-16 w-full"
    >
        {#if loading}
            <LoadingBanner />
        {:else if !canEdit}
            <!-- Sollte nicht passieren, aber als Fallback -->
            <ErrorBanner
                message="Keine Berechtigung zum Bearbeiten dieses Curriculums."
            />
        {:else}
            <!-- Kopfzeile -->
            <div class="flex items-center justify-between mb-6">
                <div>
                    <button
                        onclick={goBack}
                        class="flex items-center gap-1 mb-2 text-sm text-light-tx-2 dark:text-dark-tx-2
                             hover:text-light-tx dark:hover:text-dark-tx transition-colors"
                    >
                        <ArrowLeft class="w-4 h-4" /> Zurück
                    </button>
                    <input
                        type="text"
                        bind:value={draft.title}
                        oninput={() => (dirty = true)}
                        placeholder="Curriculum-Titel"
                        aria-label="Curriculum-Titel"
                        class="text-2xl font-bold text-light-tx dark:text-dark-tx bg-transparent w-full
                               border-b border-transparent hover:border-light-ui-3 dark:hover:border-dark-ui-3
                               focus:border-primary dark:focus:border-primary-dark
                               focus:outline-none transition-colors"
                    />
                    <div class="flex flex-wrap items-center gap-x-3 gap-y-1 mt-2">
                        <!-- Quelle (Hilfe-Durchsicht D, 5.4): woraus das Curriculum entstand, etwa ein
                             Beispielcurriculum. Leer entfernt sie; der Export übernimmt sie. -->
                        <label for="quelle" class="text-sm text-light-tx-2 dark:text-dark-tx-2">Quelle</label>
                        <input
                            id="quelle"
                            type="text"
                            maxlength="500"
                            value={draft.metadata?.quelle ?? ""}
                            oninput={(e) => {
                                draft.metadata = { ...draft.metadata, quelle: e.currentTarget.value };
                                dirty = true;
                            }}
                            placeholder="z. B. Beispielcurriculum des ZSL"
                            class="flex-1 min-w-48 px-2 py-1 text-sm rounded border
                                   border-light-ui-3 dark:border-dark-ui-3
                                   bg-light-bg dark:bg-dark-bg
                                   text-light-tx dark:text-dark-tx
                                   focus:outline-none focus:border-primary
                                   dark:focus:border-primary-dark"
                        />
                    </div>
                    <div class="flex flex-wrap items-center gap-x-3 gap-y-1 mt-2">
                        <label
                            for="jahrgangsband"
                            class="text-sm text-light-tx-2 dark:text-dark-tx-2"
                        >
                            Jahrgangsstufe
                        </label>
                        <input
                            id="jahrgangsband"
                            type="text"
                            value={draft.metadata?.jahrgangsstufe ?? ""}
                            oninput={(e) => {
                                draft.metadata = {
                                    ...draft.metadata,
                                    jahrgangsstufe: e.currentTarget.value,
                                };
                                dirty = true;
                            }}
                            placeholder="z. B. 7 oder 7/8"
                            class="w-28 px-2 py-1 text-sm rounded border
                                   border-light-ui-3 dark:border-dark-ui-3
                                   bg-light-bg dark:bg-dark-bg
                                   text-light-tx dark:text-dark-tx
                                   focus:outline-none focus:border-primary
                                   dark:focus:border-primary-dark"
                        />
                        <!-- Die Edition ist kein Etikett: Sie entscheidet, gegen welchen
                             Bildungsplan die Kompetenzverweise aufgelöst wurden. Änderbar
                             nur über „Auf neue Edition aktualisieren“ (relink). -->
                        {#if draft.metadata?.bp_version}
                            <span
                                class="text-sm text-light-tx-2 dark:text-dark-tx-2"
                                title="Die Fassung des Bildungsplans lässt sich hier nicht ändern — dafür gibt es in der Ansicht „Bildungsplan aktualisieren“."
                            >
                                · BP {draft.metadata.bp_version}
                            </span>
                        {/if}
                        <span class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                            · Bearbeitungsmodus
                            {#if totalStd > 0}
                                · Gesamt: {totalStd} Std.
                            {/if}
                        </span>
                    </div>
                </div>
                <div bind:this={topActionsEl} class="flex gap-2 items-center">
                    <!-- Der Titel ist hier ein Eingabefeld — das „?“ steht deshalb vor den Knöpfen (BM) -->
                    <HilfeLink ziel="kurzanleitung-curriculum" titel="Kurzanleitung: Curriculum in 4 Schritten" />
                    {#if curriculum?.status === "draft"}
                        <CurriculumAssistentKnopf {curriculum} gesperrt={dirty || saving} />
                        <CurriculumFreigabe {curriculum} gesperrt={dirty} />
                    {/if}
                    {#if dirty}
                        <span class="text-sm text-light-ye dark:text-dark-ye">
                            Ungespeicherte Änderungen
                        </span>
                    {/if}
                    <button
                        onclick={goBack}
                        title={closeTitle}
                        class="knopf-zweit inline-flex items-center gap-1.5 px-4 py-2 text-sm rounded-md hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors"
                    >
                        {#if dirty}<X class="w-4 h-4" />{:else}<Check class="w-4 h-4" />{/if}
                        {closeLabel}
                    </button>
                    <button
                        onclick={zuruecknehmen}
                        disabled={dirty || saving || zuruecknehmend || !kannZuruecknehmen(verlauf)}
                        title={rueckgaengigTitel(verlauf, dirty)}
                        class="knopf-zweit inline-flex items-center gap-1.5 px-4 py-2 text-sm rounded-md hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                        <Undo2 class="w-4 h-4" />
                        {zuruecknehmend ? "Wird zurückgenommen…" : "Rückgängig"}
                    </button>
                    <button
                        onclick={save}
                        disabled={saving || !dirty}
                        class="inline-flex items-center gap-1.5 px-4 py-2 text-sm rounded-md bg-primary dark:bg-primary-dark
                               text-on-fill font-medium hover:opacity-90 transition-opacity
                               disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                        <Save class="w-4 h-4" />
                        {saving ? "Wird gespeichert…" : "Speichern"}
                    </button>
                </div>
            </div>

            {#if draft?.status === "draft"}
                <div class="mb-4"><InfoBanner message={ENTWURF_HINWEIS} /></div>
                {#if vorlageHinweis(curriculum)}
                    <div class="mb-4"><InfoBanner message={vorlageHinweis(curriculum)} /></div>
                {/if}
            {/if}

            <!-- Fehler/Erfolg -->
            {#if saveError}
                <ErrorBanner message={saveError} />
            {/if}
            {#if toteVerweise.length}
                <WarningBanner
                    message={`Gespeichert — aber diese Verweise zeigen auf Bausteine, die es nicht mehr gibt: ${toteVerweise.join(", ")}. Bitte im Hinweis ersetzen oder entfernen.`}
                />
            {/if}
            {#if saveSuccess}
                <SuccessBanner message="Curriculum erfolgreich gespeichert." />
            {/if}
            {#if undoMeldung}
                <SuccessBanner message={undoMeldung} />
            {/if}

            {#if draft}
                <CurriculumBandWahl
                    curriculumId={draft.id}
                    wert={draft.metadata?.band ?? null}
                    editMode={true}
                    onchange={(band) => {
                        draft.metadata = { ...draft.metadata, band };
                        dirty = true;
                    }}
                />
                <CurriculumRahmen
                    rahmen={draft.metadata?.rahmen ?? {}}
                    jahrgangsstufe={draft.metadata?.jahrgangsstufe ?? ""}
                    verplant={totalStd}
                    editMode={true}
                    onchange={(rahmen) => {
                        draft.metadata = { ...draft.metadata, rahmen };
                        dirty = true;
                    }}
                />
            {/if}

            <!-- Curriculum-Tabelle im Edit-Mode -->
            {#if draft}
                <div
                    class="bg-light-karte dark:bg-dark-bg rounded-lg"
                >
                    <CurriculumTable
                        curriculum={draft}
                        editMode={true}
                        subjectId={curriculum?.subject_id ?? null}
                        grade={gradeInt}
                        bpVersion={curriculum?.metadata?.bp_version ?? null}
                        onchange={() => {
                            dirty = true;
                        }}
                    />
                </div>
            {/if}
        {/if}
    </div>

    <!-- Sticky-Footer: überlagert den Inhalt, nur sichtbar wenn obere Aktionen weggescrollt -->
    <Dialog
        open={!!verlassenZiel}
        onClose={() => (verlassenZiel = null)}
        titelId="verlassen-titel"
        breite="max-w-md"
    >
        <h2 id="verlassen-titel" class="text-base font-semibold text-light-tx dark:text-dark-tx mb-2">
            Änderungen verwerfen?
        </h2>
        <p class="text-sm text-light-tx dark:text-dark-tx mb-4">
            Im Curriculum ist etwas nicht gespeichert. Gehst du jetzt, ist es verloren.
        </p>
        <div class="flex justify-end gap-3">
            <button
                onclick={() => (verlassenZiel = null)}
                class="px-4 py-2 text-sm rounded-lg text-light-tx-2 dark:text-dark-tx-2
                       hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 transition-colors"
            >Weiter bearbeiten</button>
            <button
                onclick={verwerfenUndGehen}
                class="px-4 py-2 text-sm rounded-lg font-medium bg-light-re dark:bg-dark-re-fill text-on-fill
                       hover:opacity-90 transition-opacity"
            >Verwerfen</button>
        </div>
    </Dialog>

    {#if canEdit && showStickyFooter}
        <div
            class="absolute bottom-0 left-0 right-0 border-t border-light-ui-3 dark:border-dark-ui-3 bg-light-bg/95 dark:bg-dark-bg/95 backdrop-blur px-6 py-2 flex gap-2 items-center justify-end"
        >
            {#if dirty}
                <span class="text-sm text-light-ye dark:text-dark-ye mr-2">
                    Ungespeicherte Änderungen
                </span>
            {/if}
            <button
                onclick={goBack}
                title={closeTitle}
                class="knopf-zweit inline-flex items-center gap-1.5 px-4 py-1.5 text-sm rounded-md hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors"
            >
                {#if dirty}<X class="w-4 h-4" />{:else}<Check class="w-4 h-4" />{/if}
                {closeLabel}
            </button>
            <button
                onclick={save}
                disabled={saving || !dirty}
                class="inline-flex items-center gap-1.5 px-4 py-1.5 text-sm rounded-md bg-primary dark:bg-primary-dark
                       text-on-fill font-medium hover:opacity-90 transition-opacity
                       disabled:opacity-50 disabled:cursor-not-allowed"
            >
                <Save class="w-4 h-4" />
                {saving ? "Wird gespeichert…" : "Speichern"}
            </button>
        </div>
    {/if}
</div>
