// @vitest-environment jsdom
import React, { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

vi.mock('@/lib/i18n', () => ({ useT: () => (key: string) => key }));
vi.mock('@/components/agents/agent-avatar', () => ({ AgentAvatar: ({ name }: { name: string }) => React.createElement('span', { 'data-agent-face': name }) }));

import { JamAgentFace, JamAvatarsContext, JamOwnerFaceContext } from './guest-message-row';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement;
let root: Root;
beforeEach(() => { host = document.createElement('div'); document.body.appendChild(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); });

const owner = { seed: 'name:maya', name: 'Maya Lindqvist', agent: 'pricing-notes' };
const show = (name: string, owned: typeof owner | null, pictures: Array<[string, string]> = []) => act(() => {
  root.render(React.createElement(JamAvatarsContext.Provider, { value: new Map(pictures) },
    React.createElement(JamOwnerFaceContext.Provider, { value: owned }, React.createElement(JamAgentFace, { name, size: 40 }))));
});

it('draws the agent alone where the jam is not a published one', () => {
  show('pricing-notes', null);
  expect(host.querySelector('[data-agent-face="pricing-notes"]')).not.toBeNull();
  expect(host.querySelector('[data-jam-agent-owner]')).toBeNull();
});

it('puts the owner’s picture on the corner of the jam’s agent', () => {
  show('pricing-notes', owner, [['name:maya', 'https://example.test/maya.png']]);
  const corner = host.querySelector('[data-jam-agent-owner]')!;
  expect(host.querySelector('[data-agent-face="pricing-notes"]')).not.toBeNull();
  expect(corner.querySelector('img')?.getAttribute('src')).toBe('https://example.test/maya.png');
  expect(host.querySelector('[data-jam-agent-face]')!.getAttribute('title')).toBe('Maya Lindqvist');
});

it('uses the owner’s initials when they have no picture', () => {
  show('pricing-notes', owner);
  expect(host.querySelector('[data-jam-agent-owner] [data-person-initials]')?.textContent).toBe('ML');
});

it('leaves another agent in the jam as it is', () => {
  show('helper', owner, [['name:maya', 'https://example.test/maya.png']]);
  expect(host.querySelector('[data-agent-face="helper"]')).not.toBeNull();
  expect(host.querySelector('[data-jam-agent-owner]')).toBeNull();
});
