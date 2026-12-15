<script>
    import PageBody from '$lib/components/PageBody.svelte';
    import { onMount } from 'svelte';
    import { getBudgetAnsatz, getBudgetGrades, saveBudgetGrades, saveBudgetPlanung, exportUrl } from '$lib/api.js';
    import { planAusEingaben, weichtAb } from '$lib/haushaltsansatz.js';
    import InfoBanner from '$lib/components/InfoBanner.svelte';
    import SuccessBanner from '$lib/components/SuccessBanner.svelte';
    import { PiggyBank, LoaderCircle } from '@lucide/svelte';
    import ErrorBanner from '$lib/components/ErrorBanner.svelte';
    import WarningBanner from '$lib/components/WarningBanner.svelte';
    import ZuschlagAufbuchen from '$lib/components/ZuschlagAufbuchen.svelte';
    import HaushaltsAnsatz from '$lib/components/HaushaltsAnsatz.svelte';
    import WochenbetragTabelle from '$lib/components/WochenbetragTabelle.svelte';
    import SchultopfVerwalten from '$lib/components/SchultopfVerwalten.svelte';
    import BudgetVerlauf from '$lib/components/BudgetVerlauf.svelte';
    import { zeigbar } from '$lib/budgetverlauf.js';
    import { SYSTEM_BESCHREIBUNG, systemText } from '$lib/systemkosten.js';

    let data = $state(null);           // BudgetGradesResponse
    // Haushaltsansatz (0.86): oben auf der Seite; die Tabelle vergleicht dagegen.
    let ansatz = $state(null);
    // Reiter der Tabelle: laufendes Haushaltsjahr (Wochenbeträge gelten sofort) oder Planung
    // fürs nächste. Die Planung wird mit dessen Ansatz gespeichert, nie automatisch angewendet;
    // im laufenden Jahr bietet die Seite sie zum Übernehmen an (E40).
    let reiter = $state('laufend');
    let planBudgets = $state({});
    let planCounts = $state({});
    let planSpeichert = $state(false);
    let planMeldung = $state(null);
    let planFehler = $state(null);
    let loading = $state(true);
    let saving = $state(false);
    let error = $state(null);
    let saveError = $state(null);
    let showConfirm = $state(false);
    let saveResult = $state(null);     // { ok, updated_users }

    // Editierte EUR-Werte: key -> string (damit leere Eingabe moeglich)
    let editedBudgets = $state({});
    // Geschaetzte Nutzerzahl: key -> string (nur fuer Kostenschaetzung, nicht persistiert)
    let estimatedCounts = $state({});

    async function ansatzLaden() {
        try {
            ansatz = await getBudgetAnsatz();
        } catch {
            ansatz = null; // die Seite bleibt ohne Ansatz benutzbar
        }
    }

    // Eingaben des Reiters „Planung“: gespeicherte Planung, sonst die geltenden Werte.
    function planungLaden() {
        const plan = naechstesJahr?.planung;
        for (const g of data.grades) {
            planBudgets[g.key] = String(plan?.betraege?.[g.key] ?? g.max_budget_eur);
            planCounts[g.key] = String(plan?.personen?.[g.key] ?? g.user_count);
        }
    }

    async function planungSpeichern() {
        const plan = planAusEingaben(data.grades, planBudgets, planCounts);
        if (!plan || planSpeichert) return;
        planSpeichert = true;
        planFehler = null;
        planMeldung = null;
        try {
            await saveBudgetPlanung(naechstesJahr.haushaltsjahr, plan);
            await ansatzLaden();
            planMeldung = `Planung für ${naechstesJahr.haushaltsjahr} gespeichert. Geltende Wochenbeträge sind unverändert.`;
        } catch (e) {
            planFehler = e.message ?? 'Die Planung ließ sich nicht speichern.';
        } finally {
            planSpeichert = false;
        }
    }

    // Im laufenden Jahr: vorgeplante Beträge in die Eingaben holen — gespeichert wird erst
    // über „Speichern“ mit Bestätigung, wie jede andere Änderung.
    function planungUebernehmen() {
        const plan = laufendesJahr?.planung;
        if (!plan) return;
        for (const g of data.grades) {
            if (plan.betraege?.[g.key] != null) editedBudgets[g.key] = String(plan.betraege[g.key]);
            if (plan.personen?.[g.key] != null) estimatedCounts[g.key] = String(plan.personen[g.key]);
        }
    }

    let laufendesJahr = $derived(ansatz?.jahre.find(j => j.haushaltsjahr === ansatz.laufendes_jahr) ?? null);
    let naechstesJahr = $derived(ansatz?.jahre.find(j => j.haushaltsjahr === ansatz.laufendes_jahr + 1) ?? null);

    onMount(async () => {
        try {
            [data] = await Promise.all([getBudgetGrades(), ansatzLaden()]);
            for (const g of data.grades) {
                editedBudgets[g.key] = String(g.max_budget_eur);
                estimatedCounts[g.key] = String(g.user_count);
            }
            planungLaden();
        } catch (e) {
            error = e.message;
        } finally {
            loading = false;
        }
    });

    // Abgeleitete Werte
    let changedGrades = $derived(
        data ? data.grades.filter(g =>
            parseFloat(editedBudgets[g.key] || '0') !== g.max_budget_eur
        ) : []
    );

    let isValid = $derived(
        data ? data.grades.every(g => {
            const v = parseFloat(editedBudgets[g.key] || '0');
            return v > 0 && isFinite(v);
        }) : false
    );

    // Kostenschaetzung (client-seitig, keine Server-Runde)
    function periodCost(key) {
        const budget = parseFloat(editedBudgets[key] || '0');
        const count = parseInt(estimatedCounts[key] || '0', 10);
        return isFinite(budget) && isFinite(count) ? budget * count : 0;
    }

    // Unterrichtswochen des laufenden Haushaltsjahres (Dezember–November, nach dem Kalender
    // des laufenden Schuljahres geschätzt); ohne Ansatz-Antwort die des Schuljahres. Ohne
    // lesbare school_year.yaml null — dann bleibt die Jahressumme leer.
    let wochen = $derived(laufendesJahr?.unterrichtswochen ?? data?.unterrichtswochen);


    function totalPeriod() {
        return data?.grades.reduce((s, g) => s + periodCost(g.key), 0) ?? 0;
    }

    function totalAnnual() {
        return wochen ? totalPeriod() * wochen : null;
    }

    function eur(betrag) {
        return betrag == null ? '—' : `${betrag.toFixed(2)} €`;
    }

    // Hochrechnung: Der Sinn ist der Zeitpunkt. Im Juli weiß jeder, ob die Schule unter
    // ihrer Zusage geblieben ist; im März kann sie die Wochenbeträge noch anheben.
    let hr = $derived(data?.hochrechnung ?? null);
    let auslastung = $derived(
        hr?.erwartet_eur != null && hr?.zugeteilt_eur
            ? Math.round((hr.erwartet_eur / hr.zugeteilt_eur) * 100)
            : null,
    );

    // Speichern-Flow
    async function confirmSave() {
        saving = true;
        saveError = null;
        try {
            const updates = data.grades.map(g => ({
                key: g.key,
                max_budget_eur: parseFloat(editedBudgets[g.key]),
            }));
            saveResult = await saveBudgetGrades(updates);
            showConfirm = false;
            // Lokalen Stand neu laden
            data = await getBudgetGrades();
            for (const g of data.grades) {
                editedBudgets[g.key] = String(g.max_budget_eur);
                estimatedCounts[g.key] = String(g.user_count);
            }
        } catch (e) {
            saveError = e.message;
        } finally {
            saving = false;
        }
    }
