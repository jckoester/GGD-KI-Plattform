<script>
    /**
     * Sprunglinks zu den Gruppen der Profilseite (Profilseite aufräumen, Schritt 4, E1).
     *
     * Bleibt beim Scrollen oben stehen und markiert die Gruppe, die gerade dran ist — wie die
     * Sprungmarken der Hilfe, nur waagerecht. Keine Leiste links: Sie nähme der schmalen Seite
     * (`max-w-4xl`) Platz. Auf schmalen Bildschirmen scrollt die Zeile waagerecht.
     *
     * Gescrollt wird nicht das Fenster, sondern der Rahmen von `PageBody`; die Komponente sucht
     * ihn selbst (nächster Vorfahr mit `overflow-y-auto`).
     *
     * Props: gruppen — `[{ id, titel }]` aus `sichtbareGruppen()`.
     */
    import { onMount } from 'svelte';
    import { aktiveGruppe, leseLinie } from '$lib/profil_gruppen.js';

    let { gruppen } = $props();

    let leiste = $state();
    let aktiv = $state('');
    // Nach einem Klick gilt die gewählte Gruppe, bis die Nutzer:in selbst scrollt — sonst
    // markierte ein Klick auf eine kurze Gruppe am Ende deren Nachbarn.
    let gewaehlt = '';

    function markiere(rahmen) {
        if (gewaehlt) {
            aktiv = gewaehlt;
            return;
        }
        const grenze = leiste.getBoundingClientRect().bottom + 8;
        const unten = rahmen.getBoundingClientRect().bottom;
        const rest = rahmen.scrollHeight - rahmen.clientHeight - rahmen.scrollTop;
        const oben = gruppen
            .map((g) => ({ id: g.id, el: document.getElementById(g.id) }))
            .filter((g) => g.el)
            .map((g) => ({ id: g.id, top: g.el.getBoundingClientRect().top }));
        aktiv = aktiveGruppe(oben, leseLinie(grenze, unten, rest));
    }

    function waehle(id) {
        gewaehlt = id;
        aktiv = id;
    }

    onMount(() => {
        const rahmen = leiste?.closest('.overflow-y-auto');
        if (!rahmen) return;
        let geplant = false;
        const beimScrollen = () => {
            if (geplant) return;
            geplant = true;
            requestAnimationFrame(() => {
                geplant = false;
                markiere(rahmen);
            });
        };
        const selbstGescrollt = () => {
            gewaehlt = '';
        };
        const eingaben = ['wheel', 'touchstart', 'keydown', 'mousedown'];
        markiere(rahmen);
        rahmen.addEventListener('scroll', beimScrollen, { passive: true });
        for (const e of eingaben) rahmen.addEventListener(e, selbstGescrollt, { passive: true });
        return () => {
            rahmen.removeEventListener('scroll', beimScrollen);
            for (const e of eingaben) rahmen.removeEventListener(e, selbstGescrollt);
        };
    });
</script>

<nav
    bind:this={leiste}
    aria-label="Bereiche des Profils"
    class="sticky top-0 z-10 -mx-6 px-6 mb-6 bg-light-bg dark:bg-dark-bg
           border-b border-light-ui-3 dark:border-dark-ui-3"
>
    <!-- `overflow-y-hidden`: `overflow-x-auto` allein macht die Leiste auch senkrecht scrollbar. -->
    <ul class="flex gap-1 overflow-x-auto overflow-y-hidden">
        {#each gruppen as g (g.id)}
            <li class="shrink-0">
                <a
                    href="#{g.id}"
                    onclick={() => waehle(g.id)}
                    aria-current={aktiv === g.id ? 'location' : undefined}
                    class="block px-3 py-2.5 text-sm whitespace-nowrap border-b-2 transition-colors
                        {aktiv === g.id
                            ? 'border-primary dark:border-primary-dark text-light-tx dark:text-dark-tx font-medium'
                            : 'border-transparent text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx'}"
                >
                    {g.titel}
                </a>
            </li>
        {/each}
    </ul>
</nav>
