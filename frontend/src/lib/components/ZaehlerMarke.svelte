<script>
    /**
     * Zahl für Offenes an einem Eintrag der Seitenleiste oder des Nutzermenüs (BK, Schritt 3).
     * Erscheint nur bei einer Zahl über 0. Die Farbe folgt aus der Art (`lib/stores/adminZaehler.js`).
     *
     * Props: zahl, art (krise | laufend | feedback | betrieb | freigabe), titel (Tooltip),
     * klasse (Platz im Eintrag; Vorgabe `ml-auto`, rechtsbündig).
     */
    import { markenFarbe } from "$lib/stores/adminZaehler.js"

    let { zahl = 0, art, titel = "", klasse = "ml-auto" } = $props()
</script>

{#if zahl > 0}
    <span title={titel || undefined}
          class="{klasse} text-xs font-semibold px-1.5 py-0.5 rounded-full {markenFarbe(art)}">
        {zahl}
    </span>
{/if}
