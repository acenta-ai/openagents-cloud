// @vitest-environment jsdom
import React, { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const told: Array<[string, string | undefined]> = [];
vi.mock('./jam-signal', () => ({ jamSignal: (name: string, detail?: string) => { told.push([name, detail]); } }));

import { useJamPageSignals } from './jam-page-signals';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement;
let root: Root;
beforeEach(() => { told.length = 0; vi.useFakeTimers(); host = document.createElement('div'); document.body.appendChild(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); vi.useRealTimers(); });

function Page({ on }: { on: boolean }) {
  const [el, setEl] = React.useState<HTMLElement | null>(null);
  useJamPageSignals(el, on);
  return React.createElement('div', { ref: setEl },
    React.createElement('button', { 'data-jam-tab': 'agents' }, 'Agent'),
    React.createElement('button', { 'data-jam-fork': '' }, React.createElement('span', { id: 'fork-label' }, 'Fork agent')),
    React.createElement('button', { 'data-jam-page-share': '' }, 'Share'),
    React.createElement('div', { id: 'notes' }, React.createElement('article', { 'data-jam-topic': 'a' })),
    React.createElement('div', { id: 'chat' }, React.createElement('p', null, 'hello')));
}
const scrollTo = (id: string, top: number) => {
  const area = host.querySelector<HTMLElement>('#' + id)!;
  Object.defineProperties(area, { scrollTop: { value: top, configurable: true }, clientHeight: { value: 500, configurable: true }, scrollHeight: { value: 5000, configurable: true } });
  area.dispatchEvent(new Event('scroll'));
};

it('reports tabs, the header buttons and how far the notes were read, each depth once', () => {
  act(() => root.render(React.createElement(Page, { on: true })));
  act(() => { host.querySelector<HTMLElement>('[data-jam-tab]')!.click(); host.querySelector<HTMLElement>('#fork-label')!.click(); host.querySelector<HTMLElement>('[data-jam-page-share]')!.click(); });
  expect(told).toEqual([['tab_opened', 'agent'], ['fork_clicked', undefined], ['share_clicked', undefined]]);
  told.length = 0;
  act(() => { scrollTo('chat', 4500); });           // the conversation is not the notes
  expect(told).toEqual([]);
  act(() => { scrollTo('notes', 2200); scrollTo('notes', 2300); scrollTo('notes', 4500); });
  expect(told).toEqual([['notes_read', '25'], ['notes_read', '50'], ['notes_read', '75'], ['notes_read', '100']]);
});

it('reports how long the page stayed in front, and nothing for the owner', () => {
  act(() => root.render(React.createElement(Page, { on: true })));
  act(() => { vi.advanceTimersByTime(125_000); });
  expect(told).toEqual([['stayed', '30'], ['stayed', '120']]);
  told.length = 0;
  act(() => root.render(React.createElement(Page, { on: false })));
  act(() => { host.querySelector<HTMLElement>('[data-jam-tab]')!.click(); vi.advanceTimersByTime(700_000); });
  expect(told).toEqual([]);
});
