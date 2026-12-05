<script>
    // Wochenbeträge je Jahrgang und für Lehrkräfte, in zwei Blöcken mit der Zeile
    // „Verfügbar laut Ansatz“ (0.86, Päckchen AI Teil B): Was der Posten des Haushaltsjahres
    // je Unterrichtswoche hergibt, gegen das, was die eingetragenen Beträge brauchen.
    // Gerechnet wird mit der geschätzten Nutzerzahl; nichts davon wird hier gespeichert.
    import { verfuegbar } from "$lib/haushaltsansatz.js";
    import { betrag } from "$lib/kostendiagramm.js";

    /**
     * grades: Zeilen aus `GET /admin/budgets/grades`; budgets, counts: Eingaben je `key`
     * (Text, bindbar); jahr: das Haushaltsjahr aus `GET /admin/budgets/ansatz`.
     */
    let { grades, budgets = $bindable(), counts = $bindable(), jahr } = $props();

    let wochen = $derived(jahr?.unterrichtswochen ?? null);
    let schueler = $derived(grades.filter((g) => g.grade !== null));
    let lehrkraefte = $derived(grades.filter((g) => g.grade === null));

    function jeWoche(key) {
        const b = parseFloat(budgets[key] || "0");
        const n = parseInt(counts[key] || "0", 10);
        return isFinite(b) && isFinite(n) ? b * n : 0;
    }

    function summe(zeilen) {
        return zeilen.reduce((s, g) => s + jeWoche(g.key), 0);
    }

    function imJahr(x) {
        return wochen ? x * wochen : null;
    }

    let vSchueler = $derived(verfuegbar(jahr?.eingetragen ? jahr.schueler_eur : null, wochen, summe(schueler)));
    let vLehrkraefte = $derived(verfuegbar(jahr?.eingetragen ? jahr.lehrkraefte_eur : null, wochen, summe(lehrkraefte)));

    const th = "p-3 text-light-tx dark:text-dark-tx font-semibold";
    const td = "p-3 text-light-tx dark:text-dark-tx";
    const zahl = "p-3 text-right text-light-tx dark:text-dark-tx tabular-nums";
    const eingabe =
        "rounded border border-light-ui-4 dark:border-dark-ui-3 bg-light-bg dark:bg-dark-bg " +
        "text-light-tx dark:text-dark-tx px-2 py-1 text-sm text-right";
</script>

{#snippet zeile(g)}
    <tr class="border-t border-light-ui-3 dark:border-dark-ui-3">
        <td class={td}>{g.label}</td>
        <td class="p-3">
            <input type="number" min="0.01" step="0.01" bind:value={budgets[g.key]}
                   aria-label="Budget je Unterrichtswoche, {g.label}" class="w-24 {eingabe}" />
        </td>
        <td class="p-3 text-center text-light-tx-2 dark:text-dark-tx-2">{g.user_count}</td>
        <td class="p-3">
            <input type="number" min="0" step="1" bind:value={counts[g.key]}
                   aria-label="Geschätzte Nutzerzahl, {g.label}" class="w-20 {eingabe}" />
        </td>
        <td class={zahl}>{betrag(jeWoche(g.key))}</td>
        <td class={zahl}>{betrag(imJahr(jeWoche(g.key)))}</td>
    </tr>
{/snippet}

{#snippet verfuegbarZeile(v, titel)}
    <tr class="bg-light-bg-2 dark:bg-dark-bg-2 text-sm">
        <td colspan="4" class="p-3 text-light-tx-2 dark:text-dark-tx-2">
            Verfügbar laut Ansatz {jahr?.haushaltsjahr} ({titel})
            {#if v}
                · {v.rest >= 0 ? "Rest" : "überschritten um"}
                <strong class={v.rest >= 0 ? "text-light-gr dark:text-dark-gr" : "text-light-re dark:text-dark-re"}>
                    {betrag(Math.abs(v.rest))}
                </strong>
            {:else if !jahr?.eingetragen}
                · kein Ansatz eingetragen
            {/if}
        </td>
        <td class="p-3 text-right text-light-tx-2 dark:text-dark-tx-2 tabular-nums">{betrag(v?.jeWoche)}</td>
        <td class="p-3 text-right text-light-tx-2 dark:text-dark-tx-2 tabular-nums">{betrag(v?.jahr)}</td>
    </tr>
{/snippet}

<div class="bg-light-ui dark:bg-dark-ui rounded-lg border border-light-ui-3 dark:border-dark-ui-3 overflow-x-auto">
    <table class="w-full border-collapse">
        <thead class="text-left">
            <tr>
                <th class={th}>Jahrgang/Rolle</th>
                <th class={th}>Budget je Unterrichtswoche (€)</th>
                <th class="{th} text-center">Nutzer (DB)</th>
                <th class={th}>Geschätzte Nutzerzahl</th>
                <th class="{th} text-right">Max-Kosten je Woche</th>
                <th class="{th} text-right">
                    Max-Kosten im Haushaltsjahr{#if wochen}<span class="block text-xs font-normal text-light-tx-2 dark:text-dark-tx-2">{wochen} Unterrichtswochen</span>{/if}
                </th>
            </tr>
        </thead>
        <tbody>
            <tr class="border-t-2 border-light-ui-3 dark:border-dark-ui-3">
                <th colspan="6" class="p-3 pb-1 text-left text-sm font-semibold text-light-tx-2 dark:text-dark-tx-2">
                    Schüler:innen
                </th>
            </tr>
            {#each schueler as g (g.key)}{@render zeile(g)}{/each}
            <tr class="border-t border-light-ui-3 dark:border-dark-ui-3 font-semibold">
                <td colspan="4" class={td}>Summe Schüler:innen</td>
                <td class={zahl}>{betrag(summe(schueler))}</td>
                <td class={zahl}>{betrag(imJahr(summe(schueler)))}</td>
            </tr>
            {@render verfuegbarZeile(vSchueler, "Schülerposten")}

            <tr class="border-t-2 border-light-ui-3 dark:border-dark-ui-3">
                <th colspan="6" class="p-3 pb-1 text-left text-sm font-semibold text-light-tx-2 dark:text-dark-tx-2">
                    Lehrkräfte
                </th>
            </tr>
            {#each lehrkraefte as g (g.key)}{@render zeile(g)}{/each}
            {@render verfuegbarZeile(vLehrkraefte, "Lehrkräfteposten")}

            <tr class="font-semibold border-t-2 border-light-ui-3 dark:border-dark-ui-3">
                <td colspan="4" class={td}>Gesamt (ohne System)</td>
                <td class={zahl}>{betrag(summe(grades))}</td>
                <td class={zahl}>{betrag(imJahr(summe(grades)))}</td>
            </tr>
        </tbody>
    </table>
</div>
