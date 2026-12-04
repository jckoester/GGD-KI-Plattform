<script>
    import { page } from '$app/stores';
    import { sichtbareHilfe, inGruppen } from '$lib/help-nav.js';
    import { user } from '$lib/stores/user.js';
    import { ArrowUp, ChevronDown, ChevronRight, ListTree, Menu, Search } from '@lucide/svelte';
    import { suchbestand, suche, sinnTreffer, SINN_AB_WENIGER_ALS } from '$lib/hilfe_suche.js';
    import { holeHilfeNachSinn } from '$lib/api.js';
    import { afterNavigate, goto } from '$app/navigation';
    import { tick } from 'svelte';
    import { abschnitteDerSeite } from '$lib/help-abschnitte.js';
    import InfoBanner from '$lib/components/InfoBanner.svelte';

    let { children } = $props();

    let tocOpen = $state(false);

    // ⚠️ **Gefiltert, nicht gesperrt** (Entscheidung Jan, 26.09.2026). Eine Schülerin,
    // die „Schulcurriculum" und „Stundenplan übernehmen" im Verzeichnis sieht, sucht
    // nach Funktionen, die es für sie nicht gibt. Wer den Pfad kennt, liest die Seite
    // trotzdem — die eine Ausnahme steht in `help-nav.js` als `geschuetzt`.
    const verzeichnis = $derived(sichtbareHilfe($user?.roles));
    // Zwischenüberschriften (BN, 0.82); leere Gruppen fallen durch den Filter weg.
    const gruppen = $derived(inGruppen(verzeichnis));

    // Sprungmarken der aktuellen Seite (BN Schritt 3, E3: nur `##`).
    const aktuell = $derived(verzeichnis.find((e) => e.path === $page.url.pathname));
    const abschnitte = $derived(aktuell ? abschnitteDerSeite(aktuell.file) : []);

    // Markiert wird die letzte `##`, die oben schon durch ist. Ein Link aus dem Chat auf eine
    // `###` landet so von selbst bei ihrer `##`. Ganz unten zählt die letzte, auch wenn sie
    // zu kurz ist, um nach oben zu kommen.
    let hauptteil = $state();
    let aktiv = $state('');

    function markiere() {
        if (!hauptteil) return;
        const koepfe = [...hauptteil.querySelectorAll('.prose h2[id]')];
        const grenze = hauptteil.getBoundingClientRect().top + 96;
        let id = '';
        for (const h of koepfe) {
            if (h.getBoundingClientRect().top > grenze) break;
            id = h.id;
        }
        const unten = hauptteil.scrollTop + hauptteil.clientHeight >= hauptteil.scrollHeight - 4;
        if (unten && hauptteil.scrollTop > 0 && koepfe.length) id = koepfe.at(-1).id;
        aktiv = id;
        // „nach oben“ erst, wenn mehr als eine Bildschirmhöhe gescrollt ist (BN Schritt 4).
        nachObenZeigen = hauptteil.scrollTop > hauptteil.clientHeight;
    }

    let nachObenZeigen = $state(false);

    // Die Hilfe scrollt in `<main>`, nicht im Fenster. SvelteKit setzt bei einem Seitenwechsel
    // nur das Fenster nach oben; ohne das hier bliebe die neue Seite auf der Höhe der alten
    // stehen. Mit Anker springt SvelteKit selbst an die Stelle (`scrollIntoView`).
    afterNavigate(({ from, to }) => {
        if (!hauptteil || to?.url.hash) return;
        if (from?.url.pathname === to?.url.pathname) return;
        hauptteil.scrollTop = 0;
    });

    function nachOben() {
        const ruhig = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
        hauptteil?.scrollTo({ top: 0, behavior: ruhig ? 'auto' : 'smooth' });
    }

    // Schmale Bildschirme: zwei Klappmenüs nebeneinander, höchstens eins offen.
    let abschnitteOffen = $state(false);

    let geplant = false;
    function beimScrollen() {
        if (geplant) return;
        geplant = true;
        requestAnimationFrame(() => {
            geplant = false;
            markiere();
        });
    }

    $effect(() => {
        void $page.url.pathname;
        void $page.url.hash;
        tick().then(markiere);
    });

    // Aus einer Chat-Antwort gekommen (BN Schritt 5, Variante a): Der Chat ist im anderen Tab.
    // Wer innerhalb der Hilfe weitergeht, verliert den Parameter — und damit den Hinweis.
    let chatHinweisWeg = $state(false);
    const ausChat = $derived($page.url.searchParams.get('von') === 'chat' && !chatHinweisWeg);

    // Suche (BN Schritt 6, E6 erster Teil): im Browser, über die Seiten des Verzeichnisses.
    let frage = $state('');
    const bestand = $derived(suchbestand(verzeichnis));
    const treffer = $derived(suche(bestand, frage));

    // Zweiter Teil (E6): Treffer nach Sinn vom Backend — mit Enter oder von selbst, wenn die
    // Textsuche wenig findet. Gilt nur für die Frage, zu der sie geholt wurden.
    let sinn = $state({ fuer: '', liste: [], status: '' }); // status: '' | 'laedt' | 'fehler' | 'da'
    const sinnAnzeige = $derived(
        sinn.fuer === frage.trim() && sinn.status === 'da' ? sinnTreffer(sinn.liste, treffer) : [],
    );
    const sinnStatus = $derived(sinn.fuer === frage.trim() ? sinn.status : '');

    async function sucheNachSinn() {
        const f = frage.trim();
        if (f.length < 3 || (sinn.fuer === f && sinn.status)) return;
        sinn = { fuer: f, liste: [], status: 'laedt' };
        try {
            const liste = await holeHilfeNachSinn(f);
            if (sinn.fuer === f) sinn = { fuer: f, liste, status: 'da' };
        } catch {
            if (sinn.fuer === f) sinn = { fuer: f, liste: [], status: 'fehler' };
        }
    }

    // Von selbst: wenig Texttreffer und eine Pause im Tippen.
    $effect(() => {
        const f = frage.trim();
        if (!treffer || f.length < 3 || treffer.length >= SINN_AB_WENIGER_ALS) return;
        const t = setTimeout(sucheNachSinn, 700);
        return () => clearTimeout(t);
    });

    function sucheTaste(e) {
        if (e.key === 'Escape') frage = '';
        if (e.key === 'Enter') {
            e.preventDefault();
            sucheNachSinn();
        }
    }

    function toggleToc() {
        tocOpen = !tocOpen;
        if (tocOpen) abschnitteOffen = false;
    }

    function toggleAbschnitte() {
        abschnitteOffen = !abschnitteOffen;
        if (abschnitteOffen) tocOpen = false;
    }

    // Seitenwechsel schließt das Abschnittsmenü — es gehört zur alten Seite.
    $effect(() => {
        void $page.url.pathname;
        abschnitteOffen = false;
    });
