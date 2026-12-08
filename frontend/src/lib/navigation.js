/**
 * Hilfen für `afterNavigate`/`beforeNavigate`.
 *
 * Beim ersten Aufruf einer Seite (neu laden, Lesezeichen, Link von außen) meldet SvelteKit eine
 * Navigation, deren `from` zwar da sein kann, aber ohne `url`. Wer dort `from.url.pathname` liest,
 * bricht ab — so blieb der Planer bei „Jahresplanung wird geladen …“ stehen (gefunden 08.12.2026).
 */

/** Ob die Navigation auf derselben Seite bleibt (nur Abfrage oder Anker geändert). */
export function gleicheSeite(nav) {
  const von = nav?.from?.url?.pathname
  const nach = nav?.to?.url?.pathname
  return von != null && von === nach
}
