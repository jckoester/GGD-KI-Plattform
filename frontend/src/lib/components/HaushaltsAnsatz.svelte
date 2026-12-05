<script>
    // Haushaltsansatz je Haushaltsjahr (0.86, Päckchen AI Teil B, Schritt 1).
    //
    // Drei Posten in Euro: Schüler:innen, Lehrkräfte, System. Eintragen lassen sich das
    // laufende und das nächste Haushaltsjahr; ältere stehen als Archiv da. Der Vorschlag
    // rechnet Wochenbetrag × Personen × Unterrichtswochen (`lib/haushaltsansatz.js`).
    import { onMount } from "svelte";
    import { getBudgetAnsatz, saveBudgetAnsatz } from "$lib/api.js";
    import {
        feldwert,
        jahresStatus,
        summe,
        systemVorschlag,
        vorschlag,
        zahl,
        zeitraumText,
    } from "$lib/haushaltsansatz.js";
    import { betrag } from "$lib/kostendiagramm.js";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import SuccessBanner from "$lib/components/SuccessBanner.svelte";
    import WarningBanner from "$lib/components/WarningBanner.svelte";

    let daten = $state(null);
    let fehler = $state(null);

    let jahr = $state(null); // das Jahr, das gerade bearbeitet wird
    let schueler = $state("");
    let lehrkraefte = $state("");
    let system = $state("");
    let personenSchueler = $state("");
    let personenLehrkraefte = $state("");
    let speichert = $state(false);
    let speicherFehler = $state(null);
    let gespeichert = $state(null);

    let grundlage = $derived(daten?.grundlage);
    let laufend = $derived(daten?.jahre.find((j) => j.haushaltsjahr === daten.laufendes_jahr));
    let gesamt = $derived(summe(schueler, lehrkraefte, system));
    let vorschlagWerte = $derived(vorschlag(grundlage, personenSchueler, personenLehrkraefte));
    let systemZumSchueler = $derived(systemVorschlag(zahl(schueler), grundlage?.system_anteil ?? 0));
    let prozent = $derived(Math.round((grundlage?.system_anteil ?? 0) * 100));

    async function laden() {
        try {
            daten = await getBudgetAnsatz();
        } catch (e) {
            fehler = e.message ?? "Der Haushaltsansatz ließ sich nicht laden.";
        }
    }

    onMount(laden);

    function bearbeiten(j) {
        jahr = j.haushaltsjahr;
        gespeichert = null;
        speicherFehler = null;
        personenSchueler = String(grundlage?.schueler_konten ?? "");
        personenLehrkraefte = String(grundlage?.lehrkraefte_konten ?? "");
        if (j.eingetragen) {
            schueler = feldwert(j.schueler_eur);
            lehrkraefte = feldwert(j.lehrkraefte_eur);
            system = feldwert(j.system_eur);
        } else {
            schueler = lehrkraefte = system = "";
        }
    }

    function vorschlagUebernehmen() {
        if (!vorschlagWerte) return;
        schueler = feldwert(vorschlagWerte.schueler_eur);
        lehrkraefte = feldwert(vorschlagWerte.lehrkraefte_eur);
        system = feldwert(vorschlagWerte.system_eur);
    }

    async function speichern() {
        if (gesamt === null || speichert) return;
        speichert = true;
        speicherFehler = null;
        try {
            await saveBudgetAnsatz(jahr, {
                schueler_eur: zahl(schueler),
                lehrkraefte_eur: zahl(lehrkraefte),
                system_eur: zahl(system),
            });
            gespeichert = `Haushaltsansatz ${jahr} gespeichert.`;
            jahr = null;
            await laden();
        } catch (e) {
            speicherFehler = e.message ?? "Das ließ sich nicht speichern.";
        } finally {
            speichert = false;
        }
    }

    const feld =
        "w-32 px-2 py-1 rounded border border-light-ui-3 dark:border-dark-ui-3 " +
        "bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx text-sm text-right";
    const zelle = "p-3 text-right text-light-tx dark:text-dark-tx";
    const kopf = "p-3 text-light-tx dark:text-dark-tx font-semibold";
