<script>
    import ZurueckLink from "$lib/components/ZurueckLink.svelte";
    import PageBody from '$lib/components/PageBody.svelte'
    import { onMount } from "svelte";
    import { Check, ChevronRight, Pencil, TriangleAlert, Trash2, X } from "@lucide/svelte";
    import {
        aktuelleTeachingGroups,
        fruehereTeachingGroups,
        refreshMyGroups,
    } from "$lib/stores/myGroups.js";
    import { refreshPotentialTeachingGroups } from "$lib/stores/potentialTeachingGroups.js";
    import {
        groupsConfig,
        refreshGroupsConfig,
    } from "$lib/stores/groupsConfig.js";
    import {
        getExclusions,
        removeExclusion,
        createTeachingGroup,
        deleteTeachingGroup,
        setGruppenJahrgang,
        setGruppenAnzeigename,
        setGruppenSchuelerSichtbarkeit,
    } from "$lib/api.js";
    import { subjectMap } from "$lib/stores/subjects.js";
    import SubjectIcon from "$lib/components/SubjectIcon.svelte";
    import StundenrasterUebernahme from "$lib/components/StundenrasterUebernahme.svelte";
    import GruppenAngebote from "$lib/components/GruppenAngebote.svelte";
    import InfoBanner from "$lib/components/InfoBanner.svelte";
    import WarningBanner from "$lib/components/WarningBanner.svelte";
    import TimetableSyncButton from "$lib/components/TimetableSyncButton.svelte";
    import { getCalendarTeachers, getPreferences } from "$lib/api.js";
    import KuerzelWahl from "$lib/components/KuerzelWahl.svelte";
    import GruppenVorschlaege from "$lib/components/GruppenVorschlaege.svelte";
    import EinrichtungEintrag from "$lib/components/EinrichtungEintrag.svelte";
    import GruppeBeendenDialog from "$lib/components/GruppeBeendenDialog.svelte";
    import { setGruppenEnde } from "$lib/api.js";
    import { ladeSchuljahr, schoolYear } from "$lib/stores/schoolYear.js";
    import { beendenMoeglich, endeText, heuteIso } from "$lib/gruppe_ende.js";

    let exclusions = $state([]);
    let loading = $state(true);
    let error = $state(null);

    // ── WebUntis-Kürzel (aus dem Profil hierher gezogen, Paket 7 AP6) ─────────
    //
    // ⚠️ **Es stand im Profil und gehört nicht dorthin** (Jan, 25.09.2026): Was die
    // Lehrkraft in der Regel einmal zu Schuljahresbeginn einstellt und was mit dem
    // Benutzerprofil nichts zu tun hat, steht hier bei den Gruppen — an derselben
    // Stelle, an der auch die Stunden entstehen. Die Auswahl selbst: `KuerzelWahl` (0.43).
    let preferences = $state({});
    let kuerzelListe = $state({ configured: false, teachers: [], error: null });

    async function loadData() {
        loading = true;
        error = null;
        try {
            const exclData = await getExclusions();
            exclusions = exclData;
        } catch (err) {
            error = err.message || "Fehler beim Laden der Daten";
        } finally {
            loading = false;
        }
    }

    async function handleRemoveExclusion(classGroupId, subjectId) {
        try {
            await removeExclusion(classGroupId, subjectId);
            await createTeachingGroup(classGroupId, subjectId);
            await refreshMyGroups();
            await refreshPotentialTeachingGroups();
            await loadData();
        } catch (err) {
            error = err.message || "Fehler beim Reaktivieren";
        }
    }

    // ── Anzeigename ──────────────────────────────────────────────────────────
    //
    // Der Name aus dem Schulkonto (`ch2-ks-abi28`) ist für die Oberfläche unbrauchbar.
    // Umbenannt wird nur die **Anzeige**; der rohe Name bleibt, und die
    // Stundenplan-Zuordnung rechnet weiter auf ihm — deshalb der Hinweis im Formular.
    let bearbeiteteGruppe = $state(null);
    let nameEntwurf = $state("");

    function nameBearbeiten(group) {
        bearbeiteteGruppe = group.id;
        nameEntwurf = group.display_name ?? "";
    }

    async function nameSpeichern(groupId) {
        try {
            await setGruppenAnzeigename(groupId, nameEntwurf.trim() || null);
            bearbeiteteGruppe = null;
            await refreshMyGroups();
        } catch (err) {
            error = err.message || "Der Name konnte nicht gespeichert werden";
        }
    }

    // Begrenzter Testbetrieb: Der Schalter erscheint nur, wenn der Modus aktiv ist —
    // andernfalls wäre er wirkungslos, und ein wirkungsloser Schalter ist schlimmer als
    // keiner. Die Freigabe selbst bleibt beim Abschalten des Modus gespeichert.
    async function jahrgangSetzen(groupId, roh) {
        // Leeres Feld heißt „nicht festgelegt" — dann leitet die Plattform wieder ab.
        const wert = roh.trim() === "" ? null : Number(roh);
        if (wert !== null && !Number.isInteger(wert)) return;
        try {
            await setGruppenJahrgang(groupId, wert);
            await refreshMyGroups();
        } catch (err) {
            error = err.message || "Der Jahrgang konnte nicht gespeichert werden";
        }
    }

    async function sichtbarkeitSetzen(groupId, sichtbar) {
        try {
            await setGruppenSchuelerSichtbarkeit(groupId, sichtbar);
            await refreshMyGroups();
        } catch (err) {
            error = err.message || "Die Freigabe konnte nicht gespeichert werden";
        }
    }

    // ── Zum Halbjahr beenden (BT) ────────────────────────────────────────────
    //
    // Hier, weil hier auch Name, Jahrgang und Sichtbarkeit der Gruppe stehen. Den Vorschlag
    // dazu macht der Abgleich im Planer und auf der Startseite.
    let beendenGruppe = $state(null);
    let endeMeldung = $state(null);
    const heute = heuteIso();

    async function endeZuruecknehmen(group) {
        try {
            const antwort = await setGruppenEnde(group.id, null);
            await refreshMyGroups();
            endeMeldung = antwort.termine_zurueck
                ? `„${group.name}“ läuft weiter. ${antwort.termine_zurueck} Termine sind zurück.`
                : `„${group.name}“ läuft weiter.`;
        } catch (err) {
            error = err.message || "Das Ende konnte nicht zurückgenommen werden";
        }
    }

    function nachDemBeenden(group, antwort) {
        endeMeldung = antwort.termine_entfernt
            ? `„${group.name}“ endet zum Halbjahr. ${antwort.termine_entfernt} Termine des 2. Halbjahres sind gesichert und entfernt.`
            : `„${group.name}“ endet zum Halbjahr.`;
    }

    async function handleDeleteGroup(groupId) {
        try {
            await deleteTeachingGroup(groupId);
            await refreshMyGroups();
            await refreshPotentialTeachingGroups();
        } catch (err) {
            error = err.message || "Fehler beim Löschen";
        }
    }

    onMount(async () => {
        loadData();
        ladeSchuljahr();
        refreshPotentialTeachingGroups();
        refreshGroupsConfig();
        try {
            preferences = await getPreferences();
        } catch (err) {
            console.error("Fehler beim Laden der Präferenzen:", err);
        }
        // Bewusst ohne Rollenprüfung: Der Nutzer-Store ist beim Einhängen nicht
        // zwangsläufig schon befüllt — eine Abfrage von `roles` an dieser Stelle ist ein
        // Wettlauf, der sich als „Feld fehlt" äußert. Der Server entscheidet (403 für
        // Schüler:innen), die Antwort trägt das Ergebnis in `allowed`.
        kuerzelListe = await getCalendarTeachers();
    });
