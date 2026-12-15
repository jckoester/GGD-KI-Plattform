/**
 * Die Sammlungs-Ansichten (`/knowledge/collections/<typ>`) — Regeln ohne Markup.
 *
 * **Warum ein eigenes Modul.** Liste und Editor lesen dieselbe Konfiguration, und die
 * Ableitungen daraus (Welche Spalten? Welcher Wert steht in einer Spalte? Ist das
 * Formular ausfüllbar?) sind das Einzige an den beiden Seiten, was sich ohne Browser
 * prüfen lässt — das Projekt hat keine Komponententests.
 *
 * Die Konfiguration selbst kommt aus der Taxonomie (`COLLECTIONS`, `FELD_SCHEMATA`) und
 * wird beim Build erzeugt. Sie ist **dieselbe**, aus der das Backend prüft
 * (`app/context/metadata.py`) — hier steht keine zweite Fassung der Regeln.
 */
import {
  COLLECTIONS,
  CONTENT_TYPES,
  CONTENT_TYPE_LABELS,
  FELD_SCHEMATA,
} from "$lib/taxonomy.js"

/**
 * Die Kategorie eines Typs — sie muss beim Anlegen mitgeschickt werden und ist das
 * einzige Feld mit Datenbank-Constraint.
 *
 * ⚠️ Nicht raten: Die Sammlungen liegen in **verschiedenen** Kategorien (etwa `begriff` in
 * `concept`, `methodenblatt`/`operatorenblatt` in `document`, `methode`/`sozialform` in
 * `knowledge`) — maßgeblich ist `CONTENT_TYPES`, nicht eine Zahl in diesem Kommentar. Der erste Entwurf des Editors schrieb `knowledge` fest und
 * scheiterte im Live-Test mit 422.
 */
export function kategorieVon(typ) {
  for (const [kategorie, typen] of Object.entries(CONTENT_TYPES)) {
    if (typen.includes(typ)) return kategorie
  }
  return null
}

/** Alle Sammlungen in Konfigurationsreihenfolge. */
export function alleSammlungen() {
  return Object.keys(COLLECTIONS).map((typ) => ({
    typ,
    label: CONTENT_TYPE_LABELS[typ] ?? typ,
    beschreibung: COLLECTIONS[typ].beschreibung ?? "",
  }))
}

/**
 * Die Sammlungen mit Einstieg in der Sidebar (`sidebar: true`).
 *
 * Dort gehört nur hin, was **situationsunabhängig** interessiert. Ein Operatorenblatt
 * sucht man, wenn eine Aufgabe vorliegt — und hat das Fach dann längst im Kopf; eine
 * globale Liste nach Fach zu filtern dreht den Weg um. Solche Sammlungen führt die
 * Fachseite (siehe `fachSammlungen`).
 */
export function sidebarSammlungen() {
  return alleSammlungen().filter((s) => COLLECTIONS[s.typ].sidebar === true)
}

/**
 * Die fachgebundenen Sammlungen — für den Fachschafts-Abschnitt der Fachseite.
 *
 * **Abgeleitet, nicht konfiguriert:** Eine Sammlung ist fachgebunden, wenn sie einen
 * Fachfilter anbietet. Ein eigenes Feld dafür wäre eine zweite Aussage über dieselbe
 * Sache — und damit etwas, das auseinanderlaufen kann.
 */
export function fachSammlungen() {
  return alleSammlungen().filter((s) =>
    (COLLECTIONS[s.typ].filter ?? []).includes("fach"),
  )
}

/**
 * Die Sammlungen, für die Schüler:innen einen Einstieg bekommen (`schueler: true`).
 *
 * **Keine Rechteangabe.** Alle Sammlungen sind `read_scope: school` und damit für
 * jede angemeldete Person lesbar; wer was sehen darf, entscheidet allein
 * `read_scope_clause` im Backend. Hier steht nur, wofür es einen *sichtbaren Weg*
 * gibt — ein Einstieg zum Planungsvokabular der Lehrkraft (`methode`, `sozialform`)
 * beantwortet keine Frage, die Schüler:innen haben.
 *
 * Konfiguriert, nicht im Code aufgezählt: Eine Liste hier wäre eine zweite Aussage
 * über dieselbe Sache und liefe mit der Taxonomie auseinander.
 */