</script>

<section class="mt-10 pt-6 border-t border-light-ui-3 dark:border-dark-ui-3">
    <h2 class="text-lg font-semibold text-light-tx dark:text-dark-tx mb-1">Haushaltsansatz</h2>
    <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4 max-w-prose">
        Was die Schule je Haushaltsjahr für die Plattform einplant, in drei Posten. Das
        Haushaltsjahr beginnt im Dezember: Der Verbrauch von Dezember bis November zählt gegen
        den Ansatz des folgenden Kalenderjahres.
    </p>

    {#if fehler}
        <ErrorBanner message={fehler} />
    {:else if daten}
        {#if laufend && !laufend.eingetragen}
            <div class="mb-4">
                <WarningBanner
                    message="Für das laufende Haushaltsjahr {laufend.haushaltsjahr} ist noch kein Ansatz eingetragen."
                />
            </div>
        {/if}
        {#if gespeichert}<div class="mb-4"><SuccessBanner message={gespeichert} /></div>{/if}

        <div class="bg-light-ui dark:bg-dark-ui rounded-lg border border-light-ui-3 dark:border-dark-ui-3 overflow-x-auto">
            <table class="w-full text-sm">
                <thead class="text-left border-b border-light-ui-3 dark:border-dark-ui-3">
                    <tr>
                        <th class={kopf}>Haushaltsjahr</th>
                        <th class="{kopf} text-right">Schüler:innen</th>
                        <th class="{kopf} text-right">Lehrkräfte</th>
                        <th class="{kopf} text-right">System</th>
                        <th class="{kopf} text-right">Summe</th>
                        <th class="p-3"><span class="sr-only">Aktion</span></th>
                    </tr>
                </thead>
                <tbody>
                    {#each daten.jahre as j (j.haushaltsjahr)}
                        <tr class="border-t border-light-ui-3 dark:border-dark-ui-3 first:border-t-0">
                            <td class="p-3 text-light-tx dark:text-dark-tx">
                                <span class="font-medium">{j.haushaltsjahr}</span>
                                <span class="text-light-tx-3 dark:text-dark-tx-3">
                                    · {jahresStatus(j.haushaltsjahr, daten.laufendes_jahr)}
                                </span>
                                <div class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    {zeitraumText(j.von, j.bis)}
                                </div>
                            </td>
                            {#if j.eingetragen}
                                <td class={zelle}>{betrag(j.schueler_eur)}</td>
                                <td class={zelle}>{betrag(j.lehrkraefte_eur)}</td>
                                <td class={zelle}>{betrag(j.system_eur)}</td>
                                <td class="{zelle} font-semibold">{betrag(j.summe_eur)}</td>
                            {:else}
                                <td colspan="4" class="p-3 text-right text-light-tx-3 dark:text-dark-tx-3">
                                    nicht eingetragen
                                </td>
                            {/if}
                            <td class="p-3 text-right">
                                {#if j.bearbeitbar}
                                    <button
                                        onclick={() => bearbeiten(j)}
                                        class="knopf-zweit px-3 py-1 rounded text-sm"
                                    >
                                        {j.eingetragen ? "Ändern" : "Eintragen"}
                                    </button>
                                {/if}
                            </td>
                        </tr>
                    {/each}
                </tbody>
            </table>
        </div>

        {#if jahr !== null}
            <div class="mt-4 rounded-lg border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2 p-4">
                <h3 class="text-base font-semibold text-light-tx dark:text-dark-tx mb-3">
                    Haushaltsjahr {jahr}
                </h3>

                <div class="grid gap-3 sm:grid-cols-3 mb-3">
                    <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                        Schüler:innen (€)
                        <input bind:value={schueler} inputmode="decimal" class="{feld} block mt-1" />
                    </label>
                    <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                        Lehrkräfte (€)
                        <input bind:value={lehrkraefte} inputmode="decimal" class="{feld} block mt-1" />
                    </label>
                    <label class="text-sm text-light-tx-2 dark:text-dark-tx-2">
                        System (€)
                        <input bind:value={system} inputmode="decimal" class="{feld} block mt-1" />
                        {#if systemZumSchueler !== null}
                            <button
                                type="button"
                                onclick={() => (system = feldwert(systemZumSchueler))}
                                class="block mt-1 text-xs text-light-bl dark:text-dark-bl hover:underline"
                            >
                                {prozent} % des Schüleransatzes: {betrag(systemZumSchueler)}
                            </button>
                        {/if}
                    </label>
                </div>
                <p class="text-sm text-light-tx dark:text-dark-tx mb-4">
                    Summe: <strong>{gesamt === null ? "—" : betrag(gesamt)}</strong>
                </p>

                <details class="mb-4 text-sm">
                    <summary class="cursor-pointer text-light-tx dark:text-dark-tx">
                        Vorschlag aus den Wochenbeträgen
                    </summary>
                    <div class="mt-2 space-y-2 text-light-tx-2 dark:text-dark-tx-2">
                        {#if !grundlage?.unterrichtswochen}
                            <p class="text-light-re dark:text-dark-re">
                                Die Zahl der Unterrichtswochen ist nicht ermittelbar —
                                <code>school_year.yaml</code> prüfen.
                            </p>
                        {:else}
                            <p>
                                Wochenbetrag × Personen × {grundlage.unterrichtswochen}
                                Unterrichtswochen. Vorbelegt sind die angemeldeten Konten; trag
                                ein, wie viele es im Haushaltsjahr voraussichtlich sind.
                            </p>
                            <div class="flex flex-wrap gap-4">
                                <label>
                                    Schüler:innen
                                    <input bind:value={personenSchueler} inputmode="numeric"
                                           class="w-24 px-2 py-1 rounded border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg dark:bg-dark-bg text-light-tx dark:text-dark-tx text-right ml-1" />
                                    <span class="text-xs">à Ø {betrag(grundlage.schueler_wochenbetrag_eur)}</span>
                                </label>
                                <label>
                                    Lehrkräfte
                                    <input bind:value={personenLehrkraefte} inputmode="numeric"
                                           class="w-24 px-2 py-1 rounded border border-light-ui-3 dark:border-dark-ui-3 bg-light-bg dark:bg-dark-bg text-light-tx dark:text-dark-tx text-right ml-1" />
                                    <span class="text-xs">à {betrag(grundlage.lehrkraefte_wochenbetrag_eur)}</span>
                                </label>
                            </div>
                            {#if vorschlagWerte}
                                <p>
                                    Schüler:innen {betrag(vorschlagWerte.schueler_eur)} · Lehrkräfte
                                    {betrag(vorschlagWerte.lehrkraefte_eur)} · System ({prozent} %)
                                    {betrag(vorschlagWerte.system_eur)}
                                </p>
                                <button
                                    type="button"
                                    onclick={vorschlagUebernehmen}
                                    class="knopf-zweit px-3 py-1 rounded text-sm"
                                >
                                    Vorschlag übernehmen
                                </button>
                            {:else}
                                <p>Personenzahlen als ganze Zahlen eintragen.</p>
                            {/if}
                        {/if}
                    </div>
                </details>

                {#if speicherFehler}<ErrorBanner message={speicherFehler} />{/if}

                <div class="flex gap-3">
                    <button
                        onclick={() => (jahr = null)}
                        disabled={speichert}
                        class="knopf-zweit px-4 py-2 rounded text-sm disabled:opacity-50"
                    >
                        Abbrechen
                    </button>
                    <button
                        onclick={speichern}
                        disabled={gesamt === null || speichert}
                        class="px-4 py-2 rounded bg-primary dark:bg-primary-dark text-on-fill text-sm
                               hover:bg-primary/90 dark:hover:bg-primary-dark/90
                               disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                        {speichert ? "Speichert…" : "Speichern"}
                    </button>
                </div>
            </div>
        {/if}
    {/if}
</section>
