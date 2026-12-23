/** Questions a visitor asks a published jam's own agent on its page, answered there for them alone. */
import { getApiBaseUrl } from './api-base';
import { jamArrival } from './jam-arrival';
import { request, type GuestApiOptions } from './guest-thread-api';
import { jamHeaders, type JamCredentials } from './jam-api';

/** How a question was asked: a tapped example, or typed. For the ask funnel only. */
export type AskHow = 'example' | 'typed';

export interface AskMessage { id: string; mine: boolean; kind: string; text: string; at: number }
export interface AskFree { limit: number; left: number }
export interface AskState { messages: AskMessage[]; busy: boolean; available: boolean; free: AskFree | null }
interface Raw { id: string; source?: string; payload?: { content?: string; message_type?: string }; timestamp?: number }

const base = (options: GuestApiOptions) => options.baseUrl ?? getApiBaseUrl();
const KEY = 'oa-jam-visitor:';

/** The pass this browser was given for this jam (who a visitor with no account is). */
export function visitorPass(token: string): string | null {
  try { return window.localStorage.getItem(KEY + token); } catch { return null; }
}
function keepPass(token: string, value: string) {
  try { window.localStorage.setItem(KEY + token, value); } catch { /* this page only */ }
}

export function askMessage(raw: Raw): AskMessage {
  return { id: raw.id, mine: (raw.source || '').startsWith('human:'), kind: raw.payload?.message_type || 'chat', text: raw.payload?.content || '', at: raw.timestamp || 0 };
}

function headers(token: string, idToken: string | null, pass: string | null, json = false): Record<string, string> {
  return { ...(json ? { 'Content-Type': 'application/json' } : {}), ...(pass ? { 'X-Jam-Visitor': pass } : {}), ...(idToken ? { Authorization: `Bearer ${idToken}` } : {}) };
}

export async function askJam(token: string, text: string, idToken: string | null, key: string, options: GuestApiOptions & { pass?: string | null; how?: AskHow } = {}): Promise<{ message: AskMessage; free: AskFree | null; busy: boolean; pass: string | null }> {
  const pass = options.pass !== undefined ? options.pass : visitorPass(token);
  const data = await request<{ message: Raw; visitor: string | null; free: AskFree | null; busy: boolean }>(
    `${base(options)}/v1/guest-links/public/${encodeURIComponent(token)}/ask`,
    { method: 'POST', headers: { ...headers(token, idToken, pass, true), ...(jamArrival() ? { 'X-Jam-From': jamArrival() } : {}) },
      body: JSON.stringify({ content: text, idempotency_key: key, ...(options.how ? { how: options.how } : {}) }) }, options);
  if (data.visitor) keepPass(token, data.visitor);
  return { message: askMessage(data.message), free: data.free, busy: data.busy, pass: data.visitor || pass };
}

export async function fetchAsks(token: string, idToken: string | null, options: GuestApiOptions & { pass?: string | null } = {}): Promise<AskState> {
  const pass = options.pass !== undefined ? options.pass : visitorPass(token);
  const data = await request<{ messages: Raw[]; busy: boolean; available: boolean; free: AskFree | null }>(
    `${base(options)}/v1/guest-links/public/${encodeURIComponent(token)}/asks`, { method: 'GET', headers: headers(token, idToken, pass) }, options);
  return { messages: data.messages.map(askMessage), busy: data.busy, available: data.available, free: data.free };
}

/** For the owner: what visitors asked and what the agent answered, newest first. Visitors stay unnamed. */
export interface VisitorQuestion { id: string; visitor: string; signedIn: boolean; question: string; at: number | null; answer: string | null; answeredAt: number | null }
export interface VisitorQuestions { total: number; visitors: number; questions: VisitorQuestion[] }

export function fetchVisitorQuestions(creds: JamCredentials, options: GuestApiOptions = {}): Promise<VisitorQuestions> {
  return request(`${base(options)}/v1/guest-links/jam/visitor-questions?${new URLSearchParams({ network: creds.slug })}`, { method: 'GET', headers: jamHeaders(creds) }, options);
}

/** What the thread shows of an exchange: questions and answers, and the newest progress line while one is being answered. */
export function askView(state: Pick<AskState, 'messages' | 'busy'>): { shown: AskMessage[]; progress: string | null } {
  const shown = state.messages.filter((m) => m.kind === 'chat' && m.text.trim());
  if (!state.busy) return { shown, progress: null };
  const last = state.messages[state.messages.length - 1];
  return { shown, progress: last && !last.mine && last.kind === 'status' ? last.text : null };
}
