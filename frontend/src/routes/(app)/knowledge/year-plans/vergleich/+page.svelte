<script>
    /**
     * Die Varianten einer Stufe und eines Schuljahrs gegenübergestellt (BJ, Schritt 4b). Zeilen sind die
     * Kapitel, Spalten die Varianten; eine Zeile ist hervorgehoben, wenn sich die Varianten dort
     * unterscheiden. Nur lesend. Aufruf mit `?fach=&stufe=&schuljahr=`.
     */
    import { goto } from '$app/navigation'
    import { page } from '$app/stores'
    import { getVerlaufsplaene, getVerlaufsplan } from '$lib/api.js'
    import { vergleich } from '$lib/verlaufsplan.js'
    import { pageTitle } from '$lib/stores/pageTitle.js'
    import { user, userHasAnyRole } from '$lib/stores/user.js'
    import PageBody from '$lib/components/PageBody.svelte'
    import ZurueckLink from '$lib/components/ZurueckLink.svelte'
    import LoadingBanner from '$lib/components/LoadingBanner.svelte'
    import ErrorBanner from '$lib/components/ErrorBanner.svelte'
    import InfoBanner from '$lib/components/InfoBanner.svelte'

    pageTitle.set('Varianten im Vergleich')

    $effect(() => {
        if ($user && !userHasAnyRole($user, ['teacher', 'admin'])) goto('/chat')
    })

    const fach = $derived(Number($page.url.searchParams.get('fach')))
    const stufe = $derived(Number($page.url.searchParams.get('stufe')))
    const schuljahr = $derived($page.url.searchParams.get('schuljahr') ?? '')

    let daten = $state(null)
    let fehler = $state(null)
    let laedt = $state(true)

    $effect(() => {
        const f = fach, s = stufe, j = schuljahr
        laedt = true
        fehler = null
        getVerlaufsplaene(f)
            .then(async (liste) => {
                const treffer = liste.plaene.filter((p) => p.stufe === s && p.schuljahr === j)
                const volle = await Promise.all(treffer.map((p) => getVerlaufsplan(p.id)))
                // Die Gruppenzahl kommt aus der Liste, die Lage aus dem vollen Plan
                const mitZahl = volle.map((v) => ({ ...v, gruppen: treffer.find((t) => t.id === v.id)?.gruppen ?? null }))
                mitZahl.sort((a, b) => (b.standard - a.standard) || (a.variante ?? '').localeCompare(b.variante ?? '', 'de'))
                daten = { plaene: mitZahl, ergebnis: vergleich(mitZahl), fach: volle[0]?.fach ?? '' }
            })
            .catch((e) => (fehler = e.message))
            .finally(() => (laedt = false))
    })

    const zurueck = $derived(`/knowledge/year-plans?fach=${fach}`)
    const ueberschrift = $derived(daten ? `${daten.fach} · Klasse ${stufe} · ${schuljahr}` : '')
    function verplant(s) {
        let t = `${s.belegt ?? '–'}`
        if (s.unterrichtswochen != null) t += ` von ${s.unterrichtswochen}`
        if (s.frei) t += ` · ${s.frei} frei`
        return t
    }
    const feld = 'px-3 py-2 text-left align-top'
    const zelle = 'px-3 py-2 align-top'
</script>

<svelte:head><title>Varianten im Vergleich</title></svelte:head>

<PageBody breit>
    <ZurueckLink href={zurueck} label="Jahresverlaufspläne" />
    <h1 class="text-2xl font-semibold text-light-tx dark:text-dark-tx">Varianten im Vergleich</h1>
    {#if ueberschrift}<p class="text-sm text-light-tx-2 dark:text-dark-tx-2 mt-1 mb-5">{ueberschrift}</p>{/if}

    {#if laedt}
        <LoadingBanner message="Varianten werden geladen…" />
    {:else if fehler}
        <ErrorBanner message={fehler} />
    {:else if daten && daten.plaene.length < 2}
        <InfoBanner message="Für diese Stufe und dieses Schuljahr gibt es nur eine Variante. Es gibt nichts zu vergleichen." />
    {:else if daten}
        <!-- Kennzahlen je Variante -->
        <div class="overflow-x-auto mb-8">
            <table class="w-full text-sm">
                <thead>
                    <tr class="text-left text-light-tx-2 dark:text-dark-tx-2 border-b border-light-ui-3 dark:border-dark-ui-3">
                        <th class={feld}></th>
                        {#each daten.ergebnis.spalten as s (s.id)}
                            <th class={feld}>
                                <a href="/knowledge/year-plans/{s.id}" class="font-semibold underline text-light-tx dark:text-dark-tx">{s.name}</a>
                            </th>
                        {/each}
                    </tr>
                </thead>
                <tbody class="text-light-tx dark:text-dark-tx">
                    <tr class="border-b border-light-ui-2 dark:border-dark-ui-2">
                        <td class={feld}>Status</td>
                        {#each daten.ergebnis.spalten as s (s.id)}<td class={zelle}>{s.status === 'draft' ? 'Entwurf' : 'beschlossen'}</td>{/each}
                    </tr>
                    <tr class="border-b border-light-ui-2 dark:border-dark-ui-2">
                        <td class={feld}>Gruppen</td>
                        {#each daten.ergebnis.spalten as s (s.id)}<td class={zelle}>{s.gruppen ?? '–'}</td>{/each}
                    </tr>
                    <tr class="border-b border-light-ui-2 dark:border-dark-ui-2">
                        <td class={feld}>Wochen verplant</td>
                        {#each daten.ergebnis.spalten as s (s.id)}
                            <td class={zelle}>{verplant(s)}</td>
                        {/each}
                    </tr>
                </tbody>
            </table>
        </div>

        <!-- Kapitel je Variante -->
        <div class="overflow-x-auto">
            <table class="w-full text-sm">
                <thead>
                    <tr class="text-left text-light-tx-2 dark:text-dark-tx-2 border-b border-light-ui-3 dark:border-dark-ui-3">
                        <th class={feld}>Kapitel</th>
                        {#each daten.ergebnis.spalten as s (s.id)}<th class={feld}>{s.name}</th>{/each}
                    </tr>
                </thead>
                <tbody class="text-light-tx dark:text-dark-tx">
                    {#each daten.ergebnis.zeilen as z (z.kapitelId ?? 'ohne')}
                        <tr class="border-b border-light-ui-2 dark:border-dark-ui-2 align-top {z.gleich ? '' : 'bg-light-bg-2 dark:bg-dark-bg-2'}"
                            data-unterschied={z.gleich ? null : 'ja'}>
                            <td class={feld}>{z.titel}</td>
                            {#each z.zellen as c, i (i)}
                                <td class={zelle}>
                                    {#if c}
                                        Wochen {c.wochen}{#if c.zeitraum}<div class="text-xs text-light-tx-2 dark:text-dark-tx-2">{c.zeitraum}</div>{/if}
                                    {:else}
                                        <span class="text-light-tx-3 dark:text-dark-tx-3">–</span>
                                    {/if}
                                </td>
                            {/each}
                        </tr>
                    {/each}
                </tbody>
            </table>
        </div>
        <p class="mt-3 text-xs text-light-tx-2 dark:text-dark-tx-2">
            Hervorgehoben sind Kapitel, bei denen sich die Varianten unterscheiden: Wochen, Zeitraum oder die Angabe, ob das Kapitel vorkommt.
        </p>
    {/if}
</PageBody>
