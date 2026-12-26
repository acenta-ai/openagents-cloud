'use client';
/* What a visitor does on a jam's page, told to the server as names from fixed lists (lib/jam-signal):
   which tab they open, how far they read the notes, that they opened a file, how long the page
   stayed in front, and the Fork and Share buttons. Never an address, a file name or any text. */
import { useEffect } from 'react';
import { jamSignal } from './jam-signal';

const TABS: Record<string, string> = { notes: 'notes', chat: 'conversation', comments: 'comments', agents: 'agent', people: 'people' };
const DEPTHS = [25, 50, 75, 100];
const STAYS = [30, 120, 600];

/** A file as one of a few kinds, from its name and type. */
export function fileKind(name: string, contentType = ''): string {
  const ext = (name.split('.').pop() || '').toLowerCase();
  const type = contentType.toLowerCase();
  if (ext === 'html' || ext === 'htm' || type.includes('html')) return 'page';
  if (type.startsWith('image/') || ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg'].includes(ext)) return 'image';
  if (type.startsWith('video/') || ['mp4', 'webm', 'mov'].includes(ext)) return 'video';
  if (['md', 'txt', 'pdf', 'doc', 'docx', 'ppt', 'pptx'].includes(ext)) return 'document';
  if (['csv', 'json', 'xlsx', 'xls', 'tsv', 'yaml', 'yml'].includes(ext)) return 'data';
  if (['js', 'ts', 'tsx', 'jsx', 'py', 'go', 'rs', 'java', 'c', 'cpp', 'sh', 'css', 'sql'].includes(ext)) return 'code';
  return 'other';
}

/** How far down a scrolled area the reader is, as the largest of 25/50/75/100 reached; null before 25. */
export function depthReached(scrollTop: number, clientHeight: number, scrollHeight: number): number | null {
  if (scrollHeight <= 0) return null;
  const percent = ((scrollTop + clientHeight) / scrollHeight) * 100;
  const reached = DEPTHS.filter((d) => percent >= d - 0.5);
  return reached.length ? reached[reached.length - 1] : null;
}

/** Watches one jam page for a visitor. `root`: the page's outer element. Off for the owner and in previews. */
export function useJamPageSignals(root: HTMLElement | null, on: boolean): void {
  useEffect(() => {
    if (!on || !root) return;
    const click = (event: Event) => {
      const target = event.target instanceof Element ? event.target : null;
      if (!target) return;
      const tab = target.closest<HTMLElement>('[data-jam-tab]')?.dataset.jamTab;
      if (tab && TABS[tab]) { jamSignal('tab_opened', TABS[tab]); return; }
      if (target.closest('[data-jam-fork]')) { jamSignal('fork_clicked'); return; }
      if (target.closest('[data-jam-page-share]')) jamSignal('share_clicked');
    };
    // The notes are read in whichever area holds them: the work side on a desktop, the Notes tab on a phone.
    const told = new Set<number>();
    const scroll = (event: Event) => {
      const area = event.target instanceof HTMLElement ? event.target : null;
      if (!area || !(area.querySelector('[data-jam-topic], [data-jam-topic-text]') || area.closest('[data-jam-notes-panel]'))) return;
      const depth = depthReached(area.scrollTop, area.clientHeight, area.scrollHeight);
      for (const d of DEPTHS) {
        if (depth !== null && d <= depth && !told.has(d)) { told.add(d); jamSignal('notes_read', String(d)); }
      }
    };
    root.addEventListener('click', click, true);
    root.addEventListener('scroll', scroll, true);
    // Seconds the page was in front, counted only while it is.
    let seconds = 0;
    const stayed = new Set<number>();
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return;
      seconds += 5;
      for (const s of STAYS) {
        if (seconds >= s && !stayed.has(s)) { stayed.add(s); jamSignal('stayed', String(s)); }
      }
      if (stayed.size === STAYS.length) window.clearInterval(timer);
    }, 5000);
    return () => { root.removeEventListener('click', click, true); root.removeEventListener('scroll', scroll, true); window.clearInterval(timer); };
  }, [root, on]);
}
