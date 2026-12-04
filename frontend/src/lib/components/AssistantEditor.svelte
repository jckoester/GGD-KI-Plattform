<script>
    import { onMount, onDestroy } from "svelte";
    import ModellWahl from "./ModellWahl.svelte";
    import { goto } from "$app/navigation";
    import { page } from "$app/stores";
    import { user } from "$lib/stores/user.js";
    import { oeffneVorschau } from "$lib/stores/vorschauDialog.js";
    import { jahrgangFuerAssistent, kannVorschauBetreten } from "$lib/vorschau.js";
    import { auswahlMitBestand, eigeneFaecher, fachDerGruppe } from "$lib/stores/myGroups.js";
    import { GETEILT_SCOPES, SCHOOLWIDE_SCOPES, loeschsperre } from "$lib/assistant_lebenszyklus.js";
    import { fachschaftHinweis } from "$lib/schuelersicht.js";
    import EigeneBewertung from "$lib/components/EigeneBewertung.svelte";
    import {
        Bot,
        Send,
        Check,
        Loader2,
        AlertCircle,
        Play,
        RotateCcw,
        X,
        Eye,
        EyeOff,
        Download,
        Upload,
        Trash2,
    } from "@lucide/svelte";
    import ErrorBanner from "$lib/components/ErrorBanner.svelte";
    import SuccessBanner from "$lib/components/SuccessBanner.svelte";
    import WarningBanner from "$lib/components/WarningBanner.svelte";
    import ChipAuswahl from "$lib/components/ChipAuswahl.svelte";
    import { faecherAlsEintraege } from "$lib/chip_auswahl.js";
    import MessageBubble from "$lib/components/MessageBubble.svelte";
    import {
        getModels,
        getSubjects,
        getAdminAssistants,
        getMyGroups,
        getAllGroups,
        getMyAssistant,
        createAssistant,
        updateAssistant,
        activateAssistant,
        deactivateAssistant,
        submitMyAssistant,
        withdrawMyAssistant,
        disableMyAssistant,
        deleteMyAssistant,
        enableMyAssistant,
        requestAssistantDeletion,
        withdrawAssistantDeletionRequest,
        exportAssistant,
        approveAssistant,
        rejectAssistant,
        streamChat,
        getAssistantDocuments,
        uploadAssistantDocument,
        deleteAssistantDocument,
        getContextAnchors,
        addContextAnchor,
        deleteContextAnchor,
        searchContextNodesLegacy,
        getAugmentations,
        getBausteine,
        getImageKinds,
    } from "$lib/api.js";
    import { SCOPE_ANCHOR_CONTENT_TYPES } from "$lib/taxonomy.js";
    import { ladeProduktarten, mitVorschlag, umgeschaltet } from "$lib/produktarten.js";
    import { STUDENT_GRADES } from "$lib/grades.js";
    import {
        EMPFOHLEN_MAX,
        EMPFOHLEN_MIN,
        listenHinweis,
        listeZuZeilen,
        zeilenZuListe,
    } from "$lib/ausloeser_editor.js";
    import { refreshPendingCount } from "$lib/stores/pendingAssistants.js";
    import { beginnen as phaseBeginnen, weiter as phaseWeiter } from "$lib/chat_phase.js";

    // ── Props ─────────────────────────────────────────────────────────────────
    let {
        assistantId, // string: "neu" oder numerische ID
        isAdmin, // boolean: steuert Admin-spezifische UI
        backUrl, // string: Ziel des Schließen-Buttons
    } = $props();

    // ── State ─────────────────────────────────────────────────────────────────
    let form = $state(emptyForm());
    let savedForm = $state(emptyForm());
    let loading = $state(true);
    let saving = $state(false);
    let submitting = $state(false);
    let error = $state(null);
    let success = $state(null);

    // Daten für Dropdowns
    let models = $state([]);
    let subjects = $state([]);
    let groups = $state([]);
    // Bei Gruppen-Scope bestimmt die Gruppe das Fach (0.27, F2 a); das Feld zeigt es nur an.
    const gruppenFach = $derived(fachDerGruppe(form.scope, form.scope_group_id, groups));
    $effect(() => {
        if (gruppenFach !== null && String(form.subject_id) !== String(gruppenFach)) {
            form.subject_id = gruppenFach;
        }
    });
    // Lehrkräfte wählen aus ihren eigenen Fächern (plus dem schon gesetzten bzw. dem der
    // Gruppe); die Verwaltung braucht alle — sie pflegt auch schulweite Assistenten.
    let faecherAuswahl = $derived(
        isAdmin ? subjects : eigeneFaecher(subjects, groups, gruppenFach ?? savedForm.subject_id),
    );
    let augmentations = $state([]); // [{ key, label }] — Lernverhalten-Leitplanken
    let bausteine = $state([]); // [{ key, label, beschreibung }] — hinter dem Prompt (0.26)
    const angehaengteBausteine = $derived(
        bausteine.filter((b) => form.bausteine.includes(b.key)).map((b) => `„${b.label}“`),
    );
    let imageKinds = $state([]); // konfigurierte Bildarten (Modell + Formate)
    let produktarten = $state([]); // „stellt her“ (0.40) — [{ id, marke, filter, faehigkeit }]

    /** Fähigkeit an- oder ausschalten; beim Einschalten die passende Art „stellt her“ vorschlagen. */
    function faehigkeitSetzen(gruppe, an) {
        form.tool_groups = an
            ? [...form.tool_groups.filter((g) => g !== gruppe), gruppe]
            : form.tool_groups.filter((g) => g !== gruppe);
        if (an) form.produces = mitVorschlag(form.produces, gruppe, produktarten);
    }
    // Rückfall-Assistenten für das Feld „Darunter anbieten“ (C2, nur Admins).
    let rueckfallAssistenten = $state([]);
    const VORSCHLAGSTEXT_MAX = 300; // wie SUGGESTION_TEXT_MAX im Backend
    const RUECKFAELLE_MAX = 3; // wie MAX_FALLBACKS im Backend
    // false = Proxy war nicht erreichbar. Dann NICHT warnen: Eine Falschwarnung bei
    // jedem Speichern wird weggeklickt — und mit ihr die echten.
    let imageKindsFreigabeBekannt = $state(true);

    // Augmentierungs-Abschnitt nur bei Schüler-Zielgruppen (student/all) zeigen.
    let showAugmentations = $derived(
        (form.audience === "student" || form.audience === "all") &&
            augmentations.length > 0,
    );

    function isAugmentationActive(key) {
        return !form.disabled_augmentations.includes(key);
    }

    function toggleAugmentation(key, active) {
        const without = form.disabled_augmentations.filter((k) => k !== key);
        form.disabled_augmentations = active ? without : [...without, key];
    }

    // ── Bildarten ────────────────────────────────────────────────────────────
    // Nur zeigen, wenn es überhaupt etwas zu wählen gibt: Bei genau einer
    // konfigurierten Bildart wäre die Auswahl eine Frage ohne Alternative.
    let showImageKinds = $derived(
        form.tool_groups.includes("image_generation") && imageKinds.length > 1,
    );

    function toggleImageKind(id, on) {
        const without = form.image_kinds.filter((k) => k !== id);
        form.image_kinds = on ? [...without, id] : without;
    }

    /** Zielgruppen, für die das Modell dieser Bildart nicht freigeschaltet ist. */
    function fehlendeFreigaben(kind) {
        const treffer = [];
        const trifftSchueler =
            form.audience === "student" || form.audience === "all";
        const trifftLehrkraefte =
            form.audience === "teacher" || form.audience === "all";

        if (trifftSchueler && kind.fehlt_fuer_jahrgaenge?.length) {
            const min = form.min_grade ? parseInt(form.min_grade) : null;
            const max = form.max_grade ? parseInt(form.max_grade) : null;
            const betroffen = kind.fehlt_fuer_jahrgaenge.filter(
                (g) => (min === null || g >= min) && (max === null || g <= max),
            );
            if (betroffen.length)
                treffer.push(
                    betroffen.length === 1
                        ? `Jahrgang ${betroffen[0]}`
                        : `die Jahrgänge ${betroffen.join(", ")}`,
                );
        }
        if (trifftLehrkraefte && kind.fehlt_fuer_lehrkraefte)
            treffer.push("Lehrkräfte");
        return treffer;
    }

    // Warnung zur Konfigurationszeit statt Fehlermeldung im Gespräch: Ein Admin kann
    // die Freigabe setzen, eine Schülerin kann es nicht.
    let bildartWarnungen = $derived.by(() => {
        if (!showImageKinds || !imageKindsFreigabeBekannt) return [];
        const aktive = form.image_kinds.length
            ? imageKinds.filter((k) => form.image_kinds.includes(k.id))
            : imageKinds;
        return aktive
            .map((k) => ({ label: k.label, fehlt: fehlendeFreigaben(k) }))
            .filter((e) => e.fehlt.length > 0)
            .map(
                (e) =>
                    `Die Bildart „${e.label}“ ist für ${e.fehlt.join(" und ")} nicht freigeschaltet — dort bleibt sie wirkungslos. Freigabe unter Einstellungen → Modelle.`,
            );
    });

    // Testchat State
    let testConversationId = $state(null);
    let testMessages = $state([]);
    let testInput = $state("");
    let testIsStreaming = $state(false);
    let testPhase = $state(null);   // Päckchen BG: Anzeige bis zum ersten Wort
    let testError = $state(null);
    let testTextarea = $state(null);
    let testAreaRows = $state(1);

    // Admin: Approve/Reject State
    let rejectDialogOpen = $state(false);
    let rejectReason = $state("");
    let approving = $state(false);
    let rejecting = $state(false);

    // Dokument-State
    let documents = $state([]);
    let docUploading = $state(false);
    let docError = $state(null);

    // Kontext-Anker State (KS-Phase-3 Schritt 5)
    let retrievalAnchors = $state([]);
    let anchorQuery = $state("");
    let anchorSearchResults = $state([]);
    let anchorSearchLoading = $state(false);
    let anchorError = $state(null);

    // Content-Types für Retrieval-Scope — aus der Taxonomie, nicht von Hand. Die
    // frühere Kopie hier wich vom Backend ab (siehe taxonomy.yaml, `scope_anchor`).
    const SCOPE_CONTENT_TYPES = [...SCOPE_ANCHOR_CONTENT_TYPES];

    const MAX_DOCS = 3;
    const MAX_TOTAL_TOKENS = 15_000;
    const WARN_TOKENS = 10_000;

    let totalTokens = $derived(documents.reduce((sum, d) => sum + d.token_estimate, 0));

    // Verfügbarkeits-Zusammenfassung
    function formatAvailDate(dateStr) {
        if (!dateStr) return null;
        const [year, month, day] = dateStr.split("-").map(Number);
        return new Date(year, month - 1, day).toLocaleDateString("de-DE", {
            day: "numeric",
            month: "short",
            year: "numeric",
        });
    }

    let availabilitySummary = $derived((() => {
        const from = form.available_from;
        const until = form.available_until;
        if (!from && !until) return "Zeitlich unbegrenzt";
        if (from && !until) return `Ab ${formatAvailDate(from)} verfügbar`;
        if (!from && until) return `Verfügbar bis ${formatAvailDate(until)}`;
        return `Aktiv vom ${formatAvailDate(from)} bis ${formatAvailDate(until)}`;
    })());

    // Dokumente laden wenn Assistent bekannt (nicht neu)
    async function loadDocuments() {
      if (!form.id) return;
      try {
        documents = await getAssistantDocuments(form.id);
      } catch {
        // Fehler nicht anzeigen — UI-Einschränkung bei fehlendem Zugriff
      }
    }

    // ── Kontext-Anker Funktionen (KS-Phase-3 Schritt 5) ───────────────────────

    /**
     * Lädt die Kontext-Anker für den Assistenten
     */
    async function loadContextAnchors() {
      if (!form.id) return;
      try {
        const anchors = await getContextAnchors(form.id);
        retrievalAnchors = anchors.filter((a) => a.role === "retrieval_scope");
      } catch (e) {
        // Fehler nicht anzeigen
      }
    }

    /**
     * Sucht nach Kontext-Knoten (mit Debounce)
     */
    let searchTimeout;
    async function searchAnchorNodes() {
      if (anchorQuery.length < 2) {
        anchorSearchResults = [];
        return;
      }
      anchorSearchLoading = true;
      clearTimeout(searchTimeout);
      searchTimeout = setTimeout(async () => {
        try {
          anchorSearchResults = await searchContextNodesLegacy(anchorQuery, SCOPE_CONTENT_TYPES);
        } catch (e) {
          anchorError = e.message ?? "Suche fehlgeschlagen";
          anchorSearchResults = [];
        } finally {
          anchorSearchLoading = false;
        }
      }, 300);
    }

    /**
     * Fügt einen neuen Kontext-Anker hinzu
     */
    async function addAnchor(node) {
      if (!form.id) return;
      
      const already = retrievalAnchors.some((a) => a.node_id === node.id);
      if (already) return;

      try {
        const anchor = await addContextAnchor(form.id, node.id, "retrieval_scope");
        retrievalAnchors = [...retrievalAnchors, anchor];
        anchorQuery = "";
        anchorSearchResults = [];
        anchorError = null;
      } catch (e) {
        anchorError = e.message ?? "Fehler beim Hinzufügen";
      }
    }

    /**
     * Entfernt einen Kontext-Anker
     */
    async function removeAnchor(anchor) {
      if (!form.id) return;
      
      try {
        await deleteContextAnchor(form.id, anchor.node_id, "retrieval_scope");
        retrievalAnchors = retrievalAnchors.filter((a) => a.node_id !== anchor.node_id);
        anchorError = null;
      } catch (e) {
        anchorError = e.message ?? "Fehler beim Entfernen";
      }
    }

    async function handleDocUpload(event) {
      const file = event.target.files?.[0];
      if (!file) return;
      docError = null;
      docUploading = true;
      try {
        // Neuen Assistenten automatisch speichern, bevor das erste Dokument hochgeladen wird
        if (!form.id) {
          if (!form.name.trim() || !form.system_prompt.trim()) {
            docError = "Bitte zuerst Name und System-Prompt ausfüllen.";
            return;
          }
          const result = await createAssistant(buildPayload());
          form.id = result.id;
          savedForm = { ...form };
          // URL aktualisieren ohne SvelteKit-Navigation (Komponente bleibt gemountet)
          history.replaceState({}, "", `${backUrl}/${result.id}`);
        }
        await uploadAssistantDocument(form.id, file);
        documents = await getAssistantDocuments(form.id);
      } catch (e) {
        docError = e.message ?? "Upload fehlgeschlagen.";
      } finally {
        docUploading = false;
        event.target.value = "";
      }
    }

    async function handleDocDelete(docId) {
      docError = null;
      try {
        await deleteAssistantDocument(form.id, docId);
        documents = documents.filter((d) => d.id !== docId);
      } catch (e) {
        docError = e.message ?? "Löschen fehlgeschlagen.";
      }
    }

    // ── Abgeleitete Werte ─────────────────────────────────────────────────────
    let isNew = $derived(assistantId === "neu");
    // Wer den Assistenten angelegt hat — die Vorschau nimmt nur eigene an (0.29, F6).
    let erstellerin = $state(null);
    const vorschauMoeglich = $derived(
        !isNew && erstellerin != null && erstellerin === $user?.pseudonym && kannVorschauBetreten($user),
    );

    function alsSchuelerinTesten() {
        const min = form.min_grade ? parseInt(form.min_grade) : null;
        const max = form.max_grade ? parseInt(form.max_grade) : null;
        oeffneVorschau({
            assistentId: Number(assistantId),
            jahrgang: jahrgangFuerAssistent({ min_grade: min, max_grade: max }),
            gruppeId: form.scope === "teaching_group" && form.scope_group_id ? Number(form.scope_group_id) : undefined,
        });
    }
    // `SCHOOLWIDE_SCOPES` steht in `$lib/assistant_lebenszyklus.js` — dieselbe Menge führt
    // das Backend, ein Wächter hält beide zusammen.
    let isDraft = $derived(isNew || form.status === "draft");
    // Lehrkräfte können auch aktive Assistenten bearbeiten, sofern kein schulweiter Scope
    // (schulweite Assistenten wurden bereits von einem Admin freigegeben)
    let canEdit = $derived(
        isAdmin ||
            isDraft ||
            (form.status === "active" && !SCHOOLWIDE_SCOPES.has(form.scope)),
    );
    let dirty = $derived(
        JSON.stringify(form) !== JSON.stringify(savedForm) || isNew,
    );

    // Scope-Optionen für alle Rollen. „Jahrgang“ (`grade`) entfiel in 0.27: Klassenstufen
    // wirken seit 0.22 bei jeder Freigabe, „Jahrgang“ war „Alle Schüler:innen“ mit Stufen.
    const SCOPE_OPTIONS = [
        { value: "private", label: "Privat (Entwurf)" },
        { value: "subject_department", label: "Fachschaft" },
        { value: "teachers", label: "Alle Lehrkräfte" },
        { value: "activity_group", label: "AG / Kursgruppe" },
        { value: "teaching_group", label: "Unterrichtsgruppe" },
        { value: "all_students", label: "Alle Schüler:innen" },
        { value: "all", label: "Alle" },
    ];

    const VISIBILITY_OPTIONS = [
        {
            value: "public",
            label: "In Übersichten zeigen",
            hinweis:
                "Erscheint in der Assistentenauswahl im Chat, unter Assistenten und auf der Fachseite.",
        },
        {
            value: "hidden",
            label: "Versteckt",
            hinweis:
                "Erscheint in keiner Liste. Wer freigegeben ist, erreicht ihn trotzdem über einen Link oder einen Einstieg auf der Startseite — etwa für einen Assistenten, den du im Unterricht gezielt verteilst.",
        },
    ];

    const SUGGEST_OPTIONS = [
        {
            value: "never",
            label: "Nicht vorschlagen",
            hinweis: "Der Chat bietet diesen Assistenten nie von sich aus an.",
        },
        {
            value: "specific",
            label: "Für eine bestimmte Aufgabe",
            hinweis:
                "Eng umrissen, mit festem Ablauf — etwa für stöchiometrische Berechnungen. Wird angeboten, wenn eine Nachricht zu den Beispielen passt.",
        },
        {
            value: "fallback",
            label: "Allgemein für ein Gebiet",
            hinweis:
                "Breiter Assistent, etwa für naturwissenschaftliche Aufgaben. Wird auch angeboten, wenn es keinen passenden spezifischen gibt.",
        },
    ];

    const AUDIENCE_OPTIONS = [
        { value: "student", label: "Schüler:innen" },
        { value: "teacher", label: "Lehrkräfte" },
        { value: "all", label: "Alle" },
    ];

    // Status-Stile
    const STATUS_CLASS = {
        draft: "bg-light-ui-3 dark:bg-dark-ui-3 text-light-tx-2 dark:text-dark-tx-2",
        pending_review:
            "bg-light-ye/20 dark:bg-dark-ye/20 text-light-ye dark:text-dark-ye",
        active: "bg-light-gr/20 dark:bg-dark-gr/20 text-light-gr dark:text-dark-gr",
        disabled:
            "bg-light-re/20 dark:bg-dark-re/20 text-light-re dark:text-dark-re",
        archived:
            "bg-light-ui-3 dark:bg-dark-ui-3 text-light-tx-2 dark:text-dark-tx-2",
    };
    const STATUS_LABEL = {
        draft: "Entwurf",
        pending_review: "In Prüfung",
        active: "Aktiv",
        disabled: "Deaktiviert",
        archived: "Archiviert",
    };

    // ━━━━━━━━━━━━━━━━━━━━━━ Formular-Funktionen ━━━━━━━━━━━━━━━━━━━━

    function emptyForm() {
        return {
            name: "",
            description: "",
            subject_id: null,
            system_prompt: "",
            model: "",
            temperature: null,
            max_tokens: null,
            audience: "student",
            scope: "private",
            visibility: "public",
            scope_group_id: null,
            min_grade: null,
            max_grade: null,
            tags: "",
            icon: null,
            available_from: "",
            available_until: "",
            sort_order: 0,
            tool_groups: [],
            disabled_augmentations: [],
            image_kinds: [],
            produces: [],
            operator_faecher: [],
            bausteine: [],
            suggest: "never",
            suggestion_text: "",
            fallbacks: [],
            trigger_examples: "",
            trigger_counterexamples: "",
            status: "draft",
            reject_reason: null,
            deletion_requested_at: null,
            deletion_reason: null,
        };
    }

    function needsGroup(scope) {
        return [
            "subject_department",
            "activity_group",
            "teaching_group",
        ].includes(scope);
    }

    function getFilteredGroups(scope) {
        if (!groups || groups.length === 0) return [];

        switch (scope) {
            case "teaching_group":
                // Nur Gruppen des laufenden Schuljahres — plus die bereits gewählte, damit
                // ein Assistent aus einem früheren Schuljahr seine Zuordnung behält
                // (AP8 Schritt 2). Die Admin-Gesamtliste trägt kein `aktuell` und bleibt
                // deshalb vollständig.
                return auswahlMitBestand(
                    groups.filter((g) => g.type === "teaching_group"),
                    form.scope_group_id ? parseInt(form.scope_group_id) : null,
                );
            case "subject_department":
                return groups.filter((g) => g.type === "subject_department");
            case "activity_group":
                return groups.filter((g) => g.type === "activity_group");
            default:
                return groups;
        }
    }

    function mapAssistantToForm(a) {
        return {
            id: a.id,
            name: a.name || "",
            description: a.description || "",
            subject_id: a.subject_id || null,
            system_prompt: a.system_prompt || "",
            model: a.model || "",
            temperature: a.temperature !== null ? String(a.temperature) : null,
            max_tokens: a.max_tokens !== null ? String(a.max_tokens) : null,
            audience: a.audience || "student",
            scope: a.scope || "private",
            // `private` ist seit 0.22 `hidden` (das Modell speichert nur noch dies).
            visibility: a.visibility === "public" ? "public" : "hidden",
            scope_group_id:
                a.scope_group_id !== null && a.scope_group_id !== undefined
                    ? String(a.scope_group_id)
                    : null,
            min_grade: a.min_grade !== null ? String(a.min_grade) : null,
            max_grade: a.max_grade !== null ? String(a.max_grade) : null,
            tags: (a.tags ?? []).join(", "),
            icon: a.icon || null,
            available_from: a.available_from
                ? a.available_from.split("T")[0]
                : "",
            available_until: a.available_until
                ? a.available_until.split("T")[0]
                : "",
            sort_order: a.sort_order ?? 0,
            tool_groups: a.tool_groups ?? [],
            disabled_augmentations: a.disabled_augmentations ?? [],
            image_kinds: a.image_kinds ?? [],
            produces: a.produces ?? [],
            operator_faecher: a.operator_faecher ?? [],
            bausteine: a.bausteine ?? [],
            suggest: a.suggest || "never",
            suggestion_text: a.suggestion_text ?? "",
            fallbacks: a.fallbacks ?? [],
            // Ein Eintrag je Zeile; zurück zur Liste erst in `buildPayload`.
            trigger_examples: listeZuZeilen(a.trigger_examples),
            trigger_counterexamples: listeZuZeilen(a.trigger_counterexamples),
            status: a.status || "draft",
            reject_reason: a.reject_reason || null,
            deletion_requested_at: a.deletion_requested_at || null,
            deletion_reason: a.deletion_reason || null,
        };
    }

    function buildPayload() {
        const p = {
            name: form.name,
            description: form.description || null,
            subject_id: form.subject_id || null,
            system_prompt: form.system_prompt,
            model: form.model,
            temperature: form.temperature ? parseFloat(form.temperature) : null,
            max_tokens: form.max_tokens ? parseInt(form.max_tokens) : null,
            audience: form.audience,
            scope: form.scope,
            visibility: form.visibility,
            scope_group_id: needsGroup(form.scope)
                ? form.scope_group_id
                    ? parseInt(form.scope_group_id)
                    : null
                : null,
            // Klassenstufen gelten unabhängig von der Freigabe, aber nur für
            // Schüler:innen — bei Zielgruppe Lehrkräfte wären sie wirkungslos.
            min_grade:
                zeigtKlassenstufen && form.min_grade
                    ? parseInt(form.min_grade)
                    : null,
            max_grade:
                zeigtKlassenstufen && form.max_grade
                    ? parseInt(form.max_grade)
                    : null,
            tags: form.tags
                .split(",")
                .map((t) => t.trim())
                .filter(Boolean),
            available_from: form.available_from || null,
            available_until: form.available_until || null,
            // Greift nur in der Schüler-Behandlung; bei Lehrkraft-Zielgruppe ohne Wirkung.
            disabled_augmentations: form.disabled_augmentations,
            suggest: form.suggest,
            suggestion_text: form.suggestion_text.trim() || null,
            trigger_examples: zeilenZuListe(form.trigger_examples),
            trigger_counterexamples: zeilenZuListe(form.trigger_counterexamples),
            // „Stellt her“ (0.40) — eine Beschriftung, keine Fähigkeit; auch Lehrkräfte setzen sie.
            produces: form.produces,
        };
        if (isAdmin) {
            p.sort_order = parseInt(form.sort_order) || 0;
            p.tool_groups = form.tool_groups;
            // Leer = alle konfigurierten Bildarten.
            p.image_kinds = form.image_kinds;
            // Leer = kein Abschnitt „Operator dieser Aufgabe" (Päckchen AF).
            p.operator_faecher = form.operator_faecher;
            // Bausteine hinter dem Prompt (0.26) — gemessene Blöcke, nur Admins wählen sie.
            p.bausteine = form.bausteine;
            // Rückfälle unter einem Vorschlag (C2) — IDs, deshalb nur, wer alle sieht.
            p.fallbacks = form.fallbacks;
        }
        return p;
    }

    // ━━━━━━━━━━━━━━━━━━━━━━ Lade- / Speicher-Logik ━━━━━━━━━━━━━━━━━━

    async function load() {
        try {
            // 1. Verfügbare Modelle laden
            const modelsResult = await getModels();
            models = modelsResult.models ?? [];

            // 2. Fächer für subject_id-Dropdown laden
            const subjectsResult = await getSubjects();
            subjects = subjectsResult.items ?? [];

            // 3. Gruppen laden
            let myGroups = (await getMyGroups()).items;
            if (isAdmin && (!myGroups || myGroups.length === 0)) {
                // Admin ohne eigene Gruppen: alle Gruppen laden
                const allGroupsResult = await getAllGroups();
                myGroups = allGroupsResult.items ?? [];
            }
            groups = myGroups ?? [];

            // 3b. Lernverhalten-Augmentierungen (für Schüler-Zielgruppen)
            try {
                augmentations = (await getAugmentations()).augmentations ?? [];
            } catch {
                augmentations = []; // Editor bleibt nutzbar, Abschnitt entfällt
            }
            // Auch für Lehrkräfte: Die Lesezeile unter dem Prompt nennt, was angehängt wird.
            try {
                bausteine = (await getBausteine()).bausteine ?? [];
            } catch {
                bausteine = [];
            }

            // 3b'. Rückfall-Assistenten (C2): nur Admins wählen sie, sie sehen alle.
            if (isAdmin) {
                try {
                    const liste = await getAdminAssistants({ status: "active", limit: 500 });
                    rueckfallAssistenten = (liste.items ?? []).filter((x) => x.suggest === "fallback");
                } catch {
                    rueckfallAssistenten = []; // Feld zeigt dann nur die gespeicherten IDs
                }
            }

            // 3b′. Arten für „stellt her“ — leer bei einem Fehler, dann entfällt der Abschnitt.
            produktarten = await ladeProduktarten();

            // 3c. Bildarten (nur relevant bei aktiver Bildgenerierung)
            try {
                const ik = await getImageKinds();
                imageKinds = ik.bildarten ?? [];
                imageKindsFreigabeBekannt = ik.freigabe_bekannt !== false;
            } catch {
                imageKinds = []; // Abschnitt entfällt, Editor bleibt nutzbar
                imageKindsFreigabeBekannt = false;
            }

            // 4. Assistenten-Daten laden (wenn nicht neu, oder Vorlage duplizieren)
            if (!isNew) {
                const a = await getMyAssistant(assistantId);
                form = mapAssistantToForm(a);
                erstellerin = a.created_by ?? null;
                // Dokumente laden für bestehenden Assistenten
                await loadDocuments();
                // Kontext-Anker laden
                await loadContextAnchors();
            } else {
                const fromId = $page.url.searchParams.get("from");
                if (fromId) {
                    const template = await getMyAssistant(fromId);
                    form = {
                        ...mapAssistantToForm(template),
                        name: `Kopie von ${template.name}`,
                        status: "draft",
                        // Beispiele kommen mit, der Vorschlag nicht: Sonst böte der Chat
                        // Vorlage und Kopie für dieselbe Nachricht an.
                        suggest: "never",
                        sort_order: 0,
                        reject_reason: null,
                        // Eine Kopie erbt keinen Löschantrag der Vorlage.
                        deletion_requested_at: null,
                        deletion_reason: null,
                    };
                } else {
                    form = emptyForm();
                }
            }
            savedForm = { ...form };
        } catch (e) {
            error = e.message ?? "Fehler beim Laden der Daten";
            form = emptyForm();
            savedForm = emptyForm();
        } finally {
            loading = false;
        }
    }

    async function save() {
        if (!dirty) {
            error = "Keine Änderungen zum Speichern.";
            return;
        }

        // Pflichtfelder prüfen
        if (!form.name.trim() || !form.system_prompt.trim()) {
            error =
                "Bitte füll alle Pflichtfelder aus (Name und System-Prompt).";
            return;
        }

        saving = true;
        error = null;
        try {
            const payload = buildPayload();
            let result;
            if (isNew) {
                result = await createAssistant(payload);
                // Umleiten zur Bearbeitungsseite mit der neuen ID
                goto(`${backUrl}/${result.id}`);
                return;
            } else {
                result = await updateAssistant(assistantId, payload);
                form.status = result.status || form.status;
            }
            savedForm = { ...form };
            success = "Änderungen wurden gespeichert.";
        } catch (e) {
            error = e.message ?? "Fehler beim Speichern";
        } finally {
            saving = false;
        }
    }

    async function submitAssistant() {
        if (dirty) {
            error = "Bitte zuerst speichern, bevor du einreichst.";
            return;
        }

        submitting = true;
        error = null;
        try {
            const result = await submitMyAssistant(assistantId);
            form.status = result.status || "pending_review";
            savedForm = { ...form };
            success = "Assistent wurde zur Prüfung eingereicht.";
        } catch (e) {
            error = e.message ?? "Fehler beim Einreichen";
        } finally {
            submitting = false;
        }
    }

    // ── Die übrigen Wege durch den Lebenszyklus (Paket 7, AP4) ────────────────
    //
    // ⚠️ **Die Reichweite entscheidet, nicht der Status.** Eigene Gruppen-, Fachschafts-
    // und private Assistenten gehören der Lehrkraft: ändern, abschalten, löschen ohne
    // Rückfrage. Schulweite sind freigegeben — dort gibt es den Rückzug vor der Freigabe
    // und danach den Löschantrag, der **nichts abschaltet**.
    let schulweit = $derived(SCHOOLWIDE_SCOPES.has(form.scope));
    let zeigtKlassenstufen = $derived(form.audience !== "teacher");
    let suggestHinweis = $derived(
        SUGGEST_OPTIONS.find((o) => o.value === form.suggest)?.hinweis ?? "",
    );
    let beispielHinweis = $derived(
        listenHinweis(form.trigger_examples, "beispiel", form.suggest),
    );
    let gegenbeispielHinweis = $derived(
        listenHinweis(form.trigger_counterexamples, "gegenbeispiel", form.suggest),
    );
    let visibilityHinweis = $derived(
        VISIBILITY_OPTIONS.find((o) => o.value === form.visibility)?.hinweis ??
            "",
    );
    let loeschantragOffen = $derived(!!form.deletion_requested_at);
    // Gespeicherter Stand, nicht das Formular: Gelöscht wird, was auf dem Server steht.
    let loeschbar = $derived(!isAdmin && !isNew && loeschsperre(savedForm) === null);

    async function loeschen() {
        const geteilt = GETEILT_SCOPES.has(savedForm.scope)
            ? " Wer ihn in der Gruppe nutzt, verliert den Zugang."
            : "";
        if (!confirm(`„${savedForm.name}“ endgültig löschen?${geteilt} Die Chats mit ihm bleiben erhalten.`)) return;
        submitting = true;
        error = null;
        try {
            await deleteMyAssistant(assistantId);
            goto(backUrl);
        } catch (e) {
            error = e.message ?? "Löschen fehlgeschlagen.";
            submitting = false;
        }
    }

    async function lebenszyklus(aktion, erfolgstext) {
        if (!assistantId || isNew) return;
        submitting = true;
        error = null;
        try {
            const result = await aktion();
            form.status = result.status ?? form.status;
            form.deletion_requested_at = result.deletion_requested_at ?? null;
            form.deletion_reason = result.deletion_reason ?? null;
            savedForm = { ...form };
            success = erfolgstext;
        } catch (e) {
            error = e.message ?? "Die Aktion ist fehlgeschlagen.";
        } finally {
            submitting = false;
        }
    }

    const zurueckziehen = () =>
        lebenszyklus(
            () => withdrawMyAssistant(assistantId),
            "Die Einreichung wurde zurückgezogen — der Assistent ist wieder ein Entwurf.",
        );

    const abschalten = () =>
        lebenszyklus(
            () => disableMyAssistant(assistantId),
            "Der Assistent ist abgeschaltet und für niemanden mehr auswählbar.",
        );

    const wiederFreigeben = () =>
        lebenszyklus(() => enableMyAssistant(assistantId), "Der Assistent ist wieder aktiv.");

    // ⚠️ **Kein `prompt` für den Grund** — dieselbe Begründung wie beim Ausfall-Dialog
    // (Paket 7, AP2): einzeilig, ungestaltet, im Dunkelmodus fremd. Hier genügt ein
    // eingeblendeter Block; ein eigener Dialog wäre für ein Feld zu viel Apparat.
    let zeigeAntragFormular = $state(false);
    let antragGrund = $state("");

    async function loeschungBeantragen() {
        await lebenszyklus(
            () => requestAssistantDeletion(assistantId, antragGrund),
            "Die Löschung ist beantragt. Der Assistent bleibt nutzbar, bis die "
                + "Administration entscheidet.",
        );
        zeigeAntragFormular = false;
        antragGrund = "";
    }

    const antragZuruecknehmen = () =>
        lebenszyklus(
            () => withdrawAssistantDeletionRequest(assistantId),
            "Der Löschantrag ist zurückgenommen.",
        );

    async function approveInEditor() {
        if (!assistantId || isNew) return;
        approving = true;
        error = null;
        try {
            await approveAssistant(assistantId);
            form.status = "active";
            savedForm = { ...savedForm, status: "active" };
            success = "Assistent wurde freigegeben.";
            await refreshPendingCount();
        } catch (e) {
            error = e.message ?? "Fehler beim Freigeben";
        } finally {
            approving = false;
        }
    }

    async function rejectInEditor() {
        if (!assistantId || isNew) return;
        rejecting = true;
        error = null;
        try {
            await rejectAssistant(assistantId, rejectReason || null);
            form.status = "draft";
            form.reject_reason = rejectReason || null;
            savedForm = { ...savedForm, status: "draft", reject_reason: rejectReason || null };
            success = "Assistent wurde abgelehnt.";
            rejectDialogOpen = false;
            rejectReason = "";
            await refreshPendingCount();
        } catch (e) {
            error = e.message ?? "Fehler beim Ablehnen";
        } finally {
            rejecting = false;
        }
    }

    function openRejectDialog() {
        rejectDialogOpen = true;
        rejectReason = "";
    }

    function closeRejectDialog() {
        rejectDialogOpen = false;
        rejectReason = "";
    }

    async function toggleActivate() {
        if (!assistantId || isNew) return;
        saving = true;
        try {
            if (form.status === "active") {
                await deactivateAssistant(assistantId);
                form.status = "disabled";
                success = "Assistent wurde deaktiviert.";
            } else {
                await activateAssistant(assistantId);
                form.status = "active";
                success = "Assistent wurde aktiviert.";
            }
            savedForm = { ...savedForm, status: form.status };
        } catch (e) {
            error = e.message ?? "Fehler beim Ändern des Status";
        } finally {
            saving = false;
        }
    }

    async function doExport() {
        const a = await getMyAssistant(assistantId);
        const slug = a.name.toLowerCase().replace(/\s+/g, "-");
        await exportAssistant(assistantId, `${slug}.yaml`);
    }

    // ━━━━━━━━━━━━━━━━━━━━━━ Testchat ━━━━━━━━━━━━━━━━━━━━━

    function adjustTestTextareaHeight() {
        if (!testTextarea) return;
        testTextarea.rows = 1;
        const rows = Math.min(Math.ceil(testTextarea.scrollHeight / 24), 6);
        testTextarea.rows = rows;
        testAreaRows = rows;
    }

    function resetTestChat() {
        testConversationId = null;
        testMessages = [];
        testInput = "";
        testError = null;
    }

    function handleTestKeydown(e) {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            sendTestMessage();
        }
    }

    async function sendTestMessage() {
        if (!testInput.trim() || testIsStreaming) return;

        if (dirty) {
            await save();
            if (dirty) {
                error = "Bitte speichere zuerst den Assistenten.";
                return;
            }
        }

        const userMessage = testInput.trim();
        testInput = "";
        adjustTestTextareaHeight();

        testMessages = [
            ...testMessages,
            { role: "user", content: userMessage },
        ];
        testMessages = [...testMessages, { role: "assistant", content: "" }];
        testIsStreaming = true;
        testPhase = phaseBeginnen(Date.now());
        testError = null;

        try {
            const history = testMessages
                .slice(0, -1)
                .map((m) => ({ role: m.role, content: m.content }));
            for await (const item of streamChat(
                history,
                testConversationId,
                null,
                Number(assistantId),
                true,
            )) {
                testPhase = phaseWeiter(testPhase, item, Date.now());
                if (item.type === "start") {
                    testConversationId = item.conversationId;
                } else if (item.type === "title") {
                    // ignorieren
                } else if (typeof item === "string") {
                    const last = testMessages.length - 1;
                    testMessages[last] = {
                        ...testMessages[last],
                        content: testMessages[last].content + item,
                    };
                    testMessages = testMessages;
                }
            }
        } catch (e) {
            testError = e.message ?? "Fehler beim Testen";
            if (
                testMessages.length > 0 &&
                testMessages[testMessages.length - 1].content === ""
            ) {
                testMessages = testMessages.slice(0, -1);
            }
        } finally {
            testIsStreaming = false;
            testPhase = null;
        }
    }

    // ━━━━━━━━━━━━━━━━━━━━━━ Lifecycle ━━━━━━━━━━━━━━━━━━━━━

    onMount(load);

    // Cleanup für Search-Timeout
    onDestroy(() => {
        clearTimeout(searchTimeout);
    });

    $effect(() => {
        if (success) {
            const t = setTimeout(() => (success = null), 3000);
            return () => clearTimeout(t);
        }
    });