</script>

<svelte:head>
    <title>Budget-Einstellungen</title>
</svelte:head>
<PageBody breit>
<div>
    <div class="flex items-center gap-2 mb-6 text-light-tx dark:text-dark-tx">
        <PiggyBank class="w-6 h-6" />
        <h1 class="text-2xl font-semibold">Budget-Einstellungen</h1>
        <a
            href={exportUrl("/admin/budgets/tiers/export")}
            download="budget_tiers.yaml"
            class="knopf-zweit ml-auto px-3 py-1.5 text-sm rounded-lg"
        >
            Als YAML herunterladen
        </a>
    </div>

    <HaushaltsAnsatz daten={ansatz} ongespeichert={ansatzLaden} />

    {#if error}
        <ErrorBanner message={error} />
    {:else if loading}
        <div class="flex justify-center items-center h-64">
            <LoaderCircle class="w-8 h-8 animate-spin" />
        </div>
    {:else if data}
        {#if data.schreibschutz}
            <div class="mb-6"><WarningBanner message={data.schreibschutz} /></div>
        {/if}
        {#if saveResult}
            <div class="bg-light-gr-bg dark:bg-dark-gr-bg border border-light-gr-2 dark:border-dark-gr text-light-gr dark:text-dark-gr px-4 py-3 rounded mb-6">
                {saveResult.updated_users} LiteLLM-Budget(s) aktualisiert
            </div>
        {/if}

        <h2 class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-3">Wochenbeträge</h2>
        <div class="flex gap-1 mb-3 border-b border-light-ui-3 dark:border-dark-ui-3" role="tablist" aria-label="Haushaltsjahr">
            {#each [['laufend', laufendesJahr, 'läuft'], ['planung', naechstesJahr, 'Planung']] as [key, j, zusatz] (key)}
                <button role="tab" aria-selected={reiter === key} onclick={() => reiter = key}
                        class="px-4 py-2 text-sm -mb-px border-b-2 transition-colors
                               {reiter === key
                                   ? 'border-primary dark:border-primary-dark text-light-tx dark:text-dark-tx font-semibold'
                                   : 'border-transparent text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx'}">
                    Haushaltsjahr {j?.haushaltsjahr ?? ''} · {zusatz}
                </button>
            {/each}
        </div>

        {#if reiter === 'laufend'}
            {#if weichtAb(laufendesJahr?.planung, data.grades)}
                <div class="mb-3 flex flex-wrap items-center gap-3">
                    <InfoBanner message="Für {laufendesJahr.haushaltsjahr} sind Wochenbeträge vorgeplant. Übernehmen füllt die Tabelle; gespeichert wird erst mit „Speichern“." />
                    <button onclick={planungUebernehmen} class="knopf-zweit px-3 py-1.5 rounded text-sm">
                        Geplante Beträge übernehmen
                    </button>
                </div>
            {/if}
            <WochenbetragTabelle grades={data.grades} bind:budgets={editedBudgets}
                                 bind:counts={estimatedCounts} jahr={laufendesJahr} />
        {:else}
            <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-3 max-w-prose">
                Planung für das nächste Haushaltsjahr gegen dessen Ansatz. Gespeichert wird sie
                mit dem Ansatz; die geltenden Wochenbeträge ändert sie nicht. Ab Dezember bietet
                der Reiter „läuft“ die geplanten Beträge zum Übernehmen an.
            </p>
            <WochenbetragTabelle grades={data.grades} bind:budgets={planBudgets}
                                 bind:counts={planCounts} jahr={naechstesJahr} />
            {#if planMeldung}<div class="mt-3"><SuccessBanner message={planMeldung} /></div>{/if}
            {#if planFehler}<div class="mt-3"><ErrorBanner message={planFehler} /></div>{/if}
            <div class="mt-4 flex flex-wrap items-center gap-3">
                <button onclick={planungSpeichern}
                        disabled={!naechstesJahr?.eingetragen || planSpeichert
                                  || !planAusEingaben(data.grades, planBudgets, planCounts)}
                        class="px-4 py-2 rounded bg-primary dark:bg-primary-dark text-on-fill text-sm
                               hover:bg-primary/90 dark:hover:bg-primary-dark/90
                               disabled:opacity-50 disabled:cursor-not-allowed">
                    {planSpeichert ? 'Speichert…' : 'Planung speichern'}
                </button>
                <button onclick={() => { for (const g of data.grades) { planBudgets[g.key] = String(g.max_budget_eur); planCounts[g.key] = String(g.user_count); } }}
                        class="knopf-zweit px-4 py-2 rounded text-sm">
                    Auf geltende Beträge zurücksetzen
                </button>
                {#if !naechstesJahr?.eingetragen}
                    <span class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                        Erst den Haushaltsansatz {naechstesJahr?.haushaltsjahr} eintragen.
                    </span>
                {/if}
            </div>
        {/if}

        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-4">
            Spalte "Nutzer (DB)" zeigt nur Nutzer, die sich mindestens einmal angemeldet haben.
            Für die Kostenschätzung tatsächliche Schülerzahl eintragen.
        </p>

        {#if reiter === 'laufend'}
        <div class="mt-4 rounded border border-light-tx-2 dark:border-dark-tx-2 bg-light-ui dark:bg-dark-ui px-4 py-3 text-sm text-light-tx-2 dark:text-dark-tx-2 space-y-1">
            <p><strong class="text-light-tx dark:text-dark-tx">Wirkung einer Budgetänderung:</strong></p>
            <ul class="list-disc list-inside space-y-0.5">
                <li>Das neue Limit gilt sofort für alle bereits angemeldeten Nutzer des Jahrgangs.</li>
                <li>Der bisher verbrauchte Betrag bleibt unverändert — nur die Obergrenze wird angepasst.</li>
                <li>Nutzer, die sich erstmals anmelden, erhalten automatisch das neue Budget.</li>
                <li>
                    Das Budget wird <strong>nicht zurückgesetzt.</strong> Die Obergrenze wächst
                    jede Unterrichtswoche um den eingetragenen Betrag — was in ruhigen Wochen
                    übrig bleibt, steht in dichten Wochen zusätzlich zur Verfügung.
                </li>
                <li>
                    Der Vorsprung ist begrenzt: Die Obergrenze eilt dem Verbrauch höchstens
                    wenige Wochen voraus (<code>vorsprung_wochen</code> in
                    <code>budget_tiers.yaml</code>). Wer ein halbes Jahr nichts nutzt, sammelt
                    kein halbes Jahr an.
                </li>
                {#if wochen}
                    <li>
                        Das Haushaltsjahr hat <strong>{wochen} Unterrichtswochen</strong>
                        (nach <code>school_year.yaml</code>; September bis November geschätzt).
                        Ferienwochen bekommen keine Zuteilung — die Spalte „Max-Kosten im
                        Haushaltsjahr" ist, was die Beträge höchstens kosten.
                    </li>
                {:else}
                    <li class="text-light-re dark:text-dark-re">
                        Die Zahl der Unterrichtswochen ist nicht ermittelbar —
                        <code>school_year.yaml</code> prüfen. Ohne sie fehlt die Jahressumme.
                    </li>
                {/if}
                <li>
                    Zum Schuljahresbeginn startet die Zählung neu; Reste werden nicht
                    ins nächste Schuljahr übernommen.
                </li>
            </ul>
        </div>

        <div class="mt-6">
            <button
                disabled={!isValid || changedGrades.length === 0 || !!data.schreibschutz}
                onclick={() => showConfirm = true}
                class="px-6 py-2 rounded bg-light-ma dark:bg-dark-ma text-light-tx dark:text-dark-tx
                       hover:bg-light-ma/90 dark:hover:bg-dark-ma/90
                       disabled:opacity-50 disabled:cursor-not-allowed
                       transition-colors font-medium"
            >
                Speichern
            </button>
        </div>
        {/if}


        {#if hr}
            <div class="mt-10 rounded border border-light-ui-3 dark:border-dark-ui-3
                        bg-light-bg-2 dark:bg-dark-bg-2 px-4 py-3">
                <h2 class="text-sm font-semibold text-light-tx dark:text-dark-tx mb-2">
                    Hochrechnung aufs Schuljahr
                </h2>
                {#if hr.erwartet_eur == null}
                    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                        Noch keine Unterrichtswoche vergangen — es gibt nichts fortzuschreiben.
                    </p>
                {:else}
                    <p class="text-sm text-light-tx dark:text-dark-tx">
                        Bisher verbraucht: <strong>{eur(hr.verbraucht_eur)}</strong> in
                        {hr.wochen_vergangen} von {hr.wochen_gesamt} Unterrichtswochen.
                        Bei diesem Tempo endet das Schuljahr bei
                        <strong>{eur(hr.erwartet_eur)}</strong>{#if hr.zugeteilt_eur}
                            von {eur(hr.zugeteilt_eur)} zugeteilt<!--
                        -->{#if auslastung != null}{" ("}{auslastung} %){/if}{/if}.
                    </p>
                    {#if !hr.belastbar}
                        <p class="text-sm mt-2 text-light-tx-2 dark:text-dark-tx-2">
                            ⚠️ Erst {hr.wochen_vergangen} Woche(n) Grundlage — eine einzelne
                            Projektwoche verschiebt die Zahl noch erheblich. Ab etwa vier
                            Wochen wird sie belastbar.
                        </p>
                    {:else if auslastung != null && auslastung < 60}
                        <p class="text-sm mt-2 text-light-tx-2 dark:text-dark-tx-2">
                            Es zeichnet sich ab, dass ein erheblicher Teil nicht abfließt.
                            Jetzt lassen sich die Wochenbeträge noch anheben — am
                            Schuljahresende ist der Rest nur noch zu verwalten.
                        </p>
                    {:else if auslastung != null && auslastung > 100}
                        <p class="text-sm mt-2 text-light-re dark:text-dark-re">
                            Bei diesem Tempo wird die Zusage überschritten. Wochenbeträge
                            senken oder den Nutzerkreis prüfen.
                        </p>
                    {/if}
                    <p class="text-xs mt-2 text-light-tx-3 dark:text-dark-tx-3">
                        Lineare Fortschreibung des bisherigen Verbrauchs. Sie kennt keine
                        Saison — Klassenarbeitsphasen und Projekttage schlagen erst durch,
                        wenn sie stattgefunden haben.
                    </p>
                {/if}
            </div>
        {/if}

        {#if zeigbar(data?.verlauf)}
            <BudgetVerlauf verlauf={data.verlauf} />
        {/if}

        {#if data?.system}
            <p class="mt-3 text-sm text-light-tx-2 dark:text-dark-tx-2">
                <strong class="text-light-tx dark:text-dark-tx">System</strong>
                ({SYSTEM_BESCHREIBUNG}) seit Schuljahresbeginn:
                {systemText(data.system.verbraucht_eur, data.system.anfragen)}. Keinem
                Nutzerbudget angerechnet, in Hochrechnung und Verlauf des Schuljahres nicht
                enthalten; im Haushaltsjahr ein eigener Posten.
            </p>
        {/if}



    {/if}

    <SchultopfVerwalten />

    <ZuschlagAufbuchen />
</div>

<!-- Bestaetigungs-Dialog -->
{#if showConfirm}
    <div class="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
        <div class="bg-light-bg dark:bg-dark-bg rounded-lg border
                    border-light-tx-2 dark:border-dark-tx-2
                    p-6 max-w-md w-full mx-4 space-y-4 shadow-xl">
            <div class="flex items-center gap-2">
                <PiggyBank class="w-6 h-6 text-light-tx dark:text-dark-tx" />
                <h2 class="text-xl font-semibold text-light-tx dark:text-dark-tx">Budgets speichern?</h2>
            </div>

            <ul class="list-disc list-inside text-light-tx dark:text-dark-tx">
                {#each changedGrades as g}
                    <li>
                        {g.label}: {g.max_budget_eur.toFixed(2)} € →
                        {parseFloat(editedBudgets[g.key]).toFixed(2)} €
                    </li>
                {/each}
            </ul>

            <p class="text-light-tx dark:text-dark-tx">
                Geschätzte Maximalkosten je Unterrichtswoche: <strong>{eur(totalPeriod())}</strong>
            </p>
            <p class="text-light-tx dark:text-dark-tx">
                Geschätzte Maximalkosten im Haushaltsjahr: <strong>{eur(totalAnnual())}</strong>
                {#if wochen}
                    <span class="text-light-tx-2 dark:text-dark-tx-2">
                        ({wochen} Unterrichtswochen)
                    </span>
                {/if}
            </p>
            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                Änderungen werden sofort auf alle bestehenden Nutzer angewendet.
            </p>

            {#if saveError}<ErrorBanner message={saveError} />{/if}

            <div class="flex gap-3 justify-end">
                <button
                    onclick={confirmSave}
                    disabled={saving}
                    class="px-4 py-2 rounded bg-light-ma dark:bg-dark-ma text-light-tx dark:text-dark-tx
                           hover:bg-light-ma/90 dark:hover:bg-dark-ma/90
                           disabled:opacity-50 disabled:cursor-not-allowed
                           transition-colors font-medium flex items-center gap-2"
                >
                    {#if saving}
                        <LoaderCircle class="w-4 h-4 animate-spin" />
                    {/if}
                    Bestätigen
                </button>
                <button
                    onclick={() => showConfirm = false}
                    disabled={saving}
                    class="px-4 py-2 rounded bg-light-ui dark:bg-dark-ui border border-light-tx-2 dark:border-dark-tx-2
                           text-light-tx dark:text-dark-tx
                           hover:bg-light-ui/80 dark:hover:bg-dark-ui/80
                           disabled:opacity-50 disabled:cursor-not-allowed
                           transition-colors"
                >
                    Abbrechen
                </button>
            </div>
        </div>
    </div>
{/if}
</PageBody>
