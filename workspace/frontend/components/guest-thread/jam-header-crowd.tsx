'use client';

import { Bot, Plus, RefreshCw, UserPlus } from 'lucide-react';
import { AgentAvatar } from '@/components/agents/agent-avatar';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { useT } from '@/lib/i18n';
import type { ThreadPerson } from '@/lib/guest-thread';
import type { GuestThreadAgent } from '@/lib/guest-thread-api';
import type { JamVisitors } from '@/lib/jam-social';
import { PersonAvatar } from './guest-message-row';

/**
 * In the jam's header: who is here (agents first, then people) as overlapping pictures that open
 * the People tab, and a "+" to invite someone or add an agent. A published jam also shows its
 * visitors (who asked its agent or liked it) after them, as unnamed faces.
 */

/** Pictures shown before the rest become "+N". */
const SHOWN = 5;
const FACE = 'size-6 shrink-0 rounded-full ring-2 ring-background';

const later = (run: () => void) => { setTimeout(run, 0); };

export interface CrowdAction { label: string; hint?: string; onClick: () => void }

export function JamHeaderCrowd({ agents, people, visitors, onOpen, invite, addAgent, update }: {
  agents: GuestThreadAgent[];
  people: ThreadPerson[];
  visitors?: JamVisitors | null;
  /** Opens the list of everyone here. */
  onOpen: () => void;
  invite?: CrowdAction | null;
  addAgent?: CrowdAction | null;
  /** Owner only: hand the jam to the owner's own agent to keep it current. */
  update?: CrowdAction | null;
}) {
  const t = useT();
  const visiting = visitors?.total ?? 0;
  const total = agents.length + people.length + visiting;
  if (total === 0 && !invite && !addAgent && !update) return null;
  const faces = [
    ...agents.map((agent) => ({ key: `agent:${agent.name}`, face: <AgentAvatar name={agent.name} size={24} className={`${FACE} bg-background [&_svg]:size-full!`} /> })),
    ...people.map((person) => ({ key: `person:${person.key}`, face: <PersonAvatar seed={person.avatarSeed} name={person.name} className={`${FACE} size-6 text-[0.6rem]`} /> })),
    ...(visitors?.faces ?? []).map((seed) => ({ key: `visitor:${seed}`, face: <span className="flex" data-jam-crowd-visitor=""><PersonAvatar seed={seed} className={`${FACE} size-6`} /></span> })),
  ];
  // Everyone counts, with or without a picture: visitors past the ones the server sent are part of "+N".
  const more = Math.max(0, total - Math.min(faces.length, SHOWN));
  const here = t('jamPage.crowdSummary', { agents: t('jamPage.crowdAgents', { count: agents.length }), people: t('jamPage.crowdPeople', { count: people.length }) });
  const summary = visiting ? t('jamPage.crowdWithVisitors', { here, visitors: t('jamPage.crowdVisitors', { count: visiting }) }) : here;
  return (
    <div className="hidden shrink-0 items-center gap-1.5 md:flex" data-jam-crowd="">
      {total > 0 && (
        <button type="button" onClick={onOpen} title={summary} aria-label={summary}
          className="flex items-center rounded-full py-0.5 pr-0.5 pl-0.5 outline-none hover:opacity-85 focus-visible:ring-2 focus-visible:ring-violet-600/40" data-jam-crowd-faces="">
          {faces.slice(0, SHOWN).map((item, index) => <span key={item.key} className={index ? '-ml-2 flex' : 'flex'} style={{ zIndex: SHOWN - index }}>{item.face}</span>)}
          {/* Above the last picture, so its "+" isn't hidden under it. */}
          {more > 0 && <span className={`${FACE} relative -ml-2 grid place-items-center bg-muted font-mono text-[10px] text-muted-foreground`} style={{ zIndex: SHOWN + 1 }} data-jam-crowd-more="">+{more}</span>}
        </button>
      )}
      {/* Not modal, and the action waits for the menu to close: an item may open a dialog, which must not inherit the menu's lock on the page. */}
      {(invite || addAgent || update) && (
        <DropdownMenu modal={false}>
          <DropdownMenuTrigger asChild>
            <button type="button" title={t('jamPage.crowdAdd')} aria-label={t('jamPage.crowdAdd')}
              className="grid size-6 shrink-0 place-items-center rounded-full border border-dashed text-muted-foreground outline-none hover:border-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-violet-600/40 data-[state=open]:border-foreground data-[state=open]:text-foreground" data-jam-crowd-add="">
              <Plus className="size-3.5" aria-hidden="true" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="min-w-52">
            {invite && (
              <DropdownMenuItem onSelect={() => later(invite.onClick)} data-jam-crowd-invite="">
                <UserPlus aria-hidden="true" />
                <span className="grid leading-tight"><span>{invite.label}</span>{invite.hint && <span className="text-xs text-muted-foreground">{invite.hint}</span>}</span>
              </DropdownMenuItem>
            )}
            {addAgent && (
              <DropdownMenuItem onSelect={() => later(addAgent.onClick)} data-jam-crowd-add-agent="">
                <Bot aria-hidden="true" />
                <span>{addAgent.label}</span>
              </DropdownMenuItem>
            )}
            {update && (
              <DropdownMenuItem onSelect={() => later(update.onClick)} data-jam-crowd-update="">
                <RefreshCw aria-hidden="true" />
                <span className="grid leading-tight"><span>{update.label}</span>{update.hint && <span className="text-xs text-muted-foreground">{update.hint}</span>}</span>
              </DropdownMenuItem>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </div>
  );
}
