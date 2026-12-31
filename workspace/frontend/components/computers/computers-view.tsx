'use client';

/**
 * The Computers tab (cloud only; replaces the Browser tab). It opens on an overview:
 * the person's Acenta computers (the ones they bought and their agents' own computers)
 * and the shared browser's tabs as cards. A short list on the left switches between the
 * overview, each computer and the shared browser. A computer opens Acenta's own viewer
 * for it in a frame (live screen, take over, terminal); the shared browser opens the
 * usual browser view, which has its own tab strip.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { Bot, ExternalLink, Globe, LayoutGrid, Monitor, Plus, Users } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { WithTooltip } from '@/components/ui/with-tooltip';
import { DetailHeader } from '@/components/layout/app-header';
import { useLayout } from '@/components/layout/layout-context';
import { BrowserView } from '@/components/browser/browser-view';
import { NewBrowserTabDialog } from '@/components/browser/new-browser-tab-dialog';
import { buildTabEntries, type TabEntry } from '@/components/browser/tab-model';
import { useOpenAgentsAuth } from '@/lib/openagents-auth-context';
import { useWorkspace } from '@/lib/workspace-context';
import { useT } from '@/lib/i18n';
import { cn } from '@/lib/utils';
import { listMyComputers, type AcentaComputer, type AcentaComputers } from '@/lib/computers-api';
import { ComputersOverview, operatorOf } from './computers-overview';
import { ShareComputerDialog } from './share-computer-dialog';

const POLL_MS = 20_000;
// Embed links last 12 hours; open a fresh one when the one in use is older than this.
const EMBED_MAX_AGE_MS = 6 * 3600_000;
// v2: the tab now opens on the overview, so a choice saved before it existed is not carried over.
const SELECTION_KEY = 'oa_computers_selection_v2';

type Selection = { kind: 'overview' } | { kind: 'computer'; id: string } | { kind: 'browser' };

export function ComputersView() {
  const t = useT();
  const { isMobile } = useLayout();
  const { idToken } = useOpenAgentsAuth();
  const { workspace, browserTabs, browserContexts, setSelectedBrowserTabId, setSelectedBrowserContextId } = useWorkspace();
  const [newTabOpen, setNewTabOpen] = useState(false);
  const workspaceId = workspace?.workspaceId || '';
  const [data, setData] = useState<AcentaComputers | null>(null);
  const [selection, setSelection] = useState<Selection | null>(() => {
    if (typeof window === 'undefined') return null;
    try { return JSON.parse(localStorage.getItem(SELECTION_KEY) || 'null'); } catch { return null; }
  });

  const load = useCallback(async () => {
    if (!idToken || !workspaceId || document.hidden) return;
    try { setData(await listMyComputers(workspaceId, idToken, AbortSignal.timeout(15_000))); } catch { /* keep the last list */ }
  }, [idToken, workspaceId]);
  useEffect(() => {
    void load();
    const timer = window.setInterval(load, POLL_MS);
    window.addEventListener('focus', load);
    return () => { window.clearInterval(timer); window.removeEventListener('focus', load); };
  }, [load]);

  const computers = useMemo(() => data?.computers ?? [], [data]);
  const { permanent, temporary } = buildTabEntries(browserTabs, browserContexts);
  const browserEntries: TabEntry[] = [...permanent, ...temporary];

  // Until the person picks something, and when their computer is gone: the overview.
  const current: Selection = selection && (selection.kind !== 'computer' || computers.some((c) => c.id === selection.id))
    ? selection
    : { kind: 'overview' };
  const choose = (next: Selection) => {
    setSelection(next);
    try { localStorage.setItem(SELECTION_KEY, JSON.stringify(next)); } catch { /* private mode */ }
  };
  const openBrowserEntry = (entry: TabEntry) => {
    if (entry.tab) { setSelectedBrowserTabId(entry.tab.id); setSelectedBrowserContextId(null); }
    else if (entry.kind === 'permanent') { setSelectedBrowserTabId(null); setSelectedBrowserContextId(entry.context.id); }
    choose({ kind: 'browser' });
  };

  const computer = current.kind === 'computer' ? computers.find((c) => c.id === current.id) ?? null : null;
  const offer = data?.offer;

  const list = (
    <nav aria-label={t('computers.title')} className={cn('flex shrink-0 flex-col gap-4 overflow-y-auto',
      isMobile ? 'flex-row gap-2 border-b border-border px-2 py-2' : 'w-60 border-r border-border px-2 py-3')}>
      <ListItem active={current.kind === 'overview'} onClick={() => choose({ kind: 'overview' })}
        icon={<LayoutGrid className="size-4" />} label={t('computers.overview')} compact={isMobile} />
      <section className={cn(isMobile ? 'contents' : 'flex flex-col gap-0.5')}>
        {!isMobile && <h2 className="px-2 pb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">{t('computers.yourComputers')}</h2>}
        {computers.map((c) => (
          <ListItem key={c.id} active={current.kind === 'computer' && current.id === c.id} onClick={() => choose({ kind: 'computer', id: c.id })}
            icon={c.agent ? <Bot className="size-4" /> : <Monitor className="size-4" />}
            label={c.agent ? c.agent.name : c.name}
            detail={c.attention ? t('computers.needsYou') : stateLabel(c, t)}
            dot={c.online ? 'on' : c.checkoutNeeded ? 'warn' : 'off'} highlight={!!c.attention} compact={isMobile} />
        ))}
        {data && !isMobile && (
          computers.length === 0 ? (
            <div className="mx-1 mt-1 rounded-md border border-dashed border-border p-3 text-xs text-muted-foreground">
              <p className="font-medium text-foreground">{t('computers.emptyTitle')}</p>
              <p className="mt-1">{t('computers.emptyBody')}</p>
              {offer?.url && (
                <a className="mt-2 inline-flex items-center gap-1 font-medium text-primary hover:underline" href={withUtm(offer.url)} target="_blank" rel="noreferrer">
                  {offer.price ? t('computers.getOneFor', { price: offer.price }) : t('computers.getOne')} <ExternalLink className="size-3" />
                </a>
              )}
            </div>
          ) : offer?.url ? (
            <a className="flex items-center gap-2 rounded-md px-2 py-1.5 text-xs text-muted-foreground hover:bg-accent hover:text-foreground" href={withUtm(offer.url)} target="_blank" rel="noreferrer">
              <Plus className="size-3.5" /> {t('computers.addComputer')}
            </a>
          ) : null
        )}
      </section>
      <section className={cn(isMobile ? 'contents' : 'flex flex-col gap-0.5')}>
        {!isMobile && <h2 className="px-2 pb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">{t('computers.sharedBrowser')}</h2>}
        <ListItem active={current.kind === 'browser'} onClick={() => choose({ kind: 'browser' })}
          icon={<Globe className="size-4" />} label={t('browser.cloudBrowser')}
          detail={browserEntries.length ? t('computers.tabCount', { count: browserEntries.length }) : t('computers.noTabs')} compact={isMobile} />
      </section>
    </nav>
  );

  return (
    <div className={cn('flex h-full', isMobile ? 'flex-col' : 'flex-row')}>
      {/* The overview shows everything the list does, as cards; the list comes with an open computer or browser. */}
      {(isMobile || current.kind !== 'overview') && list}
      <div className="relative flex min-w-0 flex-1 flex-col">
        {computer ? <ComputerPane key={computer.id} computer={computer} workspaceId={workspaceId} idToken={idToken || ''} onShared={load} />
          : current.kind === 'browser' ? <BrowserView />
          : current.kind === 'overview' ? (
            <>
              <DetailHeader titleInHeader title={<>
                <LayoutGrid className="size-4 shrink-0 text-foreground/70" />
                <p className="truncate text-sm font-medium">{t('computers.title')}</p>
              </>} />
              <ComputersOverview data={data} entries={browserEntries} stateLabel={(c) => stateLabel(c, t)}
                offerUrl={offer?.url ? withUtm(offer.url) : null}
                onOpenComputer={(c) => choose({ kind: 'computer', id: c.id })} onOpenEntry={openBrowserEntry}
                onOpenBrowser={() => choose({ kind: 'browser' })} onNewTab={() => setNewTabOpen(true)} />
              <NewBrowserTabDialog open={newTabOpen} onOpenChange={setNewTabOpen} />
            </>
          ) : null}
      </div>
    </div>
  );
}

