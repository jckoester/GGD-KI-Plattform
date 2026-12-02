<script>
    import PageBody from '$lib/components/PageBody.svelte'
    import GruppeBeitreten from '$lib/components/GruppeBeitreten.svelte'
    import StufenHinweis from '$lib/components/StufenHinweis.svelte'
    import { visibleSidebarSubjectSections } from "$lib/stores/sidebarSections.js";
    import { conversationCountsBySubject } from "$lib/stores/conversationCounts.js";
    import { aktuelleTeachingGroups } from "$lib/stores/myGroups.js";
    import { gruppenImFach, fachZielSchueler } from "$lib/gruppenseite.js";
    import SubjectIcon from "$lib/components/SubjectIcon.svelte";
    import { LayoutGrid, List } from "@lucide/svelte";
    import { user } from "$lib/stores/user.js";
    import { groupsConfig } from "$lib/stores/groupsConfig.js";

    // Ansicht: 'grid' | 'list', aus localStorage (Default: 'grid')
    let viewMode = $state(localStorage.getItem("subjects_view_mode") ?? "grid");

    function setViewMode(mode) {
        viewMode = mode;
        localStorage.setItem("subjects_view_mode", mode);
    }

    // Nutzerrelevante Fächer, dedupliziert nach subjectId (Schüler können mehrere
    // Gruppen im gleichen Fach haben — auf der Übersicht zählt das Fach einmal)
    const sorted = $derived.by(() => {
        const seen = new Set()
        return $visibleSidebarSubjectSections.filter(s => {
            if (seen.has(s.subjectId)) return false
            seen.add(s.subjectId)
            return true
        })
    });

    function chatCount(section) {
        return $conversationCountsBySubject[String(section.subjectId)] ?? 0;
    }

    /**
     * Wohin eine Fach-Kachel führt.
     *
     * Für Lehrkräfte auf die Fachseite — sie bündelt dort mehrere Gruppen.
     * Für Schüler:innen direkt in ihre Unterrichtsgruppe: Die Fachseite hätte für
     * sie keinen eigenen Inhalt, sie leitete nur weiter. Nur bei mehreren Gruppen
     * im selben Fach führt der Weg über die Fachseite, die dann fragt.
     */
    function ziel(section) {
        if (section.type === "teacher") return `/subjects/${section.slug}`;
        // Nur aktuelle Gruppen (BT, F7): Eine beendete Gruppe desselben Fachs ließe sonst
        // die Weiche fragen, welche gemeint ist.
        return fachZielSchueler(
            section.slug,
            gruppenImFach($aktuelleTeachingGroups, section.subjectId),
        );
    }

    function chatLabel(n) {
        return n === 1 ? "1 Chat" : `${n} Chats`;
    }
</script>