</script>

<!-- Sprungmarken der aktuellen Seite: in der Leiste unter dem aktiven Eintrag, auf schmalen
     Bildschirmen im Klappmenü „Auf dieser Seite“. -->
{#snippet sprungmarken(pfad, mobil)}
    <ul class="{mobil ? '' : 'mt-1 mb-2 ml-3'} border-l border-light-ui-3 dark:border-dark-ui-3" aria-label="Auf dieser Seite">
        {#each abschnitte as a, i (i)}
            <li>
                <a
                    href="{pfad}#{a.id}"
                    onclick={mobil ? () => (abschnitteOffen = false) : undefined}
                    aria-current={aktiv === a.id ? 'location' : undefined}
                    class="block -ml-px pl-3 pr-2 {mobil ? 'py-2 text-sm' : 'py-1 text-xs'} leading-snug border-l-2 transition-colors
                        {aktiv === a.id
                            ? 'border-primary dark:border-primary-dark text-light-tx dark:text-dark-tx font-medium'
                            : 'border-transparent text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx'}"
                >
                    {a.titel}
                </a>
            </li>
        {/each}
    </ul>
{/snippet}

<!-- Suchfeld — in der Leiste und auf schmalen Bildschirmen über den Klappmenüs. -->
{#snippet suchfeld(mobil)}
    <label class="relative block">
        <span class="sr-only">Hilfe durchsuchen</span>
        <Search class="absolute left-2.5 top-1/2 -translate-y-1/2 w-4 h-4 text-light-tx-2 dark:text-dark-tx-2 pointer-events-none" />
        <input
            type="search"
            bind:value={frage}
            onkeydown={sucheTaste}
            placeholder="Hilfe durchsuchen"
            autocomplete="off"
            class="w-full pl-8 pr-2 {mobil ? 'py-2' : 'py-1.5'} text-sm rounded border border-light-ui-3 dark:border-dark-ui-3
                   bg-light-bg dark:bg-dark-bg text-light-tx dark:text-dark-tx
                   placeholder:text-light-tx-2 dark:placeholder:text-dark-tx-2"
        />
    </label>
{/snippet}

<!-- Treffer der Suche: „Seite › Abschnitt“, darunter ein Ausschnitt mit den Suchwörtern. -->
{#snippet trefferliste(mobil)}
    <p class="px-1 mb-2 text-xs text-light-tx-2 dark:text-dark-tx-2" aria-live="polite">
        {#if treffer.length}
            {treffer.length === 20 ? 'Die ersten 20 Treffer' : `${treffer.length} Treffer`}
            {#if !sinnStatus}· Enter sucht auch nach Sinn{/if}
        {:else if sinnStatus === 'laedt' || sinnAnzeige.length}
            Kein Treffer im Wortlaut.
        {:else}
            Nichts gefunden. Versuch ein anderes Wort — oder frag den Chat.
        {/if}
    </p>
    <ul class="space-y-1">
        {#each treffer as t (t.href)}
            <li>
                <a
                    href={t.href}
                    onclick={mobil ? () => (frage = '') : undefined}
                    class="block px-2 py-1.5 rounded hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
                >
                    <span class="block text-xs text-light-tx-2 dark:text-dark-tx-2">{t.seite}</span>
                    <span class="block text-sm font-medium text-light-tx dark:text-dark-tx leading-snug">{t.titel}</span>
                    {#if t.ausschnitt.length}
                        <span class="block mt-0.5 text-xs leading-snug text-light-tx-2 dark:text-dark-tx-2">
                            {#each t.ausschnitt as teil, i (i)}{#if teil.treffer}<mark class="bg-light-ye/30 dark:bg-dark-ye/30 text-inherit rounded-sm">{teil.text}</mark>{:else}{teil.text}{/if}{/each}
                        </span>
                    {/if}
                </a>
            </li>
        {/each}
    </ul>
    {#if sinnStatus === 'laedt'}
        <p class="px-1 mt-3 text-xs text-light-tx-2 dark:text-dark-tx-2" aria-live="polite">Suche nach Sinn …</p>
    {:else if sinnStatus === 'fehler'}
        <p class="px-1 mt-3 text-xs text-light-tx-2 dark:text-dark-tx-2" aria-live="polite">
            Die Suche nach Sinn ist gerade nicht verfügbar.
        </p>
    {:else if sinnAnzeige.length}
        <h3 class="px-1 mt-4 mb-1 text-xs font-semibold uppercase tracking-wide text-light-tx-2 dark:text-dark-tx-2">
            Passt vielleicht auch
        </h3>
        <ul class="space-y-1" aria-live="polite">
            {#each sinnAnzeige as t (t.href)}
                <li>
                    <a
                        href={t.href}
                        onclick={mobil ? () => (frage = '') : undefined}
                        class="block px-2 py-1.5 rounded hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
                    >
                        <span class="block text-xs text-light-tx-2 dark:text-dark-tx-2">{t.seite}</span>
                        <span class="block text-sm font-medium text-light-tx dark:text-dark-tx leading-snug">{t.titel}</span>
                    </a>
                </li>
            {/each}
        </ul>
    {:else if sinnStatus === 'da' && !treffer.length}
        <p class="px-1 mt-3 text-xs text-light-tx-2 dark:text-dark-tx-2">Auch nach Sinn nichts Passendes.</p>
    {/if}
{/snippet}

<!-- Verzeichnis in Gruppen — einmal für die Leiste, einmal fürs Klappmenü auf schmalen Bildschirmen. -->
{#snippet liste(mobil)}
    <div class="space-y-4">
        {#each gruppen as g (g.gruppe)}
            <section>
                <h3 class="px-3 mb-1 text-xs font-semibold uppercase tracking-wide text-light-tx-2 dark:text-dark-tx-2">
                    {g.gruppe}
                </h3>
                <ul class="space-y-1">
                    {#each g.eintraege as item (item.path)}
                        <li>
                            <a
                                href={item.path}
                                onclick={mobil
                                    ? (e) => {
                                          e.preventDefault();
                                          goto(item.path);
                                          tocOpen = false;
                                      }
                                    : undefined}
                                aria-current={$page.url.pathname === item.path ? 'page' : undefined}
                                class="flex items-center gap-2 px-3 py-2 rounded text-sm transition-colors
                                    {$page.url.pathname === item.path
                                        ? 'bg-primary text-on-fill dark:bg-primary-dark'
                                        : 'text-light-tx-2 dark:text-dark-tx-2 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2'
                                    }"
                            >
                                {#if $page.url.pathname === item.path}
                                    <ChevronRight class="w-4 h-4" />
                                {/if}
                                <span>{item.label}</span>
                            </a>
                            {#if !mobil && item === aktuell && abschnitte.length}
                                {@render sprungmarken(item.path, false)}
                            {/if}
                        </li>
                    {/each}
                </ul>
            </section>
        {/each}
    </div>
{/snippet}

<div class="flex flex-col md:flex-row h-full">
    <!-- TOC Sidebar - Desktop -->
    <aside class="hidden md:flex md:flex-col w-60 flex-shrink-0 border-r border-light-ui-3 dark:border-dark-ui-3 bg-light-bg-2 dark:bg-dark-bg-2 overflow-y-auto">
        <nav class="p-4">
            <div class="mb-4">{@render suchfeld(false)}</div>
            {#if treffer}
                {@render trefferliste(false)}
            {:else}
                <h2 class="text-sm font-semibold text-light-tx-2 dark:text-dark-tx-2 mb-3">
                    Inhaltsverzeichnis
                </h2>
                {@render liste(false)}
            {/if}
        </nav>
    </aside>

    <!-- Mobile TOC - Aufklappbar -->
    <div class="md:hidden border-b border-light-ui-3 dark:border-dark-ui-3">
        <div class="px-4 pt-3 pb-1">{@render suchfeld(true)}</div>
        {#if treffer}
            <nav class="p-4 max-h-[60vh] overflow-y-auto" aria-label="Treffer der Suche">
                {@render trefferliste(true)}
            </nav>
        {/if}
        <div class="flex divide-x divide-light-ui-3 dark:divide-dark-ui-3">
            <button
                onclick={toggleToc}
                aria-expanded={tocOpen}
                class="flex-1 flex items-center justify-between gap-2 px-4 py-3 text-left"
            >
                <span class="font-medium text-light-tx dark:text-dark-tx">Inhaltsverzeichnis</span>
                <Menu class="w-5 h-5 text-light-tx-2 dark:text-dark-tx-2" />
            </button>
            {#if abschnitte.length}
                <button
                    onclick={toggleAbschnitte}
                    aria-expanded={abschnitteOffen}
                    class="flex-1 flex items-center justify-between gap-2 px-4 py-3 text-left"
                >
                    <span class="font-medium text-light-tx dark:text-dark-tx">Auf dieser Seite</span>
                    {#if abschnitteOffen}
                        <ChevronDown class="w-5 h-5 text-light-tx-2 dark:text-dark-tx-2" />
                    {:else}
                        <ListTree class="w-5 h-5 text-light-tx-2 dark:text-dark-tx-2" />
                    {/if}
                </button>
            {/if}
        </div>
        {#if tocOpen}
            <nav class="p-4 border-t border-light-ui-3 dark:border-dark-ui-3 max-h-[60vh] overflow-y-auto">
                {@render liste(true)}
            </nav>
        {:else if abschnitteOffen}
            <nav class="p-4 border-t border-light-ui-3 dark:border-dark-ui-3 max-h-[60vh] overflow-y-auto">
                {@render sprungmarken($page.url.pathname, true)}
            </nav>
        {/if}
    </div>

    <!-- Main Content; „nach oben“ schwebt unten rechts über dem Text. -->
    <div class="relative flex-1 min-h-0 min-w-0 flex flex-col">
        {#if ausChat}
            <!-- Fest über dem Text, nicht darin und nicht darüber gelegt: Ein Link aus dem Chat
                 springt meist mitten in die Seite — am Seitenanfang bliebe der Hinweis ungesehen,
                 als schwebende Leiste verdeckte er die Überschrift, zu der der Link springt
                 (Jan, 03.12.2026). Der Sprung scrollt nur den Text darunter. -->
            <div class="shrink-0 [&>div]:mb-0 [&>div]:rounded-none [&>div]:border-x-0 [&>div]:border-t-0">
                <InfoBanner
                    message="Dein Chat ist im anderen Tab noch offen — dort geht es weiter."
                    onclose={() => (chatHinweisWeg = true)}
                />
            </div>
        {/if}
        <main class="flex-1 min-h-0 overflow-y-auto" bind:this={hauptteil} onscroll={beimScrollen}>
            {@render children()}
        </main>
        {#if nachObenZeigen}
            <button
                onclick={nachOben}
                title="Nach oben"
                aria-label="Nach oben"
                class="absolute bottom-4 right-4 p-2 rounded-full shadow-md border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg dark:bg-dark-bg text-light-tx-2 dark:text-dark-tx-2
                       hover:text-light-tx dark:hover:text-dark-tx"
            >
                <ArrowUp class="w-5 h-5" />
            </button>
        {/if}
    </div>
</div>