function withUtm(url: string) {
  return url + (url.includes('?') ? '&' : '?') + 'utm_source=workspace&utm_medium=computers_tab';
}

function stateLabel(c: AcentaComputer, t: ReturnType<typeof useT>) {
  if (c.checkoutNeeded) return t('computers.notPaid');
  const operator = operatorOf(c);
  if (operator?.kind === 'you') return t('computers.youHaveControl');
  if (operator?.kind === 'person') return t('computers.inUseBy', { name: operator.name });
  if (operator?.kind === 'agent') return t('computers.agentWorking', { name: operator.name });
  if (c.online) return t('computers.on');
  if (c.state === 'stopped') return t('computers.asleep');
  return t('computers.starting');
}

function ListItem({ active, onClick, icon, label, detail, dot, highlight, compact }: {
  active: boolean; onClick: () => void; icon: React.ReactNode; label: string; detail?: string;
  dot?: 'on' | 'off' | 'warn'; highlight?: boolean; compact?: boolean;
}) {
  return (
    <button type="button" onClick={onClick} aria-current={active ? 'page' : undefined}
      className={cn('flex min-w-0 shrink-0 items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-accent',
        active && 'bg-accent font-medium', compact && 'border border-border')}>
      <span className="relative text-foreground/70">
        {icon}
        {dot && <span className={cn('absolute -bottom-0.5 -right-0.5 size-2 rounded-full ring-2 ring-background',
          dot === 'on' ? 'bg-emerald-500' : dot === 'warn' ? 'bg-amber-500' : 'bg-muted-foreground/40')} />}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate">{label}</span>
        {detail && !compact && <span className={cn('block truncate text-xs', highlight ? 'text-amber-600 dark:text-amber-400' : 'text-muted-foreground')}>{detail}</span>}
      </span>
    </button>
  );
}