export function schuelerSammlungen() {
  return alleSammlungen().filter((s) => COLLECTIONS[s.typ].schueler === true)
}

/**
 * Die Sammlungen mit eigenem Einstieg in der Bibliothek (Seitenleiste und Übersicht).
 *
 * Lehrkräfte sehen alle mit `sidebar: true`; die fachgebundenen Blätter erreichen sie
 * über die Fachseite. Schüler:innen sehen **alle** mit `schueler: true` (0.88.8) —
 * es sind wenige, und die Bibliothek ist neben der Gruppenseite ihr einziger Weg dorthin.
 */
export function bibliothekSammlungen({ istLehrkraft }) {
  return istLehrkraft ? sidebarSammlungen() : schuelerSammlungen()
}

/**
 * Adresse einer Sammlung aus einer Fach- oder Gruppenansicht.
 *
 * Das Fach kommt nur bei **fachgebundenen** Sammlungen mit: Die Liste filtert danach
 * streng, und fachunabhängige Einträge (die Leitlinien der Schule, 0.50) hätten unter
 * `?subject_id=` eine leere Seite ergeben.
 */
export function sammlungsAdresse(typ, subjectId) {
  const fachgebunden = (COLLECTIONS[typ]?.filter ?? []).includes("fach")
  return `/knowledge/collections/${typ}` + (fachgebunden && subjectId != null ? `?subject_id=${subjectId}` : "")
}

/** Die Konfiguration eines Typs, oder `null` — für unbekannte Typen und 404-Fälle. */
export function sammlung(typ) {
  return COLLECTIONS[typ] ?? null
}

export function feldSchema(typ) {
  return FELD_SCHEMATA[typ] ?? {}
}

/**
 * Die Spalten einer Sammlung als Anzeigebeschreibung.
 *
 * Feste Spalten hängen am Knoten selbst, alle übrigen sind Metadatenfelder und holen
 * Label und Typ aus dem Schema — damit eine Zahl rechtsbündig stehen kann und eine
 * Liste als Aufzählung.
 */
const FESTE_LABELS = {
  titel: "Titel",
  fach: "Fach",
  status: "Status",
  geaendert: "Zuletzt geändert",
}

export function spalten(typ) {
  const config = sammlung(typ)
  if (!config) return []
  const schema = feldSchema(typ)
  return (config.spalten ?? []).map((name) => ({
    name,
    label: FESTE_LABELS[name] ?? schema[name]?.label ?? name,
    fest: name in FESTE_LABELS,
    typ: schema[name]?.typ ?? null,
  }))
}

/** Welche Filter die Sammlung anbietet (`fach`, `status`, `titel` oder ein Feldname). */
export function filter(typ) {
  return sammlung(typ)?.filter ?? []
}

/**
 * Der anzuzeigende Wert einer Spalte für einen Knoten.
 *
 * Gibt einen String zurück — die Liste zeigt Text, keine Objekte. Fehlt der Wert, steht
 * dort ein Gedankenstrich: Bei `methode` ist „kein Fach" der **Normalfall**
 * (fachübergreifende Einträge), keine Lücke.
 */
export function zellenwert(node, spalte, { fachname = null } = {}) {
  switch (spalte.name) {
    case "titel":
      return node.title ?? ""
    case "fach":
      return fachname ?? "—"
    case "status":
      return node.status === "archived" ? "archiviert" : "aktiv"
    // Seit Migration 0057 eine eigene Tabelle, kein Metadatenfeld mehr — sonst stünde
    // in der Spalte „Andere Bezeichnungen" seither überall ein Strich.
    case "aliase":
      return (node.aliase ?? []).length ? node.aliase.join(", ") : "—"
    case "geaendert":
      return node.updated_at
        ? new Date(node.updated_at).toLocaleDateString("de-DE", {
            day: "2-digit",
            month: "2-digit",
            year: "numeric",
          })
        : "—"
    default: {
      const wert = (node.metadata ?? {})[spalte.name]
      if (wert === undefined || wert === null || wert === "") return "—"
      return Array.isArray(wert) ? wert.join(", ") : String(wert)
    }
  }
}