<PageBody breit>
  <StufenHinweis eintrag="subjects" />
    <!-- Header -->
    <div class="flex items-center justify-between mb-6">
        <h1 class="text-xl font-semibold text-light-tx dark:text-dark-tx">
            Meine Fächer
        </h1>
        <div class="flex items-center gap-1">
            <button
                onclick={() => setViewMode("grid")}
                class="p-1.5 rounded-md transition-colors
                       {viewMode === 'grid'
                    ? 'bg-light-ui-2 dark:bg-dark-ui-2 text-light-tx dark:text-dark-tx'
                    : 'text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2'}"
                aria-label="Kachelansicht"
            >
                <LayoutGrid size={16} />
            </button>
            <button
                onclick={() => setViewMode("list")}
                class="p-1.5 rounded-md transition-colors
                       {viewMode === 'list'
                    ? 'bg-light-ui-2 dark:bg-dark-ui-2 text-light-tx dark:text-dark-tx'
                    : 'text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2'}"
                aria-label="Listenansicht"
            >
                <List size={16} />
            </button>
        </div>
    </div>

    <!-- Leerer Zustand -->
    {#if sorted.length === 0}
        <p class="text-sm text-light-tx-2 dark:text-dark-tx-2">
            {#if $groupsConfig.student_subjects_opt_in && !$user?.roles?.includes("teacher")}
                <!-- Im Erprobungsbetrieb wäre „keine Fächer zugeordnet" unwahr: Die
                     Fächer gibt es, sie sind nur nicht freigegeben. Wer den Grund nicht
                     erfährt, fragt zu Recht nach. -->
                Für dich ist noch kein Fach freigegeben. Während der Erprobung sind nur
                die Fächer der teilnehmenden Lehrkräfte zu sehen.
            {:else}
                Dir sind noch keine Fächer zugeordnet.
            {/if}
        </p>

        <!-- Kachelansicht -->
    {:else if viewMode === "grid"}
        <div class="grid grid-cols-2 gap-3">
            {#each sorted as section (section.subjectId)}
                <div class="flex flex-col gap-2 p-4 rounded-xl border border-light-ui-3 dark:border-dark-ui-3
                           bg-light-bg dark:bg-dark-bg-2 transition-colors
                           hover:border-primary dark:hover:border-primary-dark">
                    <a href={ziel(section)} class="flex items-center gap-2 min-w-0">
                        <SubjectIcon
                            name={section.icon}
                            size={20}
                            color={section.color}
                        />
                        <span
                            class="font-medium text-sm text-light-tx dark:text-dark-tx truncate"
                        >
                            {section.name}
                        </span>
                    </a>
                    {#if section.groups?.length > 0}
                        <div class="flex flex-wrap gap-x-2 gap-y-1">
                            {#each section.groups as group (group.groupId)}
                                <a
                                    href="/subjects/{section.slug}/groups/{group.groupId}"
                                    class="text-xs text-light-tx-2 dark:text-dark-tx-2
                                           hover:text-primary dark:hover:text-primary-dark transition-colors"
                                >
                                    {group.name}
                                </a>
                            {/each}
                        </div>
                    {/if}
                    <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                        {chatLabel(chatCount(section))}
                    </span>
                </div>
            {/each}
        </div>

        <!-- Listenansicht -->
    {:else}
        <div
            class="flex flex-col divide-y divide-light-ui-2 dark:divide-dark-ui-2
                    border border-light-ui-3 dark:border-dark-ui-3 rounded-xl overflow-hidden"
        >
            {#each sorted as section (section.subjectId)}
                <div class="flex items-center gap-3 px-4 py-3
                           bg-light-bg dark:bg-dark-bg-2
                           hover:bg-light-ui-2 dark:hover:bg-dark-ui-2
                           transition-colors">
                    <SubjectIcon
                        name={section.icon}
                        size={18}
                        color={section.color}
                    />
                    <div class="flex-1 min-w-0">
                        <a
                            href={ziel(section)}
                            class="block text-sm font-medium text-light-tx dark:text-dark-tx truncate
                                   hover:text-primary dark:hover:text-primary-dark transition-colors"
                        >
                            {section.name}
                        </a>
                        {#if section.groups?.length > 0}
                            <div class="flex flex-wrap gap-x-2">
                                {#each section.groups as group (group.groupId)}
                                    <a
                                        href="/subjects/{section.slug}/groups/{group.groupId}"
                                        class="text-xs text-light-tx-2 dark:text-dark-tx-2
                                               hover:text-primary dark:hover:text-primary-dark transition-colors"
                                    >
                                        {group.name}
                                    </a>
                                {/each}
                            </div>
                        {/if}
                    </div>
                    <span
                        class="text-xs text-light-tx-2 dark:text-dark-tx-2 shrink-0"
                    >
                        {chatLabel(chatCount(section))}
                    </span>
                </div>
            {/each}
        </div>
    {/if}

    <!-- Der Beitrittsweg steht **immer** da, nicht nur im leeren Zustand: Nachzügler
         haben schon Fächer und brauchen trotzdem einen Code für die eine neue Gruppe.
         Für Lehrkräfte entfällt er — der Code macht Schüler-Mitgliedschaften. -->
    {#if !$user?.roles?.includes("teacher")}
        <GruppeBeitreten />
    {/if}
</PageBody>
