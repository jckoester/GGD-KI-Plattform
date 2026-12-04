<script>
    /**
     * Eine Gruppe im Profil (Profilseite aufräumen, Schritt 2, 04.12.2026): Budget und Kosten,
     * Darstellung, Chat, Verbindungen, Daten und Konto. Überschrift `h2` mit Icon und Anker; die
     * Einstellungen darunter sind `ProfilAbschnitt` (`h3`). Der Anker ist das Ziel der
     * Sprunglinks oben auf der Seite; `scroll-mt-16` hält ihn unter der stehenden Leiste.
     *
     * Props: icon (Lucide-Komponente), titel, id (Anker), zusatz (Snippet hinter dem Titel,
     * etwa ein `HilfeLink`).
     */
    let { icon: Icon, titel, id, zusatz = undefined, children } = $props();
</script>

<section {id} aria-labelledby="{id}-titel" class="mb-10 scroll-mt-16">
    <h2
        id="{id}-titel"
        class="flex items-center gap-2 pb-2 mb-5 border-b border-light-ui-3 dark:border-dark-ui-3
               text-lg font-semibold text-light-tx dark:text-dark-tx"
    >
        <Icon class="w-5 h-5 shrink-0" aria-hidden="true" />
        {titel}
        {#if zusatz}{@render zusatz()}{/if}
    </h2>
    {@render children?.()}
</section>
