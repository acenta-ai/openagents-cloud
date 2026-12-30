import { describe, expect, it } from 'vitest';
import { recentFirst, tabMatches } from './computers-overview';
import type { TabEntry } from '@/components/browser/tab-model';
import type { BrowserPersistentContext, BrowserTab } from '@/lib/types';

const NOW = Date.parse('2026-12-30T12:00:00Z');
const ago = (minutes: number) => new Date(NOW - minutes * 60_000).toISOString();

function tab(over: Partial<BrowserTab>): BrowserTab {
  return {
    id: 't', url: 'https://example.com/', title: 'Example', status: 'active', createdBy: 'human:user', sharedWith: [],
    liveUrl: null, sessionId: null, contextId: null, contextName: null, kind: 'temporary', activity: null,
    createdAt: null, lastActiveAt: null, ...over,
  };
}
function context(over: Partial<BrowserPersistentContext>): BrowserPersistentContext {
  return { id: 'c', name: 'Saved', domain: 'example.com', status: 'active', createdBy: 'human:user', sharedWith: [], createdAt: null, lastUsedAt: null, ...over };
}
const temporary = (key: string, over: Partial<BrowserTab>): TabEntry => ({ kind: 'temporary', key, tab: tab({ id: key, ...over }) });
const asleep = (key: string, over: Partial<BrowserPersistentContext>): TabEntry => ({ kind: 'permanent', key, context: context({ id: key, ...over }), tab: null });

describe('tabMatches', () => {
  const stripe = temporary('a', { title: 'Stripe Documentation', url: 'https://docs.stripe.com/payments' });
  it('finds a tab by title, by site and by path, whatever the case', () => {
    expect(tabMatches(stripe, 'documentation')).toBe(true);
    expect(tabMatches(stripe, 'STRIPE.com')).toBe(true);
    expect(tabMatches(stripe, 'payments')).toBe(true);
    expect(tabMatches(stripe, 'github')).toBe(false);
  });
  it('needs every word, in any order', () => {
    expect(tabMatches(stripe, 'docs stripe')).toBe(true);
    expect(tabMatches(stripe, 'stripe github')).toBe(false);
  });
  it('finds a sleeping tab by its saved name and site', () => {
    const brevo = asleep('b', { name: 'Newsletter account', domain: 'app.brevo.com' });
    expect(tabMatches(brevo, 'newsletter')).toBe(true);
    expect(tabMatches(brevo, 'brevo')).toBe(true);
  });
  it('lets everything through for an empty search', () => {
    expect(tabMatches(stripe, '   ')).toBe(true);
  });
});

describe('recentFirst', () => {
  it('puts a tab an agent is using first, then awake tabs, then sleeping ones by last use', () => {
    const order = recentFirst([
      asleep('slept-recently', { lastUsedAt: ago(1) }),
      temporary('awake-old', { lastActiveAt: ago(50) }),
      asleep('slept-long-ago', { lastUsedAt: ago(900) }),
      temporary('awake-new', { lastActiveAt: ago(5) }),
      temporary('agent', { lastActiveAt: ago(30), activity: { actor: 'openagents:scout', action: 'click', at: new Date(NOW - 2000).toISOString() } as BrowserTab['activity'] }),
    ], NOW).map((e) => e.key);
    expect(order).toEqual(['agent', 'awake-new', 'awake-old', 'slept-recently', 'slept-long-ago']);
  });
});
