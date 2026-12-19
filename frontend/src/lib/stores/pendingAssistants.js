import { writable, get } from 'svelte/store';
import { getAdminAssistants } from '$lib/api.js';
import { user } from './user.js';

export const pendingCount = writable(0);

export async function refreshPendingCount() {
  // Seit BK (19.12.2026) lädt jeder Bereich den Zähler beim Start — nur Admins sehen die Freigabe.
  if (!get(user)?.roles?.includes('admin')) return;
  try {
    const result = await getAdminAssistants({ status: 'pending_review', limit: 1 });
    pendingCount.set(result.total ?? 0);
  } catch {
    // Fehler ignorieren — Sidebar-Badge ist nur informativ
  }
}
