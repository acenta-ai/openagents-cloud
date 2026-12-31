'use client';

/**
 * The front page of the Computers tab: the person's computers and the shared
 * browser's tabs as cards, most recently used first, each with a glance at its
 * screen. A card opens the computer or the tab.
 */

import { useState } from 'react';
import { Bot, ExternalLink, Globe, Monitor, Moon, Plus, Search, Timer, Users, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from '@/components/ui/input-group';
import { BrowserThumbnail } from '@/components/artifacts/browser-thumbnail';
import { actorName, knownAction, tabHasFreshAgentActivity } from '@/components/browser/agent-activity';
import { hostOf, type TabEntry } from '@/components/browser/tab-model';
import { useWorkspace } from '@/lib/workspace-context';
import { useFormatters, useT } from '@/lib/i18n';
import type { MessageKey } from '@/lib/i18n';
import { cn } from '@/lib/utils';
import type { AcentaComputer, AcentaComputers } from '@/lib/computers-api';

/** Two rows of tabs at the widest layout; the rest sit behind "Show all". */
const TABS_SHOWN = 8;

const CARD = 'group/card flex cursor-pointer flex-col overflow-hidden rounded-xl bg-card text-left text-card-foreground ring-1 ring-foreground/10 transition-[background-color,box-shadow] outline-none hover:bg-muted/50 hover:ring-foreground/25 focus-visible:ring-3 focus-visible:ring-ring/50';
const GRID = 'grid grid-cols-[repeat(auto-fill,minmax(15rem,1fr))] gap-3';

export function entryLabel(entry: TabEntry): string {
  if (entry.kind === 'permanent') return entry.context.name || entry.tab?.title || entry.context.domain || '';
  return entry.tab.title || entry.tab.url;
}

function entryUsedAt(entry: TabEntry): number {
  const at = Date.parse(entry.tab?.lastActiveAt || (entry.kind === 'permanent' ? entry.context.lastUsedAt : null) || '');
  return Number.isFinite(at) ? at : 0;
}

/** Tabs an agent is using now lead; then awake before asleep; then by last use. */
export function recentFirst(entries: TabEntry[], now = Date.now()): TabEntry[] {
  const rank = (e: TabEntry) => (e.tab && tabHasFreshAgentActivity(e.tab, now) ? 2 : e.tab && !e.tab.asleep ? 1 : 0);
  return [...entries].sort((a, b) => rank(b) - rank(a) || entryUsedAt(b) - entryUsedAt(a));
}

/** Every word of the search must appear in the tab's title, name or address. */
export function tabMatches(entry: TabEntry, query: string): boolean {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const text = [
    entry.tab?.title, entry.tab?.url, entry.tab?.contextName,
    entry.kind === 'permanent' ? entry.context.name : null,
    entry.kind === 'permanent' ? entry.context.domain : null,
  ].filter(Boolean).join(' ').toLowerCase();
  return words.every((w) => text.includes(w));
}

/** Who operates a computer now: you, another person, or a named agent. Null when nobody is known to. */
export function operatorOf(c: Pick<AcentaComputer, 'online' | 'control' | 'holder'>): { kind: 'you' | 'person' | 'agent'; name: string } | null {
  if (!c.online) return null;
  if (c.control === 'person') return c.holder && !c.holder.you ? { kind: 'person', name: c.holder.name } : { kind: 'you', name: '' };
  return c.holder?.kind === 'agent' ? { kind: 'agent', name: c.holder.name } : null;
}

export function ComputersOverview({ data, entries, stateLabel, offerUrl, onOpenComputer, onOpenEntry, onOpenBrowser, onNewTab }: {
  data: AcentaComputers | null;
  entries: TabEntry[];
  stateLabel: (c: AcentaComputer) => string;
  offerUrl: string | null;
  onOpenComputer: (c: AcentaComputer) => void;
  onOpenEntry: (entry: TabEntry) => void;
  onOpenBrowser: () => void;
  onNewTab: () => void;
}) {
  const t = useT();
  const [allTabs, setAllTabs] = useState(false);
  const computers = data?.computers ?? [];
  // Computers that wait for the person lead; then the ones that are on.
  const orderedComputers = [...computers].sort((a, b) =>
    Number(!!b.attention) - Number(!!a.attention) || Number(b.online) - Number(a.online));
  const [query, setQuery] = useState('');
  const searching = query.trim().length > 0;
  const tabs = recentFirst(entries).filter((e) => tabMatches(e, query));
  // A search shows every tab it finds; otherwise the most recent ones.
  const shownTabs = allTabs || searching ? tabs : tabs.slice(0, TABS_SHOWN);
  const awake = entries.filter((e) => e.tab && !e.tab.asleep).length;
  const offer = data?.offer;

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-4 py-6 lg:px-8">
        {data?.available !== false && (
          <section aria-labelledby="computers-overview-computers">
            <SectionHeader id="computers-overview-computers" title={t('computers.yourComputers')}
              detail={computers.length ? t('computers.onCount', { on: computers.filter((c) => c.online).length, count: computers.length }) : undefined}>
              {computers.length > 0 && offerUrl && (
                <Button variant="ghost" size="sm" className="text-muted-foreground" asChild>
                  <a href={offerUrl} target="_blank" rel="noreferrer"><Plus /> {t('computers.addComputer')}</a>
                </Button>
              )}
            </SectionHeader>
            {computers.length > 0 ? (
              <div className={GRID}>
                {orderedComputers.map((c) => (
                  <ComputerCard key={c.id} computer={c} state={stateLabel(c)} onOpen={() => onOpenComputer(c)} />
                ))}
              </div>
            ) : data ? (
              <div className="flex flex-col items-start gap-1 rounded-xl border border-dashed border-border p-5">
                <Monitor className="mb-1 size-5 text-muted-foreground" aria-hidden />
                <p className="text-sm font-medium">{t('computers.emptyTitle')}</p>
                <p className="max-w-prose text-sm text-muted-foreground">{t('computers.emptyBody')}</p>
                {offerUrl && (
                  <Button size="sm" className="mt-3" asChild>
                    <a href={offerUrl} target="_blank" rel="noreferrer">
                      {offer?.price ? t('computers.getOneFor', { price: offer.price }) : t('computers.getOne')} <ExternalLink />
                    </a>
                  </Button>
                )}
              </div>
            ) : (
              <div className={GRID}>{[0, 1].map((i) => <div key={i} className="aspect-[16/13] animate-pulse rounded-xl bg-muted/50" />)}</div>
            )}
          </section>
        )}

        <section aria-labelledby="computers-overview-tabs">
          <SectionHeader id="computers-overview-tabs" title={t('computers.browserTabs')}
            detail={!entries.length ? undefined : searching ? t('computers.foundCount', { found: tabs.length, count: entries.length })
              : t('computers.awakeCount', { awake, count: entries.length })}>
            {entries.length > 0 && (
              <InputGroup className="h-8 w-44 sm:w-56">
                <InputGroupAddon><Search /></InputGroupAddon>
                <InputGroupInput value={query} onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Escape' && query) { e.stopPropagation(); setQuery(''); } }}
                  placeholder={t('computers.searchTabs')} aria-label={t('computers.searchTabs')} className="text-xs" />
                {query && (
                  <InputGroupAddon align="inline-end">
                    <InputGroupButton size="icon-xs" onClick={() => setQuery('')} aria-label={t('computers.clearSearch')}><X /></InputGroupButton>
                  </InputGroupAddon>
                )}
              </InputGroup>
            )}
            {entries.length > 0 && (
              <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={onOpenBrowser}>
                <Globe /> {t('computers.openBrowser')}
              </Button>
            )}
            <Button variant="outline" size="sm" onClick={onNewTab}><Plus /> {t('browser.newTab')}</Button>
          </SectionHeader>
          {entries.length > 0 && tabs.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border p-5 text-sm text-muted-foreground">
              {t('computers.noTabsFound', { query: query.trim() })}
            </div>
          ) : entries.length > 0 ? (
            <>
              <div className={GRID}>
                {shownTabs.map((entry) => <TabCard key={entry.key} entry={entry} onOpen={() => onOpenEntry(entry)} />)}
              </div>
              {!searching && tabs.length > TABS_SHOWN && (
                <div className="mt-3 flex justify-center">
                  <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => setAllTabs((v) => !v)}>
                    {allTabs ? t('computers.showRecentTabs') : t('computers.showAllTabs', { count: tabs.length })}
                  </Button>
                </div>
              )}
            </>
          ) : (
            <div className="flex flex-col items-start gap-1 rounded-xl border border-dashed border-border p-5">
              <Globe className="mb-1 size-5 text-muted-foreground" aria-hidden />
              <p className="text-sm font-medium">{t('computers.noTabs')}</p>
              <p className="max-w-prose text-sm text-muted-foreground">{t('computers.noTabsBody')}</p>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

function SectionHeader({ id, title, detail, children }: { id: string; title: string; detail?: string; children?: React.ReactNode }) {
  return (
    <div className="mb-3 flex min-h-8 flex-wrap items-center gap-x-2 gap-y-2">
      <h2 id={id} className="text-sm font-medium text-foreground">{title}</h2>
      {detail && <span className="text-xs tabular-nums text-muted-foreground">{detail}</span>}
      <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-1">{children}</div>
    </div>
  );
}

/** The picture on top of a card: what the screen shows, or a quiet stand-in. */
function Screen({ children, dim }: { children: React.ReactNode; dim?: boolean }) {
  return (
    <span className={cn('relative block aspect-[16/10] w-full overflow-hidden border-b border-border/60 bg-muted/40', dim && 'bg-muted/20')}>
      {children}
    </span>
  );
}

function StandIn({ icon, label }: { icon: React.ReactNode; label?: string }) {
  return (
    <span className="absolute inset-0 flex flex-col items-center justify-center gap-1.5 text-muted-foreground/60 [&_svg]:size-6">
      {icon}
      {label && <span className="max-w-[80%] truncate text-xs">{label}</span>}
    </span>
  );
}

function StateDot({ tone }: { tone: 'on' | 'off' | 'warn' | 'busy' }) {
  return (
    <span aria-hidden className={cn('size-1.5 shrink-0 rounded-full',
      tone === 'on' ? 'bg-success' : tone === 'warn' ? 'bg-warning' : tone === 'busy' ? 'animate-pulse bg-info' : 'bg-muted-foreground/40')} />
  );
}

function ComputerCard({ computer: c, state, onOpen }: { computer: AcentaComputer; state: string; onOpen: () => void }) {
  const t = useT();
  const [broken, setBroken] = useState(false);
  const name = c.agent ? t('computers.agentComputer', { agent: c.agent.name }) : c.name;
  const Icon = c.agent ? Bot : Monitor;
  // A sleeping computer keeps the last picture of its screen: it shows where it stopped.
  const showScreen = !!c.thumbnailUrl && !broken && !c.checkoutNeeded;
  const operator = operatorOf(c);
  const inUse = operator?.kind === 'person' || operator?.kind === 'agent';
  const sharedWith = c.sharedWith ?? [];
  const sharing = c.sharedBy
    ? t('computers.sharedBy', { name: c.sharedBy.name })
    : sharedWith.length === 1 ? t('computers.sharedWithOne', { name: sharedWith[0].name })
    : sharedWith.length > 1 ? t('computers.sharedWithCount', { count: sharedWith.length }) : '';
  return (
    <button type="button" onClick={onOpen} className={cn(CARD, c.attention ? 'ring-warning/50 hover:ring-warning/70' : inUse && 'ring-info/40 hover:ring-info/60')}>
      <Screen dim={!c.online}>
        {showScreen
          // eslint-disable-next-line @next/next/no-img-element
          ? <img src={c.thumbnailUrl!} alt="" onError={() => setBroken(true)}
              className={cn('size-full object-cover object-top', !c.online && 'opacity-45 saturate-50')} />
          : <StandIn icon={c.online ? <Icon aria-hidden /> : <Moon aria-hidden />} />}
        {showScreen && !c.online && (
          <span className="absolute bottom-2 right-2 flex items-center gap-1 rounded-md bg-background/85 px-1.5 py-0.5 text-xs text-muted-foreground shadow-sm backdrop-blur-sm">
            <Moon className="size-3" aria-hidden /> {t('computers.asleep')}
          </span>
        )}
        {c.attention && (
          <span className="absolute left-2 top-2 rounded-md bg-warning px-1.5 py-0.5 text-xs font-medium text-background shadow-sm">
            {t('computers.needsYou')}
          </span>
        )}
        {sharing && (
          <span className="absolute right-2 top-2 flex max-w-[70%] items-center gap-1 rounded-md bg-background/85 px-1.5 py-0.5 text-xs text-muted-foreground shadow-sm backdrop-blur-sm">
            <Users className="size-3 shrink-0" aria-hidden /> <span className="truncate">{sharing}</span>
          </span>
        )}
      </Screen>
      <span className="flex flex-col gap-1 p-3">
        <span className="flex items-center gap-2">
          <Icon className="size-4 shrink-0 text-foreground/70" aria-hidden />
          <span className="min-w-0 flex-1 truncate text-sm font-medium">{name}</span>
        </span>
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <StateDot tone={c.attention || c.checkoutNeeded ? 'warn' : inUse ? 'busy' : c.online ? 'on' : 'off'} />
          <span className={cn('truncate', inUse && !c.attention && 'text-foreground')}>{c.attention || state}</span>
        </span>
      </span>
    </button>
  );
}

function TabCard({ entry, onOpen }: { entry: TabEntry; onOpen: () => void }) {
  const t = useT();
  const { timeAgoShort } = useFormatters();
  const { agents } = useWorkspace();
  const tab = entry.tab;
  const title = entryLabel(entry) || t('browser.untitled');
  const host = hostOf(tab?.url) || (entry.kind === 'permanent' ? entry.context.domain || '' : '');
  const awake = !!tab && !tab.asleep;
  const busy = !!tab && tabHasFreshAgentActivity(tab);
  const usedAt = entryUsedAt(entry);
  const busyText = busy
    ? t(`browser.agentAction.${knownAction(tab!.activity?.action)}` as MessageKey,
        { agent: actorName(tab!.activity?.actor, agents) || t('browser.agentGeneric') })
    : '';
  return (
    <button type="button" onClick={onOpen} className={cn(CARD, busy && 'ring-info/40 hover:ring-info/60')}>
      <Screen dim={!awake}>
        <StandIn icon={awake ? <Globe aria-hidden /> : <Moon aria-hidden />} label={host} />
        {awake && (
          <BrowserThumbnail tabId={tab!.id} pageUrl={tab!.url} title={title} enabled
            className="absolute inset-0 h-full border-b-0 bg-card" refreshMs={busy ? 10_000 : 60_000} />
        )}
        {entry.kind === 'temporary' && (
          <span title={t('computers.temporaryHint')}
            className="absolute right-2 top-2 flex items-center gap-1 rounded-md bg-background/85 px-1.5 py-0.5 text-xs text-muted-foreground shadow-sm backdrop-blur-sm">
            <Timer className="size-3" aria-hidden /> {t('computers.temporary')}
          </span>
        )}
      </Screen>
      <span className="flex flex-col gap-1 p-3">
        <span className="truncate text-sm font-medium">{title}</span>
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <StateDot tone={busy ? 'busy' : awake ? 'on' : 'off'} />
          <span className="sr-only">{awake ? t('computers.tabAwake') : t('computers.asleep')}</span>
          <span className={cn('min-w-0 flex-1 truncate', busy && 'text-foreground')}>{busy ? busyText : host || (awake ? t('computers.tabAwake') : t('computers.asleep'))}</span>
          {usedAt > 0 && <span className="shrink-0 tabular-nums">{timeAgoShort(usedAt)}</span>}
        </span>
      </span>
    </button>
  );
}
