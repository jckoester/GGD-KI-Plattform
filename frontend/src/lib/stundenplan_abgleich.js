/**
 * Wie das Ergebnis eines Stundenplan-Abgleichs zu lesen ist.
 *
 * Der Abgleich ändert **Kategorien vorhandener Stunden** — Entfall, Vertretung — und legt
 * seit dem 22.09.2026 **fehlende Termine an**: Wird eine Stunde auf einen Tag verlegt, an
 * dem die Gruppe sonst keinen Unterricht hat, entsteht dort einer. Vorher wurde nur der
 * Entfall am Ursprung geschrieben, und die Planung verlor die Stunde.
 *
 * ⚠️ **Eine Ausnahme bleibt:** Hat die Gruppe **gar keine** Planung, wird nichts angelegt.
 * Dann fehlt nicht ein Termin, sondern das Wochenmuster — und `fehlendesRaster` unten
 * führt zur Einrichtung statt zu einem halben Jahr aus dem Stundenplan.
 */

/** Grund, den das Backend an einen Konflikt schreibt, wenn die Planung die Stunde nicht kennt. */
export const OHNE_SLOT = "kein_slot"

/**
 * Meldung für den Fall „die Jahresplanung ist noch leer" — oder `null`.
 *
 * **Warum das eine eigene Meldung braucht.** Hat eine Gruppe noch keine Stunden, meldet
 * der Abgleich für *jede* Stunde des Stundenplans „kein Slot" und ändert nichts. Die
 * Zusammenfassung „0 Stunden geändert · 48 Hinweis(e)" ist dann zwar richtig, sagt aber
 * das Falsche: Sie klingt nach Fehlschlag, während bloß der Unterbau fehlt — und die 48
 * ist keine Auskunft, sondern die Zahl der Stunden im Stundenplan. Genau daran ist am
 * 13.09.2026 eine Einrichtung hängengeblieben.
 *
 * Streng: **alle** Hinweise müssen diesen Grund haben und es darf nichts geändert worden
 * sein. Sonst gäbe es echte Befunde, die diese Meldung verdecken würde.
 */
export function fehlendesRaster(ergebnis) {
    const konflikte = ergebnis?.konflikte ?? []
    if (!konflikte.length) return null
    if (ergebnis.geaendert !== 0) return null
    if (ergebnis.verlegungen?.length) return null
    // Seit der Abgleich Termine anlegt: Wurde einer angelegt, hat die Gruppe eine
    // Planung — dann ist es nicht der Einrichtungsfall.
    if (ergebnis.angelegte?.length) return null
    if (!konflikte.every((k) => k.grund === OHNE_SLOT)) return null
    return (
        "Für diese Gruppe sind noch keine Stunden angelegt — der Abgleich hat nichts, " +
        "woran er arbeiten könnte. Zuerst im Wochenmuster „Aus Stundenplan übernehmen“, " +
        "speichern und Stunden erzeugen."
    )
}

/**
 * Die flache Musterliste des Vorschlags-Endpunkts nach Gruppen bündeln.
 *
 * `GET /calendar/week-patterns` liefert eine Zeile je erkanntem Termin, jede mit
 * `group_id` — gesetzt nur, wenn es die Gruppe auf der Plattform gibt. Für die
 * Sammelübernahme ist die Gruppe die Einheit: Ein Wochenmuster wird je Gruppe und
 * Halbjahr **als Ganzes** geschrieben (`PUT /planning/groups/{id}/pattern` ersetzt),
 * nicht zeilenweise.
 *
 * Zeilen ohne `group_id` fallen heraus — sie gehören zu Lerngruppen, die es auf der
 * Plattform nicht gibt, und dorthin lässt sich nichts schreiben. Wie viele das sind,
 * steht in `fehlende_gruppen` der Antwort; die Zahl ist für die Oberfläche interessant,
 * für die Übernahme nicht.
 */
export function rasterJeGruppe(antwort) {
    const nachGruppe = new Map()
    for (const p of antwort?.patterns ?? []) {
        if (!p.group_id) continue
        if (!nachGruppe.has(p.group_id)) {
            nachGruppe.set(p.group_id, { group_id: p.group_id, gruppe: p.gruppe, zeilen: [] })
        }
        nachGruppe.get(p.group_id).zeilen.push({
            weekday: p.weekday,
            start_period: p.start_period,
            periods: p.periods,
            rhythmus: p.rhythmus,
            sicher: p.sicher,
        })
    }
    return [...nachGruppe.values()]
        .map((g) => ({ ...g, unsicher: g.zeilen.filter((z) => !z.sicher).length }))
        // Stabile Reihenfolge: Die Map bewahrt zwar die Einfügereihenfolge, aber die
        // hängt daran, in welcher Reihenfolge der Stundenplan die Termine liefert.
        .sort((a, b) => (a.gruppe ?? "").localeCompare(b.gruppe ?? "", "de"))
}


