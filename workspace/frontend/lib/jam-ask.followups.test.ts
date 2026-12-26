import { expect, it } from 'vitest';
import { askMessage, followUpsOf } from './jam-ask';

const q = (id: string, text: string) => askMessage({ id, source: 'human:v1', payload: { content: text, message_type: 'chat' } });
const a = (id: string, text: string, follow?: unknown) => askMessage({ id, source: 'openagents:agent', payload: { content: text, message_type: 'chat' }, metadata: follow === undefined ? {} : { jam_followups: follow } });

it('offers the follow-ups of the newest answer only', () => {
  const messages = [q('1', 'First?'), a('2', 'One.', ['Old follow-up?']), q('3', 'Second?'), a('4', 'Two.', ['How do I start?', 'What next?'])];
  expect(followUpsOf({ messages, busy: false })).toEqual({ questions: ['How do I start?', 'What next?'], pending: false });
});

it('offers none while a question is with the agent, or after the visitor asked again', () => {
  const messages = [q('1', 'First?'), a('2', 'One.', ['What next?'])];
  expect(followUpsOf({ messages, busy: true }).questions).toEqual([]);
  expect(followUpsOf({ messages: [...messages, q('3', 'Again?')], busy: false }).questions).toEqual([]);
});

it('says when they are still being written, and takes only text', () => {
  expect(followUpsOf({ messages: [q('1', 'First?'), a('2', 'One.', 'pending')], busy: false })).toEqual({ questions: [], pending: true });
  expect(a('2', 'One.', ['Ok?', 7, '', null]).followUps).toEqual(['Ok?']);
  expect(a('2', 'One.').followUps).toBeUndefined();
});
