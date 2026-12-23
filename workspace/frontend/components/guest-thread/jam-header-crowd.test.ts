// @vitest-environment jsdom
import React, { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const t = (key: string, params?: Record<string, unknown>) => (params ? `${key}:${JSON.stringify(params)}` : key);
vi.mock('@/lib/i18n', () => ({ useT: () => t }));
vi.mock('@/components/agents/agent-avatar', () => ({ AgentAvatar: () => React.createElement('span', { 'data-agent-face': '' }) }));

import { JamHeaderCrowd } from './jam-header-crowd';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement;
let root: Root;
beforeEach(() => { host = document.createElement('div'); document.body.appendChild(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); });

const agents = [{ name: 'helper' }] as never;
const owner = [{ key: 'name:nora', name: 'Nora', role: 'owner', isSelf: false, avatarSeed: 'nora' }] as never;
const show = (visitors: { total: number; faces: string[] } | null) => act(() => {
  root.render(React.createElement(JamHeaderCrowd, { agents, people: owner, visitors, onOpen: () => {} }));
});
const faces = () => host.querySelector('[data-jam-crowd-faces]')!;

it('shows the agent and the owner alone when nobody came by', () => {
  show(null);
  expect(host.querySelectorAll('[data-jam-crowd-visitor]').length).toBe(0);
  expect(host.querySelector('[data-jam-crowd-more]')).toBeNull();
  expect(faces().getAttribute('title')).toContain('jamPage.crowdSummary');
  expect(faces().getAttribute('title')).not.toContain('crowdWithVisitors');
});

it('adds unnamed faces for visitors after the people, and says how many', () => {
  show({ total: 2, faces: ['aaaaaaaaaaaa', 'bbbbbbbbbbbb'] });
  expect(host.querySelectorAll('[data-jam-crowd-visitor]').length).toBe(2);
  expect(host.querySelector('[data-jam-crowd-more]')).toBeNull();
  expect(host.querySelector('[data-person-initials]')?.getAttribute('data-person-initials')).toBe('N');   // only the owner has a name
  expect(faces().getAttribute('title')).toContain('jamPage.crowdWithVisitors');
});

it('counts visitors it has no picture for in "+N"', () => {
  show({ total: 40, faces: ['a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7', 'a8'] });
  // Five pictures: the agent, the owner, three visitors. 42 are here.
  expect(host.querySelectorAll('[data-jam-crowd-visitor]').length).toBe(3);
  expect(host.querySelector('[data-jam-crowd-more]')!.textContent).toBe('+37');
});