/** One computer: Acenta's viewer for it, framed. The frame keeps its link until it gets old. */
function ComputerPane({ computer, workspaceId, idToken, onShared }: {
  computer: AcentaComputer; workspaceId: string; idToken: string; onShared: () => void;
}) {
  const t = useT();
  const [shareOpen, setShareOpen] = useState(false);
  const sharedWith = computer.sharedWith ?? [];
  const [src, setSrc] = useState(() => ({ url: computer.embedUrl, at: Date.now() }));
  useEffect(() => {
    if (Date.now() - src.at > EMBED_MAX_AGE_MS && computer.embedUrl !== src.url) setSrc({ url: computer.embedUrl, at: Date.now() });
  }, [computer.embedUrl, src]);
  const title = computer.agent ? t('computers.agentComputer', { agent: computer.agent.name }) : computer.name;
  return (
    <>
      <DetailHeader titleInHeader title={<>
        {computer.agent ? <Bot className="size-4 shrink-0 text-foreground/70" /> : <Monitor className="size-4 shrink-0 text-foreground/70" />}
        <p className="truncate text-sm font-medium">{title}</p>
      </>}>
        {computer.sharedBy ? (
          <span className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
            <Users className="size-3.5 shrink-0" aria-hidden />
            <span className="truncate">{t('computers.sharedBy', { name: computer.sharedBy.name })}</span>
          </span>
        ) : (
          <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => setShareOpen(true)}>
            <Users /> {sharedWith.length ? t('computers.sharedCount', { count: sharedWith.length }) : t('computers.share')}
          </Button>
        )}
        {computer.manageUrl && (
          <WithTooltip label={t('computers.openOnAcenta')}>
            <Button variant="ghost" size="icon-sm" className="text-muted-foreground" aria-label={t('computers.openOnAcenta')} asChild>
              <a href={computer.manageUrl} target="_blank" rel="noreferrer"><ExternalLink /></a>
            </Button>
          </WithTooltip>
        )}
      </DetailHeader>
      {!computer.sharedBy && (
        <ShareComputerDialog open={shareOpen} onOpenChange={setShareOpen} workspaceId={workspaceId} idToken={idToken}
          computerId={computer.id} computerName={title} onSaved={onShared} />
      )}
      <iframe src={src.url} title={title} className="min-h-0 w-full flex-1 border-0 bg-[#0d1117]"
        allow="clipboard-read; clipboard-write; fullscreen" />
    </>
  );
}