</script>

<div class="h-full flex flex-col">
    <!-- Kopfzeile -->
    <div
        class="flex items-center justify-between p-4 border-b border-light-ui-3 dark:border-dark-ui-3"
    >
        <div class="flex items-center gap-2">
            <!-- Ein Link (0.48): Strg-Klick und Ziel beim Überfahren; × heißt „Schließen“. -->
            <a
                href={backUrl}
                class="flex items-center gap-2 text-light-tx-2 dark:text-dark-tx-2 hover:text-light-tx dark:hover:text-dark-tx"
            >
                <X class="w-4 h-4" />
                Schließen
            </a>
            <span class="text-light-tx-2 dark:text-dark-tx-2">/</span>
            <Bot class="w-5 h-5 text-light-bl dark:text-dark-bl" />
            <h1 class="text-xl font-bold text-light-tx dark:text-dark-tx">
                {isNew
                    ? "Neuer Assistent"
                    : form.name || "Assistent bearbeiten"}
            </h1>
        </div>
        <div class="flex items-center gap-2">
            {#if !isNew && assistantId}
                <button
                    onclick={resetTestChat}
                    disabled={testIsStreaming}
                    class="px-3 py-1.5 bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx rounded-lg
                 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50
                 flex items-center gap-1.5 text-sm"
                >
                    <RotateCcw class="w-4 h-4" />
                    Neuer Test
                </button>
            {/if}

            {#if isAdmin}
                <!-- Admin: Speichern + Aktivieren/Deaktivieren + Exportieren -->
                {#if !isNew}
                    {#if form.status === "pending_review"}
                        <!-- Admin bei pending_review: Freigeben/Ablehnen -->
                        <button
                            onclick={approveInEditor}
                            disabled={saving || approving}
                            class="px-3 py-1.5 text-sm rounded-lg bg-light-gr/10 dark:bg-dark-gr/10 text-light-gr dark:text-dark-gr
                   hover:bg-light-gr/20 dark:hover:bg-dark-gr/20 transition-colors
                   flex items-center gap-1.5 disabled:opacity-50"
                        >
                            {#if approving}
                                <Loader2 class="w-4 h-4 animate-spin" />
                                Freigeben...
                            {:else}
                                <Check class="w-4 h-4" />
                                Freigeben
                            {/if}
                        </button>
                        <button
                            onclick={openRejectDialog}
                            disabled={saving}
                            class="px-3 py-1.5 text-sm rounded-lg bg-light-re/10 dark:bg-dark-re/10 text-light-re dark:text-dark-re
                   hover:bg-light-re/20 dark:hover:bg-dark-re/20 transition-colors
                   flex items-center gap-1.5 disabled:opacity-50"
                        >
                            <X class="w-4 h-4" />
                            Ablehnen
                        </button>
                    {:else}
                        <!-- Admin bei anderen Status: Aktivieren/Deaktivieren -->
                        <button
                            onclick={toggleActivate}
                            disabled={saving}
                            class="px-3 py-1.5 text-sm rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                       text-light-tx dark:text-dark-tx
                       hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors
                       flex items-center gap-1.5 disabled:opacity-50"
                        >
                            {#if form.status === "active"}
                                <EyeOff class="w-4 h-4" />
                                Deaktivieren
                            {:else}
                                <Eye class="w-4 h-4" />
                                Aktivieren
                            {/if}
                        </button>
                    {/if}
                {/if}
            {/if}

            <!-- Export-Button für alle Rollen — nur bei aktiven Assistenten -->
            {#if !isNew && form.status === "active"}
                <button
                    onclick={doExport}
                    disabled={saving}
                    class="px-3 py-1.5 bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx rounded-lg
                   hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50
                   flex items-center gap-1.5 text-sm"
                >
                    <Download class="w-4 h-4" />
                    Exportieren
                </button>
            {/if}

            <button
                onclick={save}
                disabled={saving ||
                    !dirty ||
                    !form.name.trim() ||
                    !form.system_prompt.trim()}
                class="px-4 py-2 bg-primary dark:bg-primary-dark text-on-fill rounded-lg
               hover:opacity-90 transition-opacity disabled:opacity-50 flex items-center gap-2"
            >
                {#if saving}
                    <Loader2 class="w-4 h-4 animate-spin" />
                    Speichern...
                {:else}
                    <Check class="w-4 h-4" />
                    Speichern
                {/if}
            </button>

            {#if !isAdmin && !isNew && form.status === "pending_review"}
                <button
                    onclick={zurueckziehen}
                    disabled={submitting}
                    class="px-3 py-1.5 bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx rounded-lg
                   hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50 text-sm"
                >
                    Einreichung zurückziehen
                </button>
            {/if}

            {#if !isAdmin && !isNew && !schulweit && form.status === "active"}
                <button
                    onclick={abschalten}
                    disabled={submitting}
                    class="px-3 py-1.5 bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx rounded-lg
                   hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50 text-sm"
                >
                    Abschalten
                </button>
            {/if}

            {#if !isAdmin && !isNew && !schulweit && form.status === "disabled"}
                <button
                    onclick={wiederFreigeben}
                    disabled={submitting}
                    class="px-3 py-1.5 bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx rounded-lg
                   hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50 text-sm"
                >
                    Wieder freigeben
                </button>
            {/if}

            {#if loeschbar}
                <button
                    onclick={loeschen}
                    disabled={submitting}
                    class="px-3 py-1.5 bg-light-ui dark:bg-dark-ui text-light-re dark:text-dark-re rounded-lg
                   hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50 text-sm"
                >
                    Löschen
                </button>
            {/if}

            {#if !isAdmin && !isNew && schulweit && !isDraft && form.status !== "pending_review"}
                <button
                    onclick={() => {
                        if (loeschantragOffen) antragZuruecknehmen();
                        else zeigeAntragFormular = !zeigeAntragFormular;
                    }}
                    disabled={submitting}
                    class="px-3 py-1.5 bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx rounded-lg
                   hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50 text-sm"
                >
                    {loeschantragOffen ? "Löschantrag zurücknehmen" : "Löschung beantragen"}
                </button>
            {/if}

            {#if !isAdmin && isDraft && !isNew}
                <button
                    onclick={submitAssistant}
                    disabled={submitting || dirty}
                    class="px-4 py-2 bg-light-ye dark:bg-dark-ye text-light-tx dark:text-dark-tx rounded-lg
                 hover:opacity-90 transition-opacity disabled:opacity-50 flex items-center gap-2"
                >
                    {#if submitting}
                        <Loader2 class="w-4 h-4 animate-spin" />
                        Einreichen...
                    {:else}
                        <Send class="w-4 h-4" />
                        Einreichen
                    {/if}
                </button>
            {/if}
        </div>
    </div>

    <!-- Hauptbereich: Zweispaltiges Layout -->
    <div class="flex-1 flex overflow-y-auto">
        <!-- Linke Spalte: Editor (ca. 45%) -->
        <div
            class="flex-1 min-w-0 lg:w-[45%] border-r border-light-ui-3 dark:border-dark-ui-3 p-4 overflow-y-auto"
        >
            {#if error}
                <div class="mb-4">
                    <ErrorBanner
                        message={error}
                        onClose={() => (error = null)}
                    />
                </div>
            {/if}
            {#if success}
                <div class="mb-4">
                    <SuccessBanner
                        message={success}
                        onClose={() => (success = null)}
                    />
                </div>
            {/if}

            {#if loeschantragOffen}
                <div
                    class="mb-4 rounded-lg border border-light-ye/40 dark:border-dark-ye/40
                           bg-light-ye/5 dark:bg-dark-ye/10 p-3"
                >
                    <p class="text-sm text-light-tx dark:text-dark-tx font-medium">
                        Löschung beantragt
                    </p>
                    <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 mt-1">
                        Der Assistent bleibt nutzbar, bis die Administration entscheidet.
                        {#if form.deletion_reason}
                            Begründung: „{form.deletion_reason}"
                        {/if}
                    </p>
                </div>
            {:else if zeigeAntragFormular}
                <div
                    class="mb-4 rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                           bg-light-bg-2 dark:bg-dark-bg-2 p-3"
                >
                    <label
                        for="loeschantrag-grund"
                        class="block text-xs font-medium text-light-tx-2 dark:text-dark-tx-2 mb-1"
                    >
                        Warum soll der Assistent gelöscht werden?
                        <span class="font-normal">(optional)</span>
                    </label>
                    <textarea
                        id="loeschantrag-grund"
                        bind:value={antragGrund}
                        rows="2"
                        class="w-full px-3 py-2 text-sm bg-light-bg dark:bg-dark-bg border
                               border-light-ui-3 dark:border-dark-ui-3 rounded-lg
                               text-light-tx dark:text-dark-tx outline-none
                               focus:border-primary dark:focus:border-primary-dark resize-y"
                    ></textarea>
                    <div class="flex justify-end gap-2 mt-2">
                        <button
                            onclick={() => { zeigeAntragFormular = false; antragGrund = ""; }}
                            class="px-3 py-1.5 text-sm rounded-lg text-light-tx-2 dark:text-dark-tx-2
                                   hover:bg-light-bg dark:hover:bg-dark-bg transition-colors"
                        >
                            Abbrechen
                        </button>
                        <button
                            onclick={loeschungBeantragen}
                            disabled={submitting}
                            class="px-3 py-1.5 text-sm rounded-lg font-medium bg-primary
                                   dark:bg-primary-dark text-on-fill hover:opacity-90
                                   transition-opacity disabled:opacity-50"
                        >
                            Antrag stellen
                        </button>
                    </div>
                </div>
            {/if}

            {#if loading}
                <div class="flex justify-center py-8">
                    <Loader2
                        class="w-6 h-6 animate-spin text-light-tx-2 dark:text-dark-tx-2"
                    />
                </div>
            {:else}
                <div class="space-y-4">
                    <!-- Name & Beschreibung -->
                    <div class="space-y-2">
                        <label
                            for="ae-name"
                            class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                        >
                            Name *
                        </label>
                        <input
                            id="ae-name"
                            bind:value={form.name}
                            disabled={!canEdit}
                            type="text"
                            placeholder="Name des Assistenten"
                            class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                     bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                     px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                        />
                    </div>

                    <div class="space-y-2">
                        <label
                            for="ae-description"
                            class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                        >
                            Beschreibung
                        </label>
                        <textarea
                            id="ae-description"
                            bind:value={form.description}
                            disabled={!canEdit}
                            rows="2"
                            placeholder="Kurze Beschreibung des Assistenten"
                            class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                     bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                     px-3 py-2 resize-none disabled:opacity-50 disabled:cursor-not-allowed"
                        ></textarea>
                    </div>

                    <!-- Fach-Dropdown -->
                    <div class="space-y-2">
                        <label
                            for="ae-subject"
                            class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                        >
                            Fach
                        </label>
                        <select
                            id="ae-subject"
                            bind:value={form.subject_id}
                            disabled={!canEdit || gruppenFach !== null}
                            aria-describedby={gruppenFach !== null ? "ae-subject-hinweis" : undefined}
                            class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                     bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                     px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                            <option value="">— Kein Fach —</option>
                            {#each faecherAuswahl as subject (subject.id)}
                                <option value={subject.id}
                                    >{subject.name}</option
                                >
                            {/each}
                        </select>
                        {#if gruppenFach !== null}
                            <p id="ae-subject-hinweis" class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Kommt aus der gewählten Gruppe.
                            </p>
                        {/if}
                    </div>

                    <!-- System-Prompt -->
                    <div class="space-y-2">
                        <label
                            for="ae-system-prompt"
                            class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                        >
                            System-Prompt *
                        </label>
                        <textarea
                            id="ae-system-prompt"
                            bind:value={form.system_prompt}
                            disabled={!canEdit}
                            rows="8"
                            placeholder="System-Prompt für den Assistenten..."
                            class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                     bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                     px-3 py-2 resize-none font-mono text-sm disabled:opacity-50 disabled:cursor-not-allowed"
                        ></textarea>
                        {#if angehaengteBausteine.length > 0}
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Dahinter hängt die Plattform: {angehaengteBausteine.join(", ")}.
                            </p>
                        {/if}
                    </div>

                    <!-- Modell & Parameter -->
                    <div class="space-y-2">
                        <ModellWahl
                            id="ae-model"
                            variante="voll"
                            modelle={models}
                            bind:wert={form.model}
                            disabled={!canEdit}
                            vorgabe="Schulweiter Standard"
                            platzhalter="leer = schulweiter Standard"
                        />
                        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                            Ohne Auswahl nutzt der Assistent das schulweit eingestellte
                            Standardmodell und folgt einem späteren Wechsel automatisch. Ein
                            fest gewähltes Modell bindet ihn daran — er funktioniert dann
                            nicht mehr, sobald es aus der Modell-Konfiguration entfällt.
                            Für die Fähigkeiten (Suche in der Bibliothek, Unterrichtsplanung, Bilder)
                            ist ein Modell mit ⚙ nötig.
                        </p>
                    </div>

                    <div class="grid grid-cols-2 gap-4">
                        <div class="space-y-2">
                            <label
                                for="ae-temperature"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Temperatur
                            </label>
                            <input
                                id="ae-temperature"
                                bind:value={form.temperature}
                                disabled={!canEdit}
                                type="number"
                                min="0"
                                max="2"
                                step="0.1"
                                placeholder="0.7"
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                            />
                        </div>
                        <div class="space-y-2">
                            <label
                                for="ae-max-tokens"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Max. Tokens
                            </label>
                            <input
                                id="ae-max-tokens"
                                bind:value={form.max_tokens}
                                disabled={!canEdit}
                                type="number"
                                min="1"
                                placeholder="1000"
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                            />
                        </div>
                    </div>

                    <!-- Zielgruppe & Freigabe -->
                    <div class="grid grid-cols-2 gap-4">
                        <div class="space-y-2">
                            <label
                                for="ae-audience"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Zielgruppe
                            </label>
                            <select
                                id="ae-audience"
                                bind:value={form.audience}
                                disabled={!canEdit}
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                            >
                                {#each AUDIENCE_OPTIONS as opt}
                                    <option value={opt.value}
                                        >{opt.label}</option
                                    >
                                {/each}
                            </select>
                        </div>
                        <div class="space-y-2">
                            <label
                                for="ae-scope"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Freigabe für
                            </label>
                            <select
                                id="ae-scope"
                                bind:value={form.scope}
                                disabled={!canEdit}
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                            >
                                {#each SCOPE_OPTIONS as opt}
                                    <option value={opt.value}
                                        >{opt.label}</option
                                    >
                                {/each}
                            </select>
                        </div>
                    </div>

                    <!-- Hinweis: all-Assistenten verhalten sich rollenabhängig (D1) -->
                    {#if form.audience === "all"}
                        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 -mt-2">
                            Bei der Zielgruppe „Alle" verhält sich der Assistent für
                            <strong>Schüler:innen</strong> pädagogisch geformt (Denkanstöße statt
                            Komplettlösungen) und für <strong>Lehrkräfte</strong> direkt und
                            vollständig.
                        </p>
                    {/if}

                    <!-- Fachschaft = Teilen unter Lehrkräften (0.32, F3 a) — erreicht keine Schüler:in -->
                    {#if fachschaftHinweis(form)}
                        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 -mt-2">
                            {fachschaftHinweis(form)}
                        </p>
                    {/if}

                    <!-- Lernverhalten-Leitplanken (nur Schüler-Zielgruppen) -->
                    {#if showAugmentations}
                        <div
                            class="space-y-2 rounded-lg border border-light-ui-3 dark:border-dark-ui-3 p-3"
                        >
                            <span
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Lernverhalten-Leitplanken
                            </span>
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Gelten nur für Schüler:innen. Abgewählte Leitplanken werden für
                                diesen Assistenten nicht angewendet.
                            </p>
                            {#each augmentations as aug (aug.key)}
                                <label
                                    class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx cursor-pointer"
                                >
                                    <input
                                        type="checkbox"
                                        checked={isAugmentationActive(aug.key)}
                                        disabled={!canEdit}
                                        onchange={(e) =>
                                            toggleAugmentation(
                                                aug.key,
                                                e.currentTarget.checked,
                                            )}
                                        class="rounded border-light-ui-3 dark:border-dark-ui-3"
                                    />
                                    {aug.label}
                                </label>
                            {/each}
                        </div>
                    {/if}

                    <!-- scope_group_id (konditionell) -->
                    {#if needsGroup(form.scope)}
                        <div class="space-y-2">
                            <label
                                for="ae-scope-group"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Gruppe
                            </label>
                            {#if getFilteredGroups(form.scope).length > 0}
                                <select
                                    id="ae-scope-group"
                                    bind:value={form.scope_group_id}
                                    disabled={!canEdit}
                                    class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                         bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                         px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                                >
                                    <option value=""
                                        >— Gruppe auswählen —</option
                                    >
                                    {#each getFilteredGroups(form.scope) as group}
                                        <option value={group.id}
                                            >{group.name}</option
                                        >
                                    {/each}
                                </select>
                            {:else}
                                <p
                                    class="text-sm text-light-tx-3 dark:text-dark-tx-3 italic"
                                >
                                    Keine passenden Gruppen gefunden.
                                </p>
                            {/if}
                        </div>
                    {/if}

                    <!-- Klassenstufen (unabhängig von der Freigabe, nur für Schüler:innen) -->
                    {#if zeigtKlassenstufen}
                        <div class="grid grid-cols-2 gap-4">
                            <div class="space-y-2">
                                <label
                                    for="ae-min-grade"
                                    class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                                >
                                    Klassenstufe von
                                </label>
                                <input
                                    id="ae-min-grade"
                                    bind:value={form.min_grade}
                                    disabled={!canEdit}
                                    type="number"
                                    min={STUDENT_GRADES[0]}
                                    max={STUDENT_GRADES.at(-1)}
                                    placeholder={String(STUDENT_GRADES[0])}
                                    class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                         bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                         px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                                />
                            </div>
                            <div class="space-y-2">
                                <label
                                    for="ae-max-grade"
                                    class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                                >
                                    Klassenstufe bis
                                </label>
                                <input
                                    id="ae-max-grade"
                                    bind:value={form.max_grade}
                                    disabled={!canEdit}
                                    type="number"
                                    min={STUDENT_GRADES[0]}
                                    max={STUDENT_GRADES.at(-1)}
                                    placeholder={String(STUDENT_GRADES.at(-1))}
                                    class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                         bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                         px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                                />
                            </div>
                        </div>
                        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 -mt-2">
                            Schüler:innen außerhalb dieser Stufen sehen und nutzen den Assistenten
                            nicht. Leer heißt: keine Grenze. Für Lehrkräfte gilt die Stufe nicht.
                        </p>
                    {/if}

                    <!-- Sichtbarkeit in Übersichten -->
                    <div class="space-y-2">
                        <label
                            for="ae-visibility"
                            class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                        >
                            Sichtbarkeit
                        </label>
                        <select
                            id="ae-visibility"
                            bind:value={form.visibility}
                            disabled={!canEdit}
                            class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                            {#each VISIBILITY_OPTIONS as opt (opt.value)}
                                <option value={opt.value}>{opt.label}</option>
                            {/each}
                        </select>
                        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                            {visibilityHinweis} Wer den Assistenten nutzen darf, legt „Freigabe für“
                            fest.
                        </p>
                        {#if form.visibility === "hidden" && form.id}
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Link zum Verteilen:
                                <code class="select-all text-light-tx dark:text-dark-tx"
                                    >{`${location.origin}/chat?assistant_id=${form.id}`}</code
                                >
                            </p>
                        {/if}
                    </div>

                    <!-- Tags -->
                    <div class="space-y-2">
                        <label
                            for="ae-tags"
                            class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                        >
                            Tags (kommagetrennt)
                        </label>
                        <input
                            id="ae-tags"
                            bind:value={form.tags}
                            disabled={!canEdit}
                            type="text"
                            placeholder="mathe, physik, hilfe"
                            class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                     bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                     px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                        />
                    </div>

                    <!-- Kontext-Dokumente -->
                    <div class="space-y-3">
                        <div class="flex items-center justify-between">
                          <span class="block text-sm font-medium text-light-tx dark:text-dark-tx">
                            Kontext-Dokumente
                          </span>
                          <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                            {totalTokens.toLocaleString("de")} / {MAX_TOTAL_TOKENS.toLocaleString("de")} Tokens
                          </span>
                        </div>

                        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                          Gehen bei jeder Nachricht vollständig mit — anders als Bausteine aus der
                          Bibliothek, die nur bei passender Frage dazukommen. Das kostet bei
                          jeder Nachricht mit. Im Chat sehen alle, auch Schüler:innen, die
                          Dateinamen: Wähle sie so, dass sie sagen, was drinsteht
                          (etwa „PSE mit Schulwerten“).
                        </p>

                        <!-- Datenschutz (0.72.1, Plan „Hinweis beim Hochladen“, F4): fest, nicht
                             abschaltbar — ein Dokument erreicht alle, die den Assistenten nutzen. -->
                        <p class="text-xs text-light-tx dark:text-dark-tx">
                          <strong>Keine Daten von Schüler:innen.</strong> Der Inhalt geht in jede
                          Antwort dieses Assistenten, an den KI-Anbieter und an alle, die ihn
                          nutzen. Namen, Noten oder Bemerkungen zu Einzelnen gehören nicht hinein.
                        </p>

                        <!-- Token-Fortschrittsbalken -->
                        <div class="h-1.5 w-full rounded-full bg-light-ui-2 dark:bg-dark-ui-2 overflow-hidden">
                          <div
                            class="h-full rounded-full transition-all"
                            class:bg-light-gr={totalTokens < WARN_TOKENS}
                            class:dark:bg-dark-gr={totalTokens < WARN_TOKENS}
                            class:bg-light-ye={totalTokens >= WARN_TOKENS && totalTokens < MAX_TOTAL_TOKENS}
                            class:dark:bg-dark-ye={totalTokens >= WARN_TOKENS && totalTokens < MAX_TOTAL_TOKENS}
                            class:bg-light-re={totalTokens >= MAX_TOTAL_TOKENS}
                            class:dark:bg-dark-re-fill={totalTokens >= MAX_TOTAL_TOKENS}
                            style="width: {Math.min((totalTokens / MAX_TOTAL_TOKENS) * 100, 100)}%"
                          ></div>
                        </div>

                        <!-- Warnhinweis ab 10 000 Tokens -->
                        {#if totalTokens >= WARN_TOKENS}
                          <p class="text-xs text-light-ye dark:text-dark-ye">
                            Diese Dokumente verbrauchen bei jedem Chat-Turn ca. {totalTokens.toLocaleString("de")} Tokens Kontext.
                            Bei langen Gesprächen kann das Kontextfenster erschöpft werden.
                          </p>
                        {/if}

                        <!-- Hochgeladene Dokumente -->
                        {#if documents.length > 0}
                          <ul class="space-y-1.5">
                            {#each documents as doc (doc.id)}
                              <li class="flex items-center justify-between gap-3 px-3 py-2 rounded-lg
                          bg-light-bg-2 dark:bg-dark-bg-2 border border-light-ui-3 dark:border-dark-ui-3">
                                <div class="flex-1 min-w-0">
                                  <span class="text-sm text-light-tx dark:text-dark-tx truncate block">{doc.filename}</span>
                                  <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    {(doc.size_bytes / 1024).toFixed(1)} KB · ~{doc.token_estimate.toLocaleString("de")} Tokens
                                  </span>
                                </div>
                                <button
                                  type="button"
                                  onclick={() => handleDocDelete(doc.id)}
                                  class="p-1.5 rounded-md hover:bg-light-re/10 dark:hover:bg-dark-re/10
                         text-light-tx-2 dark:text-dark-tx-2 hover:text-light-re dark:hover:text-dark-re
                         transition-colors shrink-0"
                                  title="Dokument entfernen"
                                >
                                  <Trash2 size={14} />
                                </button>
                              </li>
                            {/each}
                          </ul>
                        {/if}

                        <!-- Upload-Button (ausgeblendet wenn Limit erreicht).
                             ⚠️ `relative` hält das `sr-only`-Feld im Rahmen: Ohne positionierten
                             Vorfahren lag es absolut zur Seite und verlängerte sie um ein paar
                             hundert Pixel leeren Raum (0.27, Schritt 1). -->
                        {#if documents.length < MAX_DOCS}
                          <label class="relative flex items-center gap-2 px-3 py-2 rounded-lg border border-dashed
                         border-light-ui-3 dark:border-dark-ui-3 cursor-pointer
                         hover:border-primary dark:hover:border-primary-dark
                         text-sm text-light-tx-2 dark:text-dark-tx-2 transition-colors
                         {docUploading ? 'opacity-50 pointer-events-none' : ''}">
                            <Upload size={14} />
                            {#if docUploading}
                              Wird hochgeladen…
                            {:else}
                              PDF, TXT oder Markdown hochladen (max. 2 MB)
                            {/if}
                            <input
                              type="file"
                              accept=".pdf,.txt,.md"
                              class="sr-only"
                              onchange={handleDocUpload}
                              disabled={docUploading}
                            />
                          </label>
                        {:else}
                          <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                            Maximal {MAX_DOCS} Dokumente erreicht.
                          </p>
                        {/if}

                        <!-- Fehlermeldung -->
                        {#if docError}
                          <p class="text-sm text-light-re dark:text-dark-re">{docError}</p>
                        {/if}
                    </div>

                    <!-- Wissenskontext (KS-Phase-3 Schritt 5) -->
                    <div class="space-y-3">
                        <h3 class="block text-sm font-medium text-light-tx dark:text-dark-tx">
                            Wissenskontext
                        </h3>

                        <div class="anchor-search relative">
                            <input
                                type="text"
                                placeholder="Wissensgebiet suchen…"
                                bind:value={anchorQuery}
                                oninput={searchAnchorNodes}
                                disabled={!canEdit}
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                         bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                         px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                            />
                            {#if anchorSearchLoading}
                                <div class="absolute right-3 top-1/2 -translate-y-1/2">
                                    <Loader2 class="w-4 h-4 animate-spin text-light-tx-2 dark:text-dark-tx-2" />
                                </div>
                            {/if}
                            {#if anchorSearchResults.length > 0 && anchorQuery.length >= 2}
                                <ul class="absolute top-full left-0 right-0 mt-1 z-10 max-h-48 overflow-y-auto
                            border border-light-ui-3 dark:border-dark-ui-3 rounded-lg
                            bg-light-bg-2 dark:bg-dark-bg-2 shadow-lg">
                                    {#each anchorSearchResults as node}
                                        <li class="px-3 py-2 hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 cursor-pointer">
                                            <button
                                                type="button"
                                                onclick={() => addAnchor(node)}
                                                class="w-full text-left flex items-center gap-2 text-light-tx dark:text-dark-tx"
                                            >
                                                <span>{node.title}</span>
                                                {#if node.content_type}
                                                    <span class="text-xs text-light-tx-2 dark:text-dark-tx-2
                                                        bg-light-ui-2 dark:bg-dark-ui-2 px-1.5 py-0.5 rounded-full">
                                                        {node.content_type}
                                                    </span>
                                                {/if}
                                            </button>
                                        </li>
                                    {/each}
                                </ul>
                            {/if}
                        </div>

                        <div class="anchor-tags flex flex-wrap gap-2">
                            {#each retrievalAnchors as anchor}
                                <span class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg
                            bg-light-bg-2 dark:bg-dark-bg-2 border border-light-ui-3 dark:border-dark-ui-3
                            text-sm text-light-tx dark:text-dark-tx">
                                    {anchor.node_title}
                                    <button
                                        type="button"
                                        onclick={() => removeAnchor(anchor)}
                                        disabled={!canEdit}
                                        class="p-0.5 rounded-md hover:bg-light-re/10 dark:hover:bg-dark-re/10
                               text-light-tx-2 dark:text-dark-tx-2 hover:text-light-re dark:hover:text-dark-re
                               transition-colors disabled:opacity-50"
                                        title="Anker entfernen"
                                    >
                                        <X size={12} />
                                    </button>
                                </span>
                            {/each}
                        </div>

                        {#if anchorError}
                            <p class="text-sm text-light-re dark:text-dark-re">{anchorError}</p>
                        {/if}

                        {#if retrievalAnchors.length > 0}
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Der Assistent sucht in allen Bausteinen, die diesen Wissensgebieten zugeordnet sind.
                            </p>
                        {/if}
                    </div>

                    <!-- Vorschlag im Chat (Päckchen C1, Schritt 4) -->
                    <div
                        class="space-y-3 rounded-lg border border-light-ui-3 dark:border-dark-ui-3 p-3"
                    >
                        <h3 class="block text-sm font-medium text-light-tx dark:text-dark-tx">
                            Vorschlag im Chat
                        </h3>
                        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                            Passt eine Nachricht im normalen Chat zu diesem Assistenten, kann der
                            Chat ihn anbieten — zunächst nur Schüler:innen, und nur, wer ihn nutzen
                            darf.
                        </p>
                        <div class="space-y-2">
                            <label
                                for="ae-suggest"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Vorschlagen
                            </label>
                            <select
                                id="ae-suggest"
                                bind:value={form.suggest}
                                disabled={!canEdit}
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                            >
                                {#each SUGGEST_OPTIONS as opt (opt.value)}
                                    <option value={opt.value}>{opt.label}</option>
                                {/each}
                            </select>
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                {suggestHinweis}
                            </p>
                            {#if form.suggest !== "never" && form.visibility === "hidden"}
                                <WarningBanner
                                    message="Versteckte Assistenten werden nicht vorgeschlagen."
                                />
                            {/if}
                        </div>
                        {#if form.suggest !== "never"}
                            <div class="space-y-1">
                                <label
                                    for="ae-suggestion-text"
                                    class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                                >
                                    Satz im Vorschlag
                                </label>
                                <input
                                    id="ae-suggestion-text"
                                    type="text"
                                    bind:value={form.suggestion_text}
                                    maxlength={VORSCHLAGSTEXT_MAX}
                                    disabled={!canEdit}
                                    aria-describedby="ae-suggestion-text-hinweis"
                                    placeholder="Für Rechenaufgaben mit Massen und Stoffmengen gibt es einen Assistenten, der dich begleitet."
                                    class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                                />
                                <p id="ae-suggestion-text-hinweis" class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    Ein Satz für Schüler:innen: wobei der Assistent hilft. Steht im Vorschlag unter
                                    seinem Namen und hilft der Plattform, ihn zuzuordnen. Leer = Beschreibung.
                                    {form.suggestion_text.length} / {VORSCHLAGSTEXT_MAX}
                                </p>
                            </div>
                        {/if}
                        {#if isAdmin && form.suggest === "specific"}
                            <div class="space-y-1">
                                <label
                                    for="ae-fallbacks"
                                    class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                                >
                                    Darunter anbieten
                                </label>
                                <p id="ae-fallbacks-hinweis" class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    Allgemeine Assistenten, die im Vorschlag unter diesem stehen — etwa
                                    „naturwissenschaftliche Aufgaben“ unter einem Chemie-Assistenten.
                                    Höchstens {RUECKFAELLE_MAX}, angeboten werden die mit „Allgemein für ein Gebiet“.
                                </p>
                                <ChipAuswahl
                                    id="ae-fallbacks"
                                    beschreibung="ae-fallbacks-hinweis"
                                    eintraege={rueckfallAssistenten
                                        .filter((x) => x.id !== Number(assistantId))
                                        .map((x) => ({ wert: x.id, name: x.name }))}
                                    platzhalter="Rückfall-Assistent hinzufügen…"
                                    farbpunkt={false}
                                    bind:gewaehlt={form.fallbacks}
                                />
                                {#if form.fallbacks.length > RUECKFAELLE_MAX}
                                    <WarningBanner
                                        message={`Höchstens ${RUECKFAELLE_MAX} Rückfall-Assistenten — so wird nicht gespeichert.`}
                                    />
                                {/if}
                            </div>
                        {/if}
                        <div class="space-y-1">
                            <label
                                for="ae-trigger-examples"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Auslöser-Beispiele
                            </label>
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Eine Nachricht je Zeile: typische erste Nachrichten in Schülersprache, auch mit Halbsätzen und Tippfehlern. {EMPFOHLEN_MIN}–{EMPFOHLEN_MAX} Stück.
                            </p>
                            <textarea
                                id="ae-trigger-examples"
                                bind:value={form.trigger_examples}
                                disabled={!canEdit}
                                rows="5"
                                placeholder="Wie viel g CO2 entstehen, wenn man 10 g Kohlenstoff verbrennt?"
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed font-mono text-sm"
                            ></textarea>
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                {beispielHinweis.zaehler}
                            </p>
                            {#if beispielHinweis.fehler}
                                <ErrorBanner message={beispielHinweis.fehler} />
                            {:else if beispielHinweis.warnung}
                                <WarningBanner message={beispielHinweis.warnung} />
                            {/if}
                        </div>
                        <div class="space-y-1">
                            <label
                                for="ae-trigger-counterexamples"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Gegenbeispiele
                            </label>
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Was nicht hierher gehört, aber ähnlich klingt — etwa Aufgaben des Nachbarassistenten oder Verständnisfragen, die im Chat bleiben sollen.
                            </p>
                            <textarea
                                id="ae-trigger-counterexamples"
                                bind:value={form.trigger_counterexamples}
                                disabled={!canEdit}
                                rows="5"
                                placeholder="Was ist eigentlich ein Mol?"
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed font-mono text-sm"
                            ></textarea>
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                {gegenbeispielHinweis.zaehler}
                            </p>
                            {#if gegenbeispielHinweis.fehler}
                                <ErrorBanner message={gegenbeispielHinweis.fehler} />
                            {:else if gegenbeispielHinweis.warnung}
                                <WarningBanner message={gegenbeispielHinweis.warnung} />
                            {/if}
                        </div>
                    </div>

                    <!-- Verfügbarkeit -->
                    <div class="grid grid-cols-2 gap-4">
                        <div class="space-y-2">
                            <label
                                for="ae-available-from"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Verfügbar von
                            </label>
                            <input
                                id="ae-available-from"
                                bind:value={form.available_from}
                                disabled={!canEdit}
                                type="date"
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                            />
                        </div>
                        <div class="space-y-2">
                            <label
                                for="ae-available-until"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Verfügbar bis
                            </label>
                            <input
                                id="ae-available-until"
                                bind:value={form.available_until}
                                disabled={!canEdit}
                                type="date"
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
                            />
                        </div>
                    </div>

                    <p class="text-xs text-light-tx-2 dark:text-dark-tx-2 flex items-center gap-1.5">
                        {#if form.available_from || form.available_until}
                            <span class="inline-block w-1.5 h-1.5 rounded-full bg-light-gr dark:bg-dark-gr shrink-0"></span>
                        {:else}
                            <span class="inline-block w-1.5 h-1.5 rounded-full bg-light-ui-3 dark:bg-dark-ui-3 shrink-0"></span>
                        {/if}
                        {availabilitySummary}
                    </p>

                    <!-- Alle: „stellt her“ (0.40) -->
                    {#if produktarten.length}
                        <fieldset class="space-y-2">
                            <legend class="block text-sm font-medium text-light-tx dark:text-dark-tx">
                                Stellt her
                            </legend>
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Was dieser Assistent herstellt. Mit einer Angabe gilt er als
                                <strong>Werkzeug</strong>: In der Assistentenliste trägt er eine
                                Marke und lässt sich danach filtern. Nichts gewählt = er begleitet,
                                statt etwas abzuliefern.
                            </p>
                            <div class="flex flex-wrap gap-x-4 gap-y-1">
                                <!-- „erstellt Curricula“ nur für Admins (0.46), wie die Fähigkeit. -->
                                {#each produktarten.filter((a) => isAdmin || a.id !== 'curriculum' || form.produces.includes('curriculum')) as art (art.id)}
                                    <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx cursor-pointer">
                                        <input
                                            type="checkbox"
                                            checked={form.produces.includes(art.id)}
                                            onchange={(e) => (form.produces = umgeschaltet(
                                                form.produces, art.id, e.currentTarget.checked, produktarten,
                                            ))}
                                            class="rounded border-light-ui-3 dark:border-dark-ui-3"
                                        />
                                        {art.filter}
                                    </label>
                                {/each}
                            </div>
                        </fieldset>
                    {/if}

                    <!-- Admin-only: Sortier-Reihenfolge + Fähigkeiten -->
                    {#if isAdmin}
                        <div class="space-y-2">
                            <label
                                for="ae-sort-order"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Sortier-Reihenfolge
                            </label>
                            <input
                                id="ae-sort-order"
                                bind:value={form.sort_order}
                                type="number"
                                placeholder="0"
                                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2"
                            />
                        </div>

                        <div class="space-y-2">
                            <span class="block text-sm font-medium text-light-tx dark:text-dark-tx">
                                Fähigkeiten
                            </span>
                            <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Was dieser Assistent im Chat kann. Was er herstellt, steht
                                oben unter „Stellt her“.
                            </p>
                            <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx cursor-pointer">
                                <input
                                    type="checkbox"
                                    checked={form.tool_groups.includes('planning')}
                                    onchange={(e) => faehigkeitSetzen('planning', e.currentTarget.checked)}
                                    class="rounded border-light-ui-3 dark:border-dark-ui-3"
                                />
                                Unterrichtsplanung
                                <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    (Jahresplan, Slot-Zuweisung, Themen)
                                </span>
                            </label>
                            <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx cursor-pointer">
                                <input
                                    type="checkbox"
                                    checked={form.tool_groups.includes('lesson_planning')}
                                    onchange={(e) => faehigkeitSetzen('lesson_planning', e.currentTarget.checked)}
                                    class="rounded border-light-ui-3 dark:border-dark-ui-3"
                                />
                                Stundenplanung
                                <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    (Phasen, Stundenziel, Kompetenzen)
                                </span>
                            </label>
                            <!-- Curriculum-Entwurf (0.46): vergibt nur ein Admin, und nur für die
                                 Zielgruppe Lehrkräfte — der Server prüft dasselbe. -->
                            {#if isAdmin}
                                <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx cursor-pointer">
                                    <input
                                        type="checkbox"
                                        checked={form.tool_groups.includes('curriculum_planning')}
                                        disabled={form.audience !== 'teacher' && !form.tool_groups.includes('curriculum_planning')}
                                        onchange={(e) => faehigkeitSetzen('curriculum_planning', e.currentTarget.checked)}
                                        class="rounded border-light-ui-3 dark:border-dark-ui-3"
                                    />
                                    Curriculum-Entwurf
                                    <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                        (Kapitel, Lernsequenzen, Kompetenzen; schreibt nur in Entwürfe; nur mit Zielgruppe Lehrkräfte)
                                    </span>
                                </label>
                                {#if form.tool_groups.includes('curriculum_planning') && form.audience !== 'teacher'}
                                    <p class="text-xs text-light-re dark:text-dark-re">
                                        Curriculum-Entwurf gibt es nur für die Zielgruppe Lehrkräfte.
                                    </p>
                                {/if}
                            {/if}
                            <label class="flex items-center gap-2 text-sm text-light-tx dark:text-dark-tx cursor-pointer">
                                <input
                                    type="checkbox"
                                    checked={form.tool_groups.includes('image_generation')}
                                    onchange={(e) => faehigkeitSetzen('image_generation', e.currentTarget.checked)}
                                    class="rounded border-light-ui-3 dark:border-dark-ui-3"
                                />
                                Bildgenerierung
                                <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    (erzeugt Bilder im Chat; Bild-Modell muss fürs Team freigegeben sein)
                                </span>
                            </label>
                            {#if form.tool_groups.includes('image_generation') && (form.audience === 'student' || form.audience === 'all')}
                                <WarningBanner
                                    message="Jugendschutz: Dieser Assistent erzeugt Bilder und ist für Schüler:innen sichtbar. Ein schulweiter Bild-Assistent für Schüler:innen wird erst nach Admin-Freigabe aktiv. Bitte Zielgruppe und Jahrgänge (min./max.) bewusst wählen und die Blockliste beachten."
                                />
                            {/if}

                            {#if showImageKinds}
                                <div class="ml-6 space-y-2 pt-1">
                                    <span class="block text-sm font-medium text-light-tx dark:text-dark-tx">
                                        Bildarten
                                    </span>
                                    <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                        Eine Bildart legt Modell und Formate fest — nicht den Stil;
                                        der entsteht aus dem System-Prompt. <strong>Eine einzige
                                        Bildart ist der Regelfall:</strong> Dann gibt es nichts zu
                                        wählen und die Kosten sind vorhersagbar. Nichts ausgewählt =
                                        alle.
                                    </p>
                                    {#each imageKinds as kind (kind.id)}
                                        <label class="flex items-start gap-2 text-sm text-light-tx dark:text-dark-tx cursor-pointer">
                                            <input
                                                type="checkbox"
                                                checked={form.image_kinds.includes(kind.id)}
                                                onchange={(e) => toggleImageKind(kind.id, e.currentTarget.checked)}
                                                class="mt-1 rounded border-light-ui-3 dark:border-dark-ui-3"
                                            />
                                            <span>
                                                {kind.label}
                                                <span class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                                    ({kind.formate.join(', ')})
                                                </span>
                                                {#if kind.beschreibung}
                                                    <span class="block text-xs text-light-tx-2 dark:text-dark-tx-2">
                                                        {kind.beschreibung}
                                                    </span>
                                                {/if}
                                            </span>
                                        </label>
                                    {/each}
                                    {#if form.image_kinds.length > 1}
                                        <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                            Mehrere Bildarten: Das Chat-Modell entscheidet anhand von
                                            Bezeichnung und Beschreibung, welche es nutzt. Das ist nur
                                            so verlässlich wie sein Function-Calling — bei
                                            schwächeren Modellen lieber zwei Assistenten anlegen.
                                        </p>
                                    {/if}
                                    {#each bildartWarnungen as warnung}
                                        <WarningBanner message={warnung} />
                                    {/each}
                                </div>
                            {/if}
                        </div>

                        <div class="space-y-2">
                            <label
                                for="ae-operator-faecher"
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Operatoren aus diesen Fächern
                            </label>
                            <p id="ae-operator-faecher-hinweis" class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                Nennt eine Aufgabe einen Operator („Erläutere …“, „Werte … aus“),
                                bekommt der Assistent dessen Definition in der Fassung der Klasse aus
                                diesen Fächern. Gedacht für einen Prompt, der Antworten gegen den
                                Operator prüft. Leer = aus.
                            </p>
                            <ChipAuswahl
                                id="ae-operator-faecher"
                                beschreibung="ae-operator-faecher-hinweis"
                                eintraege={faecherAlsEintraege(subjects)}
                                platzhalter="Fach hinzufügen…"
                                bind:gewaehlt={form.operator_faecher}
                            />
                        </div>

                        {#if bausteine.length > 0}
                            <div class="space-y-2">
                                <span class="block text-sm font-medium text-light-tx dark:text-dark-tx">
                                    Bausteine hinter dem Prompt
                                </span>
                                <p class="text-xs text-light-tx-2 dark:text-dark-tx-2">
                                    Gemessene Textblöcke, die die Plattform an den System-Prompt
                                    anhängt. Sie kommen mit jedem Update in der aktuellen Fassung;
                                    der Prompt enthält dann nur, was diesen Assistenten ausmacht.
                                </p>
                                {#each bausteine as b (b.key)}
                                    <label
                                        class="flex items-start gap-2 text-sm text-light-tx dark:text-dark-tx cursor-pointer"
                                    >
                                        <input
                                            type="checkbox"
                                            checked={form.bausteine.includes(b.key)}
                                            disabled={!canEdit}
                                            onchange={(e) =>
                                                (form.bausteine = e.currentTarget.checked
                                                    ? [...form.bausteine.filter((k) => k !== b.key), b.key]
                                                    : form.bausteine.filter((k) => k !== b.key))}
                                            class="mt-0.5 rounded border-light-ui-3 dark:border-dark-ui-3"
                                        />
                                        <span>
                                            {b.label}
                                            <span class="block text-xs text-light-tx-2 dark:text-dark-tx-2">
                                                {b.beschreibung}
                                            </span>
                                        </span>
                                    </label>
                                {/each}
                            </div>
                        {/if}
                    {/if}

                    <!-- Wie er ankommt (0.33, Päckchen AK) — Erstellerin und Admins -->
                    {#if !isNew}
                        <EigeneBewertung assistantId={Number(assistantId)} />
                    {/if}

                    <!-- Status-Anzeige (nur bei bestehendem Assistenten) -->
                    {#if !isNew}
                        <div
                            class="space-y-2 pt-2 border-t border-light-ui-3 dark:border-dark-ui-3"
                        >
                            <span
                                class="block text-sm font-medium text-light-tx dark:text-dark-tx"
                            >
                                Status
                            </span>
                            <div class="flex items-center gap-3">
                                <span
                                    class="px-2 py-1 rounded-full text-xs {STATUS_CLASS[
                                        form.status
                                    ] || STATUS_CLASS.draft}"
                                >
                                    {STATUS_LABEL[form.status] || form.status}
                                </span>
                            </div>
                            {#if !isAdmin && form.reject_reason}
                                <div
                                    class="flex items-start gap-2 text-sm text-light-re dark:text-dark-re"
                                >
                                    <AlertCircle
                                        class="w-4 h-4 shrink-0 mt-0.5"
                                    />
                                    <span>{form.reject_reason}</span>
                                </div>
                            {/if}
                        </div>
                    {/if}
                </div>
            {/if}
        </div>

        <!-- Rechte Spalte: Testchat (ca. 55%) -->
        <div class="flex-1 min-w-0 lg:w-[55%] p-4 overflow-y-auto">
            <div class="h-full flex flex-col">
                <!-- Testchat Header -->
                <div class="flex items-center justify-between mb-4">
                    <div class="flex items-center gap-2">
                        <Play class="w-5 h-5 text-light-gr dark:text-dark-gr" />
                        <h2
                            class="text-lg font-semibold text-light-tx dark:text-dark-tx"
                        >
                            Testchat
                        </h2>
                    </div>
                    <span class="text-xs text-light-tx-3 dark:text-dark-tx-3 flex items-center gap-3">
                        Modell: {form.model || "schulweiter Standard"}
                        {#if vorschauMoeglich}
                            <!-- Vorschaumodus (0.29, F6): Der Testchat zeigt den Assistenten,
                                 die Vorschau zeigt ihn so, wie eine Schüler:in ihn findet. -->
                            <button
                                type="button"
                                onclick={alsSchuelerinTesten}
                                class="flex items-center gap-1 px-2 py-1 rounded border border-light-ui-3 dark:border-dark-ui-3 text-light-tx dark:text-dark-tx hover:bg-light-ui-2 dark:hover:bg-dark-ui-2"
                            >
                                <Eye class="w-3.5 h-3.5" /> Als Schüler:in testen
                            </button>
                        {/if}
                    </span>
                </div>

                {#if isNew}
                    <div
                        class="flex-1 flex items-center justify-center text-light-tx-2 dark:text-dark-tx-2"
                    >
                        <p>
                            Speichere den Assistenten zuerst, um den
                            Testchat zu nutzen.
                        </p>
                    </div>
{:else}
                    <!-- Nachrichtenbereich -->
                    <div class="flex-1 overflow-y-auto space-y-4 mb-4 min-h-0">
                        {#if testMessages.length === 0}
                            <div
                                class="flex items-center justify-center h-full text-light-tx-3 dark:text-dark-tx-3"
                            >
                                <p>
                                    Stell dem Assistenten eine Testfrage.
                                </p>
                            </div>
                        {:else}
                            {#each testMessages as message, i}
                                <MessageBubble
                                    {message}
                                    ohneFett={form.audience === "student"}
                                    isStreaming={testIsStreaming &&
                                        i === testMessages.length - 1 &&
                                        message.role === "assistant"}
                                    phase={testIsStreaming && i === testMessages.length - 1 ? testPhase : null}
                                />
                            {/each}
                        {/if}
                        {#if testError}
                            <div class="flex justify-center">
                                <span
                                    class="text-light-re dark:text-dark-re text-sm"
                                    >{testError}</span
                                >
                            </div>
                        {/if}
                    </div>

                    <!-- Eingabebereich -->
                    <div
                        class="border-t border-light-ui-3 dark:border-dark-ui-3 pt-4"
                    >
                        <div class="flex gap-2">
                            <textarea
                                bind:this={testTextarea}
                                bind:value={testInput}
                                rows={testAreaRows}
                                onkeydown={handleTestKeydown}
                                oninput={adjustTestTextareaHeight}
                                disabled={testIsStreaming}
                                placeholder={testIsStreaming
                                    ? "..."
                                    : "Testfrage eingeben…"}
                                class="flex-1 resize-none rounded-lg border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 disabled:opacity-50"
                            ></textarea>
                            <button
                                onclick={sendTestMessage}
                                disabled={testIsStreaming || !testInput.trim()}
                                class="p-2 bg-primary dark:bg-primary-dark text-on-fill rounded-lg
                       hover:opacity-90 transition-opacity disabled:opacity-50
                       flex items-center justify-center min-w-[44px]"
                            >
                                {#if testIsStreaming}
                                    <Loader2 class="w-5 h-5 animate-spin" />
                                {:else}
                                    <Send class="w-5 h-5" />
                                {/if}
                            </button>
                        </div>
                    </div>
                {/if}
            </div>
        </div>
    </div>
</div>

<!-- Ablehnen-Dialog (Modal) - nur Admin, nur bei pending_review -->
{#if isAdmin && !isNew && form.status === "pending_review" && rejectDialogOpen}
    <div
        class="fixed inset-0 bg-black/50 z-40"
        onclick={closeRejectDialog}
        onkeydown={(e) => e.key === 'Escape' && closeRejectDialog()}
        role="presentation"
    ></div>
    <div
        class="fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-80 bg-light-bg dark:bg-dark-bg rounded-xl shadow-2xl z-50 p-6"
    >
        <div class="flex items-start gap-3 mb-4">
            <AlertCircle
                class="w-5 h-5 text-light-ye dark:text-dark-ye shrink-0 mt-0.5"
            />
            <div>
                <h2
                    class="text-lg font-semibold text-light-tx dark:text-dark-tx"
                >
                    Einreichung ablehnen
                </h2>
                <p class="text-sm text-light-tx-3 dark:text-dark-tx-3 mt-1">
                    Begründung (optional) — wird der Lehrkraft im Editor angezeigt.
                </p>
            </div>
        </div>

        <div class="mb-4">
            <textarea
                bind:value={rejectReason}
                placeholder="Begründung für die Ablehnung (optional)"
                rows="3"
                class="w-full rounded border border-light-ui-3 dark:border-dark-ui-3
                       bg-light-bg-2 dark:bg-dark-bg-2 text-light-tx dark:text-dark-tx
                       px-3 py-2 resize-none"
            ></textarea>
        </div>

        <div class="flex justify-end gap-2">
            <button
                onclick={closeRejectDialog}
                disabled={rejecting}
                class="px-4 py-2 bg-light-ui dark:bg-dark-ui text-light-tx dark:text-dark-tx rounded-lg
                       hover:bg-light-ui-2 dark:hover:bg-dark-ui-2 transition-colors disabled:opacity-50"
            >
                Abbrechen
            </button>
            <button
                onclick={rejectInEditor}
                disabled={rejecting}
                class="px-4 py-2 bg-light-re dark:bg-dark-re-fill text-on-fill rounded-lg
                       hover:bg-light-re-2 dark:hover:bg-dark-re-fill/90 transition-colors disabled:opacity-50 flex items-center gap-2"
            >
                {#if rejecting}
                    <Loader2 class="w-4 h-4 animate-spin" />
                    Wird abgelehnt...
                {:else}
                    <X class="w-4 h-4" />
                    Ablehnen
                {/if}
            </button>
        </div>
    </div>
{/if}