/** Wohin eine erkannte Lerngruppe zugeordnet wurde. */
export const ZUR_GRUPPE = "diese"
export const ZU_ANDERER = "andere"
export const OHNE_GRUPPE = "ohne"

/**
 * Was der Stundenplan hergab — lesbar aufbereitet.
 *
 * `GET /calendar/week-patterns` meldet weit mehr, als die Übernahme braucht: die
 * erkannten Lerngruppen samt Fach und Klassen, die Gruppen, die es auf der Plattform noch
 * nicht gibt, unbekannte Fachkürzel und freie Hinweise — darunter seit dem 15.09.2026
 * auch, welche Zuordnung mehrdeutig blieb.
 *
 * Der Editor hat davon nur die eigenen Musterzeilen benutzt und im Fehlschlag „nichts
 * gefunden" gemeldet, mit zwei geratenen Ursachen. Das ist die unangenehmste Auskunft
 * überhaupt: Sie nennt das Ergebnis und verschweigt den Grund, obwohl er vorliegt.
 *
 * Eine Zeile je **Lerngruppe**, nicht je Termin — die Antwort führt jeden Termin einzeln.
 */
export function diagnose(antwort, groupId) {
    // Eine `Map`, denn sie **ist** die Zusammenfassung — der Schlüssel ist die
    // Lerngruppe. Der frühe Ausstieg spart nur das wiederholte Überschreiben.
    const lerngruppen = new Map()
    for (const p of antwort?.patterns ?? []) {
        if (lerngruppen.has(p.gruppe)) continue
        lerngruppen.set(p.gruppe, {
            label: p.gruppe,
            fach: p.subject_slug ?? p.fach ?? null,
            klassen: p.klassen ?? [],
            status: !p.group_id
                ? OHNE_GRUPPE
                : p.group_id === groupId
                  ? ZUR_GRUPPE
                  : ZU_ANDERER,
        })
    }
    return {
        kuerzel: antwort?.kuerzel ?? null,
        wochen: antwort?.wochen?.length ?? 0,
        lerngruppen: [...lerngruppen.values()],
        fehlend: (antwort?.fehlende_gruppen ?? []).map((g) => ({
            name: g.name,
            klassen: g.klassen ?? [],
        })),
        unbekannt: antwort?.unbekannte_faecher ?? [],
        hinweise: antwort?.hinweise ?? [],
        // Lerngruppen mit mehreren möglichen Gruppen: die Lehrkraft wählt (Schritt 3).
        wahl: antwort?.zuordnungswahl ?? [],
        gespeichert: antwort?.zuordnungen_gespeichert ?? [],
    }
}

/** Ob die Diagnose überhaupt etwas zu sagen hat. */
export function diagnoseHatInhalt(d) {
    return Boolean(
        d &&
            (d.lerngruppen.length ||
                d.fehlend.length ||
                d.unbekannt.length ||
                d.hinweise.length ||
                d.wahl.length ||
                d.gespeichert.length),
    )
}

/**
 * Die Zusammenfassung eines Laufs in einem Satz.
 *
 * `geaendert` zählt seit dem 22.09.2026 geänderte **und angelegte** Stunden — die Zahl
 * allein sagt also nicht mehr, was geschah. Deshalb werden angelegte Termine eigens
 * genannt: Eine neue Stunde in der Jahresplanung ist etwas anderes als eine umgestellte.
 */
export function abgleichZusammenfassung(ergebnis) {
    const teile = []
    const angelegt = ergebnis?.angelegte?.length ?? 0
    const geaendert = (ergebnis?.geaendert ?? 0) - angelegt
    teile.push(geaendert === 1 ? "1 Stunde geändert" : `${geaendert} Stunden geändert`)
    if (angelegt) teile.push(angelegt === 1 ? "1 Stunde angelegt" : `${angelegt} Stunden angelegt`)
    if (ergebnis?.verlegungen?.length) teile.push(`${ergebnis.verlegungen.length} Verlegung(en)`)
    if (ergebnis?.konflikte?.length) teile.push(`${ergebnis.konflikte.length} Hinweis(e)`)
    return teile.join(" · ")
}

