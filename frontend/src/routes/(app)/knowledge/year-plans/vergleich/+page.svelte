<script>
    /**
     * Die Varianten einer Stufe und eines Schuljahrs gegenübergestellt (BJ, Schritt 4b). Zeilen sind die
     * Kapitel, Spalten die Varianten; eine Zeile ist hervorgehoben, wenn sich die Varianten dort
     * unterscheiden. Nur lesend. Aufruf mit `?fach=&stufe=&schuljahr=`.
     */
    import { goto } from '$app/navigation'
    import { page } from '$app/stores'
    import { getVerlaufsplaene, getVerlaufsplan } from '$lib/api.js'
    import { jahresablauf } from '$lib/verlaufsplan.js'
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
                daten = { plaene: mitZahl, ergebnis: jahresablauf(mitZahl), fach: volle[0]?.fach ?? '' }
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
    // Ein Raster für Kennzahlen und Jahresablauf, damit die Spalten übereinanderstehen
    const raster = $derived(`grid-template-columns: 7rem repeat(${daten?.ergebnis.spalten.length ?? 1}, minmax(9rem, 1fr))`)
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
        <!-- Kennzahlen je Variante, im selben Raster wie der Jahresablauf -->
        <div class="overflow-x-auto mb-8">
        <div class="min-w-max" style={raster}>
            <div class="grid border-b border-light-ui-3 dark:border-dark-ui-3" style={raster}>
                <div class="px-2 py-1"></div>
                {#each daten.ergebnis.spalten as s (s.id)}
                    <div class="px-2 py-1 text-sm font-semibold text-light-tx dark:text-dark-tx">
                        <a href="/knowledge/year-plans/{s.id}" class="underline">{s.name}</a>
                    </div>
                {/each}
            </div>
            {#each [
                ['Status', (s) => (s.status === 'draft' ? 'Entwurf' : 'beschlossen')],
                ['Gruppen', (s) => s.gruppen ?? '–'],
                ['Wochen verplant', (s) => verplant(s)],
            ] as [bezeichnung, wert] (bezeichnung)}
                <div class="grid border-b border-light-ui-2 dark:border-dark-ui-2 text-sm text-light-tx dark:text-dark-tx" style={raster}>
                    <div class="px-2 py-1 text-light-tx-2 dark:text-dark-tx-2">{bezeichnung}</div>
                    {#each daten.ergebnis.spalten as s (s.id)}
                        <div class="px-2 py-1">{wert(s)}</div>
                    {/each}
                </div>
            {/each}
        </div>
        </div>

        <!-- Jahresablauf: Kalenderwochen von oben nach unten, je Variante eine Spalte -->
        {#if daten.ergebnis.wochen.length}
            <div class="overflow-x-auto">
                <div class="min-w-max">
                    <div class="grid border-b border-light-ui-3 dark:border-dark-ui-3 text-light-tx-2 dark:text-dark-tx-2" style={raster}>
                        <div class="px-2 py-1 text-xs">Woche</div>
                        {#each daten.ergebnis.spalten as s (s.id)}
                            <div class="px-2 py-1 text-sm font-semibold text-light-tx dark:text-dark-tx">{s.name}</div>
                        {/each}
                    </div>
                    {#each daten.ergebnis.wochen as w (w.nr)}
                        <div class="grid border-b border-light-ui-2 dark:border-dark-ui-2 {w.unterschied ? 'border-l-4 border-primary dark:border-primary-dark' : ''}"
                             style={raster}
                             data-unterschied={w.unterschied ? 'ja' : null}>
                            <div class="px-2 py-1 text-xs text-light-tx-2 dark:text-dark-tx-2">
                                {w.kw}
                            </div>
                            {#each w.zellen as c, i (i)}
                                <div class="px-2 py-1 text-xs min-h-[1.75rem] {c?.puffer ? 'bg-light-bg-2 dark:bg-dark-bg-2 italic text-light-tx-2 dark:text-dark-tx-2' : 'text-light-tx dark:text-dark-tx'}"
                                     style={c?.farbe ? `background-color: ${c.farbe}` : ''}>
                                    {#if c?.start}<span class="font-semibold">{c.titel}</span>{:else if !c}<span class="text-light-tx-3 dark:text-dark-tx-3">–</span>{/if}
                                </div>
                            {/each}
                        </div>
                        {#if daten.ergebnis.ferien[w.nr]}
                            <div class="planner-ferien-band rounded-sm px-2 py-1 text-xs mb-px">
                                {daten.ergebnis.ferien[w.nr].join(', ')}
                            </div>
                        {/if}
                    {/each}
                </div>
            </div>
            <p class="mt-3 text-xs text-light-tx-2 dark:text-dark-tx-2">
                Jede Zeile ist eine Kalenderwoche. Der Balken am linken Rand markiert Wochen, in denen die Varianten verschiedene Abschnitte haben oder eine von ihnen dort frei ist.
            </p>
        {:else}
            <InfoBanner message="Für dieses Schuljahr liegt der Kalender der Schule noch nicht vor. Ohne Kalender lässt sich der Ablauf nicht nach Wochen zeigen." />
        {/if}
    {/if}
</PageBody>
