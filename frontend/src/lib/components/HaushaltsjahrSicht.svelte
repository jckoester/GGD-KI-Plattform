<script>
    // Haushaltsjahr-Sicht (0.86, Päckchen AI Teil B, Schritt 2): Verbrauch Dezember–November
    // je Posten gegen den Ansatz, linear hochgerechnet, mit Zusage und Höchstfall (E21) und den
    // Systemkosten nach Zweck (E22). Texte und Hinweise in `lib/haushaltsansatz.js`.
    import { getHaushaltsjahr } from "$lib/api.js";
    import {
        POSTEN_NAME,
        ZWECK_NAME,
        grundlagenText,
        bremsText,
        hinweise,
        waechterText,
        zeitraumText,
    } from "$lib/haushaltsansatz.js";
    import { betrag } from "$lib/kostendiagramm.js";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import InfoBanner from "$lib/components/InfoBanner.svelte";
    import WarningBanner from "$lib/components/WarningBanner.svelte";

    /** Zählt hoch, wenn der Ansatz gespeichert wurde — dann neu laden. */
    let { stand = 0 } = $props();

    let sicht = $state(null);
    let fehler = $state(null);

    $effect(() => {
        stand; // Abhängigkeit
        getHaushaltsjahr()
            .then((s) => {
                sicht = s;
                fehler = null;
            })
            .catch((e) => (fehler = e.message ?? "Die Haushaltsjahr-Sicht ließ sich nicht laden."));
    });

    let liste = $derived(hinweise(sicht));
    const kopf = "p-3 font-semibold text-light-tx dark:text-dark-tx";
    const zahl = "p-3 text-right text-light-tx dark:text-dark-tx tabular-nums";
</script>