/**
 * Fehlende Unterrichtsgruppen, aufbereitet für die Anlage-Liste (AP3).
 *
 * @returns {{gruppe: string, name: string, subjectId: number, fach: string|null,
 *            klassen: string[], herkunft: string, erbt: boolean}[]}
 */
export function anlegbareGruppen(antwort) {
    return (antwort?.fehlende_gruppen ?? []).map((g) => ({
        gruppe: g.gruppe,
        name: g.name,
        subjectId: g.subject_id,
        fach: g.subject_slug ?? null,
        klassen: g.klassen ?? [],
        herkunft: herkunftDerMitglieder(g),
        // Ob die Frage „ganze Klasse oder Teilgruppe?" überhaupt sinnvoll ist. Ohne
        // gefundene Klasse gibt es nichts zu erben — dann wäre sie eine Scheinwahl.
        kannErben: Boolean(g.kann_erben),
        erbtVorbelegt: Boolean(g.erbt_vorbelegt),
    }))
}

/**
 * Woher die Mitglieder kämen, wenn diese Gruppe jetzt angelegt würde.
 *
 * ⚠️ **Ohne diesen Satz legt die Lehrkraft eine leere Gruppe an und weiß nicht, warum
 * sie leer bleibt.** Das ist der eigentliche Zweck der Zeile: Der Unterschied zwischen
 * „läuft von selbst" und „ich muss noch einen Code ausgeben" ist nichts, was man raten
 * soll.
 *
 * Die Angaben kommen vom Server — die Oberfläche kennt die Klassengruppen der Plattform
 * nicht und könnte die Frage gar nicht beantworten.
 */
export function herkunftDerMitglieder(g) {
    const erbt = g?.erbt_aus ?? []
    const stammt = g?.stammt_aus ?? []
    const fehlt = g?.klassen_ohne_treffer ?? []

    if (g?.kursstufe) {
        return "Kursstufe — Beitritt über einen Code"
    }
    if (g?.mehrklassig) {
        // ⚠️ Mehrere Klassen heißen **Auswahl aus** diesen Klassen, nicht **alle**
        // dieser Klassen — sonst würde je Klasse unterrichtet. Die Klassen zu nennen
        // ist trotzdem richtig: Sie sagen, wen die Lehrkraft erwarten darf.
        return `Teilgruppe aus ${listeMitUnd(stammt)} — Beitritt über einen Code`
    }
    if (erbt.length === 0) {
        return fehlt.length > 0
            ? `Klasse ${listeMitUnd(fehlt)} gibt es hier noch nicht — Beitritt über einen Code`
            : "Keine Klasse zugeordnet — Beitritt über einen Code"
    }
    const geerbt = `Mitglieder aus ${listeMitUnd(erbt)}`
    return fehlt.length > 0
        ? `${geerbt}; ${listeMitUnd(fehlt)} gibt es hier noch nicht`
        : geerbt
}

/** „10a, 10b und 10c" — eine Aufzählung, wie man sie spricht. */
function listeMitUnd(werte) {
    const w = [...werte]
    if (w.length <= 1) return w[0] ?? ""
    return `${w.slice(0, -1).join(", ")} und ${w[w.length - 1]}`
}

/**
 * Der Satz zur getroffenen Wahl — was beim Anlegen tatsächlich passieren wird.
 *
 * Getrennt von `herkunftDerMitglieder`: Jene beschreibt die **Lage** (was der
 * Stundenplan hergibt), diese die **Entscheidung**. Solange beides dasselbe sagte, war
 * die Trennung unnötig; sobald die Lehrkraft widersprechen darf, ist sie es nicht mehr.
 */
export function wahlWirkung(g, erbt) {
    if (!g?.kannErben) return g?.herkunft ?? ""
    const klassen = g.klassen ?? []
    return erbt
        ? `Mitglieder aus ${listeMitUnd(klassen)} kommen automatisch dazu`
        : "Teilgruppe — Schüler:innen treten über einen Code bei"
}

// ── Vorschau vor dem Übernehmen (F, 0.80) ───────────────────────────────────

const WOCHENTAG = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"]