</script>

<PageBody>
    <ZurueckLink href="/welcome" schliessen />
    <div class="mb-6">
        <h1 class="text-2xl font-semibold text-light-tx dark:text-dark-tx">
            Unterricht
        </h1>
        <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1">
            Deine Unterrichtsgruppen, dein Kürzel im Stundenplan und der Abgleich — die
            Einstellungen, die du meist zu Schuljahresbeginn einmal treffen musst.
        </p>
        <div class="mt-4"><EinrichtungEintrag /></div>
    </div>

    {#if error}
        <div
            class="mb-4 p-3 bg-light-re-bg dark:bg-dark-re-bg border border-light-re-2 dark:border-dark-re-2 rounded-lg"
        >
            <p class="text-sm text-light-re dark:text-dark-re">{error}</p>
        </div>
    {/if}

    {#if kuerzelListe.allowed && kuerzelListe.error && !kuerzelListe.configured}
    <!-- Sichtbar scheitern statt lautlos verschwinden: Ohne diesen Hinweis sieht ein
         Serverfehler genauso aus wie „diese Schule nutzt kein WebUntis". -->
    <section class="mb-8">
        <h2 class="text-base font-semibold mb-3 text-light-tx-2 dark:text-dark-tx-2">
            Stundenplan
        </h2>
        <WarningBanner message={kuerzelListe.error} />
    </section>
    {/if}

    {#if kuerzelListe.configured}
    <section class="mb-8">
        <h2 class="text-base font-semibold mb-3 text-light-tx-2 dark:text-dark-tx-2">
            Stundenplan
        </h2>
        {#if kuerzelListe.error}
            <div class="mb-3"><WarningBanner message={kuerzelListe.error} /></div>
        {/if}
        <KuerzelWahl
            teachers={kuerzelListe.teachers}
            bind:kuerzel={preferences.webuntis_kuerzel}
            disabled={loading}
        />

        <!-- Handabgleich und Status. Der Hauptweg ist der Knopf im Jahresplan —
             hier steht er, weil hier auch der Zustand hingehört: wann zuletzt
             abgeglichen wurde und ob der nächtliche Lauf scheitert. -->
        {#if preferences?.webuntis_kuerzel}
            <div class="mt-6 pt-4 border-t border-light-ui-3 dark:border-dark-ui-3">
                <h3 class="text-sm font-medium text-light-tx-2 dark:text-dark-tx-2 mb-3">
                    Abgleich
                </h3>
                <TimetableSyncButton />
                <p class="mt-3 text-sm text-light-tx-2 dark:text-dark-tx-2 max-w-prose">
                    Ausfälle und Vertretungen werden werktags früh morgens automatisch übernommen.
                    Wer von einer kurzfristigen Änderung weiß — etwa einer verlegten
                    Stunde —, gleicht hier oder in der Jahresübersicht von Hand ab.
                </p>
            </div>
        {/if}
    </section>
    {/if}

    <!-- Stundenraster für alle Gruppen auf einmal. Steht oben, weil es die Einrichtung
         ist: Wer hier landet, hat seine Gruppen gerade erst zusammengestellt. Die
         Komponente zeigt sich nur, wenn eine Stundenplanquelle eingerichtet ist. -->
    <section class="mb-8">
        <GruppenAngebote />

        <StundenrasterUebernahme />
    </section>

    <!-- Sektion 1: Eigene Unterrichtsgruppen -->
    <section class="mb-8">
        <h2 class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-4">
            Meine Unterrichtsgruppen
        </h2>

        {#if $groupsConfig.student_subjects_opt_in}
            <InfoBanner
                message="Erprobungsbetrieb: Deine Schüler:innen sehen ein Fach nur, wenn du die zugehörige Gruppe unten freigibst. Ohne Freigabe erscheint es weder in ihrer Fachübersicht noch im Chat."
            />
        {/if}

        {#if endeMeldung}
            <div class="mb-3"><InfoBanner message={endeMeldung} /></div>
        {/if}

        {#if loading}
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                Wird geladen...
            </p>
        {:else if $aktuelleTeachingGroups.length === 0}
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                {$fruehereTeachingGroups.length > 0
                    ? "Für dieses Schuljahr hast du noch keine Unterrichtsgruppen."
                    : "Du hast noch keine Unterrichtsgruppen."}
            </p>
        {:else}
            <div class="space-y-3">
                {#each $aktuelleTeachingGroups as group (group.id)}
                    {@render gruppenzeile(group, true)}
                {/each}
            </div>
        {/if}

        <!-- Frühere Schuljahre: eingeklappt, nicht verborgen. Eine Fehleinschätzung der
             Regel bleibt damit folgenlos — und sobald die Gruppe im laufenden Schuljahr
             Stunden oder einen Jahresplan hat, ordnet sie sich von selbst wieder oben
             ein. -->
        {#if $fruehereTeachingGroups.length > 0}
            <details class="mt-4 group">
                <summary
                    class="flex items-center gap-1 cursor-pointer text-sm text-light-tx-2 dark:text-dark-tx-2
                           hover:text-light-tx dark:hover:text-dark-tx transition-colors"
                >
                    <ChevronRight
                        size={16}
                        class="transition-transform group-open:rotate-90"
                    />
                    Beendet oder aus früheren Schuljahren ({$fruehereTeachingGroups.length})
                </summary>
                <div class="space-y-3 mt-3">
                    {#each $fruehereTeachingGroups as group (group.id)}
                        {@render gruppenzeile(group)}
                    {/each}
                </div>
            </details>
        {/if}
    </section>

    <!-- Sektion 2: Vorgeschlagene Unterrichtsgruppen -->
    <GruppenVorschlaege onGeaendert={loadData} onFehler={(text) => (error = text)} />

    <!-- Sektion 3: Abgelehnte Kombinationen -->
    <section class="mb-8">
        <h2 class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-4">
            Abgelehnte Kombinationen
        </h2>

        {#if loading}
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                Wird geladen...
            </p>
        {:else if exclusions.length === 0}
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                Keine abgelehnten Kombinationen.
            </p>
        {:else}
            <div class="space-y-3">
                {#each exclusions as excl (excl.class_group_id + "-" + excl.subject_id)}
                    <div
                        class="flex items-center justify-between p-3 rounded-lg
                      bg-light-bg-2 dark:bg-dark-bg-2 border border-light-ui-2 dark:border-dark-ui-2"
                    >
                        <div class="flex items-center gap-3 min-w-0">
                            {#if $subjectMap[excl.subject_id]}
                                <SubjectIcon
                                    name={$subjectMap[excl.subject_id]?.icon}
                                    size={28}
                                    color={$subjectMap[excl.subject_id]?.color}
                                />
                            {/if}
                            <div class="min-w-0">
                                <p
                                    class="font-medium text-light-tx dark:text-dark-tx truncate"
                                >
                                    {excl.class_name}
                                </p>
                                {#if $subjectMap[excl.subject_id]}
                                    <p
                                        class="text-xs text-light-tx-2 dark:text-dark-tx-2"
                                    >
                                        {$subjectMap[excl.subject_id].name}
                                    </p>
                                {/if}
                            </div>
                        </div>
                        <button
                            onclick={() =>
                                handleRemoveExclusion(
                                    excl.class_group_id,
                                    excl.subject_id,
                                )}
                            class="px-3 py-1.5 rounded-lg bg-primary dark:bg-primary-dark
                     text-on-fill text-sm font-medium hover:opacity-90 disabled:opacity-50
                     transition-opacity flex items-center gap-1.5"
                        >
                            <Check size={14} />
                            Reaktivieren
                        </button>
                    </div>
                {/each}
            </div>
        {/if}
    </section>

    <!-- Hinweis -->
    <section class="text-sm text-light-tx-2 dark:text-dark-tx-2">
        <p>
            <strong>Hinweis:</strong> Unterrichtsgruppen aus dem SSO-System werden
            automatisch verwaltet und können hier nicht gelöscht werden. Manuell angelegte
            Gruppen (ohne SSO-Verknüpfung) können gelöscht werden.
        </p>
    </section>

    <GruppeBeendenDialog
        open={beendenGruppe !== null}
        gruppe={beendenGruppe}
        onClose={() => (beendenGruppe = null)}
        onFertig={(antwort) => nachDemBeenden(beendenGruppe, antwort)}
    />
</PageBody>

{#snippet gruppenzeile(group, mitFreigabe = false)}
    {@const subj = group.subject_id ? $subjectMap[group.subject_id] : null}
    {@const href = subj ? `/subjects/${subj.slug}/groups/${group.id}` : null}
                    <div
        class="flex items-center justify-between p-3 rounded-lg
      bg-light-bg-2 dark:bg-dark-bg-2 border border-light-ui-2 dark:border-dark-ui-2"
    >
        <div class="flex items-center gap-3 min-w-0">
            {#if subj}
                <SubjectIcon
                    name={subj.icon}
                    size={28}
                    color={subj.color}
                />
            {/if}
            <div class="min-w-0">
                {#if bearbeiteteGruppe === group.id}
                    <div class="flex items-center gap-2">
                        <input
                            bind:value={nameEntwurf}
                            placeholder={group.name}
                            onkeydown={(e) => {
                                if (e.key === "Enter") nameSpeichern(group.id);
                                if (e.key === "Escape") bearbeiteteGruppe = null;
                            }}
                            class="px-2 py-1 text-sm bg-light-bg dark:bg-dark-bg border border-light-ui-3 dark:border-dark-ui-3 rounded-md
                                   text-light-tx dark:text-dark-tx outline-none focus:border-primary dark:focus:border-primary-dark"
                        />
                        <button
                            onclick={() => nameSpeichern(group.id)}
                            class="p-1 rounded text-light-gr dark:text-dark-gr hover:bg-light-bg-2 dark:hover:bg-dark-bg-2"
                            title="Übernehmen"
                        ><Check size={16} /></button>
                        <button
                            onclick={() => (bearbeiteteGruppe = null)}
                            class="p-1 rounded text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-bg-2 dark:hover:bg-dark-bg-2"
                            title="Abbrechen"
                        ><X size={16} /></button>
                    </div>
                    <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-1">
                        Leer lassen, um den Namen aus dem Schulkonto zu verwenden. Der
                        Anzeigename ändert nichts an der Zuordnung zum Stundenplan.
                    </p>
                {:else if href}
                    <a
        {href}
        class="font-medium text-light-tx dark:text-dark-tx hover:text-light-bl dark:hover:text-dark-bl transition-colors truncate block"
                    >
        {group.name}
                    </a>
                {:else}
                    <p
        class="font-medium text-light-tx dark:text-dark-tx truncate"
                    >
        {group.name}
                    </p>
                {/if}
                {#if subj || group.letztes_schuljahr}
                    <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                        {[subj?.name, group.letztes_schuljahr]
                            .filter(Boolean)
                            .join(" · ")}
                    </p>
                {/if}
                <!-- Ohne Fach lässt sich die Gruppe nicht als Fach darstellen: kein
                     Symbol, keine Fachseite, und bei Schüler:innen erscheint sie gar
                     nicht. Geprüft wird `subject_id`, NICHT das aufgelöste `subj` —
                     solange die Fachliste noch lädt, ist `subj` für jede Gruppe leer,
                     und der Hinweis blitzte überall auf. -->
                {#if group.subject_id == null}
                    <p
                        class="mt-1 flex items-start gap-1.5 text-xs text-light-tx-2 dark:text-dark-tx-2"
                    >
                        <TriangleAlert
                            size={13}
                            class="mt-px shrink-0 text-light-or dark:text-dark-or"
                        />
                        <span>
                            Keinem Fach zugeordnet — Schüler:innen sehen diese Gruppe
                            nicht. Das lässt sich nur in der Konfiguration des
                            Schulkontos beheben; bitte an die Administration wenden.
                        </span>
                    </p>
                {/if}
                <!-- Einstellungen der Gruppe in EINER Zeile: Name, Fach und diese Zeile — mehr
                     Zeilen wirken neben dem kleinen Fachsymbol unausgewogen. -->
                <div
                    class="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-light-tx-2 dark:text-dark-tx-2"
                >
                    <!-- Kursstufe (Q): Der Abiturjahrgang im Namen bestimmt den Jahrgang über
                         beide Jahre; eine Festlegung bliebe im zweiten Jahr stehen. -->
                    {#if group.jahrgang_aus_abitur}
                        <span title="Aus dem Abiturjahrgang im Gruppennamen, wechselt mit dem Schuljahr.">
                            Jahrgang {group.jahrgang_wirksam ?? "–"}
                        </span>
                    {:else}
                    <label class="flex items-center gap-2">
                        Jahrgang
                        <input
                            type="number"
                            min="1"
                            max="13"
                            value={group.jahrgang ?? ""}
                            placeholder="auto"
                            title="Leer lassen: Der Jahrgang wird aus dem Gruppennamen abgeleitet."
                            onchange={(e) => jahrgangSetzen(group.id, e.currentTarget.value)}
                            class="w-16 rounded border border-light-ui-3 dark:border-dark-ui-3
                                   bg-light-bg dark:bg-dark-bg px-1.5 py-0.5
                                   text-light-tx dark:text-dark-tx"
                        />
                    </label>
                    {/if}
                    <!-- Ende der Gruppe (BT): Stand und Rücknahme, sonst „Zum Halbjahr beenden“. -->
                    {#if group.endet_am}
                        <span class="flex items-center gap-2">
                            {endeText(group.endet_am, heute)}
                            <button
                                onclick={() => endeZuruecknehmen(group)}
                                class="underline hover:text-light-tx dark:hover:text-dark-tx"
                            >Zurücknehmen</button>
                        </span>
                    {:else if mitFreigabe && beendenMoeglich(group, $schoolYear)}
                        <button
                            onclick={() => (beendenGruppe = group)}
                            class="underline hover:text-light-tx dark:hover:text-dark-tx"
                        >Zum Halbjahr beenden</button>
                    {/if}
                    {#if mitFreigabe && $groupsConfig.student_subjects_opt_in}
                        <label
                            class="flex items-center gap-2 {group.subject_id == null
                                ? 'opacity-50'
                                : 'cursor-pointer'}"
                        >
                            <input
                                type="checkbox"
                                checked={group.student_visible}
                                disabled={group.subject_id == null}
                                onchange={(e) =>
                                    sichtbarkeitSetzen(
                                        group.id,
                                        e.currentTarget.checked,
                                    )}
                                class="rounded border-light-ui-3 dark:border-dark-ui-3 text-light-bl dark:text-dark-bl"
                            />
                            Für Schüler:innen sichtbar
                        </label>
                    {/if}
                </div>
            </div>
        </div>
        <div class="flex items-center gap-2 shrink-0">
            {#if bearbeiteteGruppe !== group.id}
                <button
                    onclick={() => nameBearbeiten(group)}
                    class="p-1.5 rounded-lg text-light-tx-2 dark:text-dark-tx-2
                           hover:bg-light-bg-2 dark:hover:bg-dark-bg-2 hover:text-light-tx dark:hover:text-dark-tx transition-colors"
                    title="Anzeigename ändern"
                >
                    <Pencil size={16} />
                </button>
            {/if}
            <span
                class="text-xs px-2 py-0.5 rounded-full
          {group.sso_group_id
                    ? 'bg-light-ui-3 dark:bg-dark-ui-3 text-light-tx-2 dark:text-dark-tx-2'
                    : 'bg-primary/10 dark:bg-primary-dark/10 text-primary dark:text-dark-bl'}"
            >
                {group.sso_group_id ? "SSO" : "Manuell"}
            </span>
            {#if !group.sso_group_id}
                <button
                    onclick={() => handleDeleteGroup(group.id)}
                    class="p-1.5 rounded-lg text-light-re dark:text-dark-re
         hover:bg-light-re-bg dark:hover:bg-dark-re-bg transition-colors"
                    title="Löschen"
                >
                    <Trash2 size={16} />
                </button>
            {/if}
        </div>
    </div>
{/snippet}
