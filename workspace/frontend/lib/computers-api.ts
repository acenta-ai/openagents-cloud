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
  /** The owner's page on Acenta; not given for a computer shared with you. */
  manageUrl: string | null;
  embedUrl: string;
  thumbnailUrl: string | null;
  checkoutNeeded: boolean;
  /** An agent's own computer, included with its plan. */
  agent: { id: string; name: string; tier: string | null } | null;
  /** Who operates it now, when known by name: one person or agent at a time. */
  holder?: { kind: 'person' | 'agent'; name: string; you: boolean } | null;
  /** Set on a computer a teammate shared with you: its owner. */
  sharedBy?: ComputerPerson | null;
  /** On your own computer: the people you shared it with. */
  sharedWith?: ComputerPerson[];
}

export interface ComputerPerson {
  email: string;
  name: string;
  avatarUrl: string | null;
}

export interface ComputerShares {
  sharedWith: ComputerPerson[];
  /** The people of this workspace the owner can share with. */
  people: ComputerPerson[];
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

async function sharesCall(workspaceId: string, idToken: string, computerId: string, init?: RequestInit) {
  const res = await fetch(`${getApiBaseUrl()}/v1/computers/${encodeURIComponent(computerId)}/shares?network=${encodeURIComponent(workspaceId)}`, {
    ...init,
    headers: { Authorization: `Bearer ${idToken}`, 'Content-Type': 'application/json' },
    cache: 'no-store',
  });
  const body = await res.json().catch(() => null);
  if (!res.ok || (body && typeof body.code === 'number' && body.code !== 0 && body.code !== 200)) {
    throw new Error(body?.message || body?.detail || `API error (${res.status})`);
  }
  return body.data;
}

/** Who a computer of yours is shared with, and who you can share it with. */
export async function getComputerShares(workspaceId: string, idToken: string, computerId: string): Promise<ComputerShares> {
  return (await sharesCall(workspaceId, idToken, computerId)) as ComputerShares;
}

/** Share a computer of yours with exactly these people. They and their agents can then operate it. */
export async function setComputerShares(workspaceId: string, idToken: string, computerId: string, emails: string[]): Promise<ComputerPerson[]> {
  const data = await sharesCall(workspaceId, idToken, computerId, { method: 'PUT', body: JSON.stringify({ emails }) });
  return data.sharedWith as ComputerPerson[];
}