<section class="mt-6">
    {#if fehler}
        <h3 class="text-base font-semibold text-light-tx dark:text-dark-tx mb-3">Verbrauch im Haushaltsjahr</h3>
        <ErrorBanner message={fehler} />
    {:else if sicht}
        <h3 class="text-base font-semibold text-light-tx dark:text-dark-tx mb-1">
            Verbrauch im Haushaltsjahr {sicht.haushaltsjahr}
        </h3>
        <p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mb-4">
            {zeitraumText(sicht.von, sicht.bis)} · Verbrauch gegen den Haushaltsansatz
        </p>

        {#each liste as h, i (i)}
            <div class="mb-3">
                {#if h.art === "warnung"}<WarningBanner message={h.text} />{:else}<InfoBanner message={h.text} />{/if}
            </div>
        {/each}

        <div class="bg-light-ui dark:bg-dark-ui rounded-lg border border-light-ui-3 dark:border-dark-ui-3 overflow-x-auto">
            <table class="w-full text-sm">
                <thead class="text-left border-b border-light-ui-3 dark:border-dark-ui-3">
                    <tr>
                        <th class={kopf}>Posten</th>
                        <th class="{kopf} text-right">Ansatz</th>
                        <th class="{kopf} text-right">Verbraucht</th>
                        <th class="{kopf} text-right">Hochrechnung</th>
                        <th class="{kopf} text-right">Zusage</th>
                        <th class="{kopf} text-right">Höchstfall</th>
                    </tr>
                </thead>
                <tbody>
                    {#each sicht.posten as p (p.posten)}
                        <tr class="border-t border-light-ui-3 dark:border-dark-ui-3 first:border-t-0
                                   {p.posten === 'summe' ? 'font-semibold border-t-2' : ''}">
                            <td class="p-3 text-light-tx dark:text-dark-tx">{POSTEN_NAME[p.posten]}</td>
                            <td class={zahl}>{betrag(p.ansatz_eur)}</td>
                            <td class={zahl}>{betrag(p.verbraucht_eur)}</td>
                            <td class="{zahl} {p.ueber_ansatz ? 'text-light-re dark:text-dark-re' : ''}">
                                {betrag(p.erwartet_eur)}
                            </td>
                            <td class={zahl}>{betrag(p.zusage_eur)}</td>
                            <td class="{zahl} {p.hoechstfall_ueber_ansatz ? 'text-light-re dark:text-dark-re' : ''}">
                                {betrag(p.hoechstfall_eur)}
                            </td>
                        </tr>
                    {/each}
                </tbody>
            </table>
        </div>

        <p class="text-xs mt-2 text-light-tx-2 dark:text-dark-tx-2">
            {grundlagenText(sicht)}
            {#if !sicht.belastbar && sicht.wochen_vergangen}
                Die Hochrechnung beruht erst auf wenigen Wochen und ist noch unsicher.
            {/if}
        </p>
        <p class="text-xs mt-1 text-light-tx-3 dark:text-dark-tx-3">
            Zusage: Wochenbeträge × Konten × Unterrichtswochen. Höchstfall: dazu der volle
            Vorsprung von {sicht.vorsprung_wochen} Wochen. System: {Math.round(sicht.system_anteil * 100)} %
            des Schülerpostens. Eine Woche zählt zu dem Haushaltsjahr, in dem ihr Montag liegt.
        </p>

        {#if sicht.bremse.length}
            <h4 class="text-sm font-semibold text-light-tx dark:text-dark-tx mt-4 mb-1">
                Haushaltsbremse
            </h4>
            <ul class="text-sm space-y-0.5">
                {#each sicht.bremse as b (b.topf)}
                    <li class={b.gebremst ? "text-light-re dark:text-dark-re" : "text-light-tx-2 dark:text-dark-tx-2"}>
                        {bremsText(b, betrag)}
                        {#if b.eingetragen}
                            <span class="text-xs text-light-tx-3 dark:text-dark-tx-3">
                                (Posten {betrag(b.posten_eur)}, verbraucht {betrag(b.verbraucht_eur)},
                                noch zugesagt {betrag(b.ausstehend_eur)})
                            </span>
                        {/if}
                    </li>
                {/each}
            </ul>
            <p class="text-xs mt-1 text-light-tx-3 dark:text-dark-tx-3 max-w-prose">
                Gebremst werden nur Nachschläge aus dem Schultopf; die Wochenbeträge laufen weiter.
                Bei den Schüler:innen zählen Systemposten und Systemverbrauch mit. Schon zugeteilte,
                noch nicht verbrauchte Guthaben sind nicht eingerechnet.
            </p>
        {/if}

        {#if sicht.waechter}
            <h4 class="text-sm font-semibold text-light-tx dark:text-dark-tx mt-4 mb-1">Wächter</h4>
            <p class="text-sm {sicht.waechter.verletzt && sicht.waechter.eingetragen ? 'text-light-re dark:text-dark-re' : 'text-light-tx-2 dark:text-dark-tx-2'}">
                {waechterText(sicht.waechter)}
            </p>
            {#if sicht.waechter.eingetragen}
                <ul class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-1 space-y-0.5">
                    {#each sicht.waechter.toepfe as t (t.topf)}
                        <li class={t.verletzt ? "text-light-re dark:text-dark-re" : ""}>
                            {POSTEN_NAME[t.topf]}: {betrag(t.zusagen_eur)} zugesagt
                            (verbraucht {betrag(t.verbraucht_eur)}, offen {betrag(t.offen_eur)},
                            künftig {betrag(t.ausstehend_eur)}, Topf {betrag(t.topf_eur)})
                            gegen {betrag(t.posten_eur)}
                        </li>
                    {/each}
                </ul>
            {/if}
        {/if}

        {#if sicht.system_zwecke.length}
            <h4 class="text-sm font-semibold text-light-tx dark:text-dark-tx mt-4 mb-1">
                Systemkosten nach Zweck
            </h4>
            <ul class="text-sm text-light-tx-2 dark:text-dark-tx-2 space-y-0.5">
                {#each sicht.system_zwecke as z (z.zweck)}
                    <li>
                        {ZWECK_NAME[z.zweck] ?? z.zweck}: {betrag(z.verbraucht_eur)} in
                        {z.anfragen.toLocaleString("de-DE")} Anfragen
                    </li>
                {/each}
            </ul>
        {/if}
    {/if}
</section>