/** `2026-12-08` → „Di 08.12.“ */
export function tagKurz(iso) {
    if (!iso) return ""
    const [j, m, t] = iso.split("-").map(Number)
    const d = new Date(Date.UTC(j, m - 1, t))
    return `${WOCHENTAG[d.getUTCDay()]} ${String(t).padStart(2, "0")}.${String(m).padStart(2, "0")}.`
}

const NACH = {
    ausfall: "Entfall",
    vertretung: "Vertretung",
    pruefung: "Prüfung",
    unterricht: "wieder Unterricht",
    puffer: "Puffer",
}

/** Was mit einer Stunde geschieht, in Worten. */
export function aenderungText(a) {
    let text = a.von === a.nach ? "Hinweis aus dem Stundenplan" : (NACH[a.nach] ?? a.nach)
    const notiz = (a.notiz ?? "").replace(/^\[Stundenplan\]\s*/, "").trim()
    if (notiz && a.von === a.nach) text += `: ${notiz}`
    else if (notiz) text += ` (${notiz})`
    if (a.anpassung_noetig) text += " – Planung anpassen"
    return text
}

/**
 * Die Vorschau eines Abgleichs als Zeilen für den Dialog.
 *
 * Nach Gruppe des Planers (F5: die eigene oben, die übrigen darunter — übernommen wird
 * immer alles, und was man nicht gesehen hat, soll nicht unbemerkt mitgehen), dann nach
 * Datum und Stunde.
 *
 * @param {object} ergebnis  Antwort von `GET /calendar/sync/preview` oder `POST /calendar/sync`
 * @param {{name?: (id:number)=>string, eigeneGruppe?: number|null}} [optionen]
 */
export function vorschauZeilen(ergebnis, { name = (id) => `Gruppe ${id}`, eigeneGruppe = null } = {}) {
    const zeile = (group_id, datum, stunde, text) => ({
        group_id,
        gruppe: group_id != null ? name(group_id) : "",
        eigene: eigeneGruppe != null && group_id === eigeneGruppe,
        tag: tagKurz(datum),
        datum,
        stunde,
        text,
    })
    const ordnen = (zeilen) =>
        zeilen.sort(
            (a, b) =>
                Number(b.eigene) - Number(a.eigene) ||
                (a.datum ?? "").localeCompare(b.datum ?? "") ||
                (a.stunde ?? 0) - (b.stunde ?? 0),
        )
    const aenderungen = [
        ...(ergebnis?.aenderungen ?? []).map((a) => zeile(a.group_id, a.datum, a.stunde, aenderungText(a))),
        ...(ergebnis?.angelegte ?? []).map((n) => zeile(n.group_id, n.datum, n.stunde, "neue Stunde")),
    ]
    const verlegungen = (ergebnis?.verlegungen ?? []).map((v) =>
        zeile(
            v.group_id,
            v.von_datum,
            v.von_stunde,
            `${v.vorgezogen ? "vorgezogen" : "verlegt"} auf ${tagKurz(v.nach_datum)}` +
                (v.nach_stunde ? `, ${v.nach_stunde}. Std.` : ""),
        ),
    )
    const nichtAngefasst = (ergebnis?.konflikte ?? []).map((k) => zeile(k.group_id, k.datum, k.stunde, k.beschreibung))
    const halbjahr = [
        ...(ergebnis?.neu_erzeugen ?? []).map((e) => ({
            ...zeile(e.group_id, e.ab, null, `neuer Stundenplan ab ${tagKurz(e.ab)}: Halbjahr neu erzeugen`),
        })),
        ...(ergebnis?.beenden_vorschlag ?? []).map((id) =>
            zeile(id, null, null, "steht ab dem 2. Halbjahr nicht mehr im Stundenplan: zum Halbjahr beenden?"),
        ),
    ]
    return {
        aenderungen: ordnen(aenderungen),
        verlegungen: ordnen(verlegungen),
        nichtAngefasst: ordnen(nichtAngefasst),
        halbjahr: ordnen(halbjahr),
    }
}

/**
 * Ob die Vorschau etwas zu übernehmen hat (F2): Nur geänderte und angelegte Stunden werden
 * geschrieben. Verlegungen sind Vorschläge, Hinweise sind das, was **nicht** geschieht —
 * dafür braucht es keine Bestätigung.
 */
export function vorschauHatAenderungen(ergebnis) {
    return (ergebnis?.aenderungen?.length ?? 0) + (ergebnis?.angelegte?.length ?? 0) > 0
}
