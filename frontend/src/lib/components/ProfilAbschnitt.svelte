<script>
    /**
     * Eine Einstellung im Profil (Profilseite aufräumen, Schritt 1, 04.12.2026): Überschrift `h3` mit
     * Icon, Inhalt darunter. Steht in einer `ProfilGruppe` (`h2`).
     *
     * Die Quittung „✓ Gespeichert / Nicht gespeichert“ steht hier an einer Stelle. Vorher war sie
     * zehnmal in die Überschriften kopiert. Warum sie am Feld steht und nicht als Seitenbanner und
     * warum vier Sekunden: Kommentar bei `quittiere()` in `routes/(app)/profile/+page.svelte`.
     *
     * Props:
     *   icon       — Lucide-Komponente
     *   titel      — Überschrift
     *   schluessel — Schlüssel der Einstellung; nur damit erscheint die Quittung
     *   quittung, quittungFehler — Schlüssel der letzten Rückmeldung (von der Seite)
     *   zusatz     — Snippet hinter dem Titel, etwa ein `HilfeLink` (dessen Ziel muss fester Text
     *                im Quelltext der Seite bleiben, sonst prüft ihn `hilfe_link_ziele.test.js` nicht)
     *   id         — Anker der Überschrift
     */
    let {
        icon: Icon,
        titel,
        schluessel = null,
        quittung = null,
        quittungFehler = null,
        zusatz = undefined,
        id = undefined,
        children,
    } = $props();
</script>

<section class="mb-8">
    <h3
        {id}
        class="flex items-center gap-1.5 text-base font-semibold mb-3 text-light-tx-2 dark:text-dark-tx-2"
    >
        <Icon class="w-4 h-4 shrink-0" aria-hidden="true" />
        {titel}
        {#if zusatz}{@render zusatz()}{/if}
        {#if schluessel && quittung === schluessel}
            <span class="ml-1 text-xs font-medium text-light-gr dark:text-dark-gr" aria-live="polite">✓ Gespeichert</span>
        {:else if schluessel && quittungFehler === schluessel}
            <span class="ml-1 text-xs font-medium text-light-re dark:text-dark-re" aria-live="polite">Nicht gespeichert</span>
        {/if}
    </h3>
    {@render children?.()}
</section>
