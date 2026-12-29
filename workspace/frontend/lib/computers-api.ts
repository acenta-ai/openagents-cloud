/**
 * Computers tab (cloud only): the signed-in person's Acenta computers, through the
 * workspace backend (GET /v1/computers). Each comes with an embed link to Acenta's
 * own viewer for that computer.
 */
import { getApiBaseUrl } from '@/lib/api-base';

export interface AcentaComputer {
  id: string;
  name: string;
  state: string;
  online: boolean;
  control: 'agent' | 'person';
  attention: string | null;
  manageUrl: string;
  embedUrl: string;
  thumbnailUrl: string | null;
  checkoutNeeded: boolean;
  /** An agent's own computer, included with its plan. */
  agent: { id: string; name: string; tier: string | null } | null;
}

export interface AcentaComputers {
  available: boolean;
  hasAccount: boolean;
  computers: AcentaComputer[];
  offer: { open: boolean; price: string | null; url: string | null } | null;
}

export async function listMyComputers(workspaceId: string, idToken: string, signal?: AbortSignal): Promise<AcentaComputers> {
  const res = await fetch(`${getApiBaseUrl()}/v1/computers?network=${encodeURIComponent(workspaceId)}`, {
    headers: { Authorization: `Bearer ${idToken}` },
    cache: 'no-store',
    signal,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.message || body?.detail || `API error (${res.status})`);
  }
  return (await res.json()).data as AcentaComputers;
}