/**
 * Die Relationen, die der Verknüpfen-Dialog für diesen Typ anbietet.
 *
 * Eine **kuratierte** Teilmenge, keine Liste aller möglichen: `references` etwa entsteht
 * am Material, das einen Begriff nutzt, nicht am Begriff selbst — sie hier anzubieten
 * lüde zur falschen Richtung ein. Ohne Eintrag hat der Typ keinen Dialog.
 *
 * @returns {Array<{relation: string, label: string, ziel: string[]}>}
 */
export function relationen(typ) {
  const konfiguriert = sammlung(typ)?.relationen ?? {}
  return Object.entries(konfiguriert).map(([relation, b]) => ({
    relation,
    label: b.label ?? relation,
    ziel: b.ziel ?? [],
  }))
}

export function kannVerknuepfen(typ) {
  return relationen(typ).length > 0
}

/**
 * Ein Knoten, dem noch der Inhalt fehlt — aus dem Verknüpfen-Dialog entstanden.
 *
 * Die Markierung ist der Unterschied zwischen „unfertig" und „stillschweigend leer":
 * Stubs sind zählbar und filterbar, und genau deshalb findet die Fachschaft sie wieder.
 */
export const STUB_MARKIERUNG = "unvollstaendig"

export function istStub(node) {
  return Boolean((node?.metadata ?? {})[STUB_MARKIERUNG])
}

/** Label und Pflicht des Knotentexts — bei `begriff` heißt er „Definition". */
export function contentFeld(typ) {
  const c = sammlung(typ)?.content ?? {}
  return {
    label: c.label ?? "Inhalt",
    pflicht: Boolean(c.pflicht),
    hinweis: c.hinweis ?? null,
  }
}

/**
 * Ist das Formular abschickbar?
 *
 * Prüft **nur**, was ohne Server entscheidbar ist: Titel da, Pflichttext da, Zahlen im
 * erlaubten Bereich. Die verbindliche Prüfung bleibt im Backend — hier geht es darum,
 * dass niemand auf „Speichern" drückt und einen 422 bekommt, den er vorher hätte sehen
 * können.
 *
 * @returns {Record<string,string>} Feldname → Meldung; leer heißt abschickbar.
 */
export function pruefeEntwurf(typ, entwurf) {
  const fehler = {}
  const text = contentFeld(typ)

  if (!(entwurf.title ?? "").trim()) fehler.title = "Ein Titel ist nötig."
  if (text.pflicht && !(entwurf.content ?? "").trim()) {
    fehler.content = `„${text.label}“ ist ein Pflichtfeld.`
  }

  const schema = feldSchema(typ)
  for (const [name, feld] of Object.entries(schema)) {
    const wert = (entwurf.metadata ?? {})[name]
    if (wert === undefined || wert === null || wert === "") continue

    if (feld.typ === "int") {
      const zahl = Number(wert)
      if (!Number.isInteger(zahl)) {
        fehler[name] = `„${feld.label}“ muss eine ganze Zahl sein.`
      } else if (feld.min !== undefined && zahl < feld.min) {
        fehler[name] = `„${feld.label}“ muss mindestens ${feld.min} sein.`
      } else if (feld.max !== undefined && zahl > feld.max) {
        fehler[name] = `„${feld.label}“ darf höchstens ${feld.max} sein.`
      }
    } else if (feld.typ === "auswahl" && !(feld.werte ?? []).includes(wert)) {
      fehler[name] = `„${feld.label}“ hat einen unbekannten Wert.`
    }
  }
  return fehler
}

/**
 * Wandelt die Formularwerte in das `metadata`-Objekt für die API.
 *
 * Leere Felder werden **weggelassen**, nicht als `""` geschickt: Ein leeres Feld heißt
 * „nicht gesetzt", und ein leerer String stünde später in der Spalte.
 */
export function metadatenAusFormular(typ, werte, bestehend = {}) {
  const schema = feldSchema(typ)
  const md = { ...bestehend }
  for (const [name, feld] of Object.entries(schema)) {
    const roh = werte[name]
    if (roh === undefined || roh === null || roh === "" ||
        (Array.isArray(roh) && roh.length === 0)) {
      delete md[name]
      continue
    }
    md[name] = feld.typ === "int" ? Number(roh) : roh
  }
  return md
}
