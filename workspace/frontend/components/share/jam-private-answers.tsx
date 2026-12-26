'use client';
/* A visitor's questions on a published jam, answered where they are by the jam's own agent.
   Nobody else who visits sees the exchange; the jam's owner does (lib/jam-ask). */
import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import { Lock } from 'lucide-react';
import { MarkdownContent } from '@/components/chat/markdown-content';
import { Button } from '@/components/ui/button';
import { Spinner } from '@/components/ui/spinner';
import { GuestThreadError } from '@/lib/guest-thread-api';
import { askJam, askView, fetchAsks, followUpsOf, visitorPass, type AskFree, type AskHow, type AskMessage } from '@/lib/jam-ask';
import { jamSignal } from '@/lib/jam-signal';
import { useT } from '@/lib/i18n';
import { JamAgentFace, JamOwnerFaceContext } from '@/components/guest-thread/guest-message-row';

const POLL_MS = 1500;
const FOLLOW_MS = 2000;
const FOLLOW_LOOKS = 8;

export interface PrivateAsk {
  messages: AskMessage[];
  /** A question is with the agent. */
  busy: boolean;
  free: AskFree | null;
  /** The free questions are used: asking on needs an account. */
  spent: boolean;
  /** This visitor has asked here (now or on an earlier visit). */
  asked: boolean;
  ask: (text: string, how?: AskHow) => Promise<void>;
}

/** `on`: the jam takes questions on its page (`publicAsk`). Off, nothing is loaded. */
export function usePrivateAsk(token: string, idToken: string | null, on: boolean): PrivateAsk {
  const [messages, setMessages] = useState<AskMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const [free, setFree] = useState<AskFree | null>(null);
  const [spent, setSpent] = useState(false);
  const idTokenRef = useRef(idToken);
  idTokenRef.current = idToken;
  const load = useCallback(async () => {
    const state = await fetchAsks(token, idTokenRef.current);
    setMessages(state.messages); setBusy(state.busy); setFree(state.free);
    return state;
  }, [token]);
  // An earlier visit's exchange comes back: by the pass this browser keeps, or by the account.
  useEffect(() => {
    if (!on || (!idToken && !visitorPass(token))) return;
    load().catch(() => { /* the box still works */ });
  }, [on, token, idToken, load]);
  useEffect(() => { if (idToken) setSpent(false); }, [idToken]);
  useEffect(() => {
    if (!busy) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const tick = async () => {
      try { const state = await load(); if (!live || !state.busy) return; } catch { /* try again */ }
      if (live) timer = setTimeout(() => { void tick(); }, POLL_MS);
    };
    timer = setTimeout(() => { void tick(); }, POLL_MS);
    return () => { live = false; if (timer) clearTimeout(timer); };
  }, [busy, load]);
  // The answer is in and its follow-up questions are still being written: look a few more times.
  const waitingFollow = !busy && followUpsOf({ messages, busy }).pending;
  const looks = useRef(0);
  useEffect(() => {
    if (!waitingFollow) { looks.current = 0; return; }
    if (looks.current >= FOLLOW_LOOKS) return;
    const timer = setTimeout(() => { looks.current += 1; load().catch(() => { /* none are shown */ }); }, FOLLOW_MS);
    return () => clearTimeout(timer);
  }, [waitingFollow, messages, load]);
  const ask = useCallback(async (text: string, how?: AskHow) => {
    const key = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    try {
      const taken = await askJam(token, text, idTokenRef.current, key, { how });
      setMessages((now) => (now.some((m) => m.id === taken.message.id) ? now : [...now, taken.message]));
      setFree(taken.free); setBusy(true);
    } catch (e) {
      const data = e instanceof GuestThreadError ? e.data as { freeSpent?: boolean; signedIn?: boolean } | null : null;
      if (data?.freeSpent && !data.signedIn) { setSpent(true); return; }   // shown in the thread, with the way on
      throw e;
    }
  }, [token]);
  return { messages, busy, free, spent, asked: messages.length > 0 || spent, ask };
}

export function PrivateAnswers({ state, signedIn, name, onSignUp }: { state: PrivateAsk; signedIn: boolean; name: string; onSignUp: () => void }) {
  const t = useT();
  const owned = useContext(JamOwnerFaceContext);
  const { shown, progress } = askView(state);
  const answers = shown.filter((m) => !m.mine).length;
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView?.({ block: 'end', behavior: 'smooth' }); }, [shown.length, state.busy, state.spent]);
  // An answer reached them: it is on the page while the page is in front.
  useEffect(() => { if (answers > 0 && document.visibilityState === 'visible') jamSignal('ask_answer_seen'); }, [answers]);
  const left = state.free?.left;
  const out = state.spent || (!signedIn && left === 0 && !state.busy);
  const follow = followUpsOf(state).questions;
  const [asking, setAsking] = useState(false);
  return (
    <div className="flex flex-col gap-3.5 px-5 py-4" data-jam-private-answers={state.busy ? 'answering' : shown.length ? 'answered' : 'empty'} data-jam-private-count={answers}>
      <p className="flex items-center gap-1.5 text-[12.5px] text-muted-foreground" data-jam-private-note=""><Lock className="size-3.5 shrink-0" aria-hidden="true" />{t('jamFork.privateNote', { name })}</p>
      {shown.map((m) => m.mine ? (
        <div key={m.id} className="ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-violet-700 px-3.5 py-2 text-[14.5px] whitespace-pre-wrap text-white dark:bg-violet-400 dark:text-violet-950" data-jam-private-question="">{m.text}</div>
      ) : (
        <div key={m.id} className="max-w-[94%] rounded-2xl rounded-bl-md border bg-card px-3.5 py-2.5 text-[14.5px]" data-jam-private-answer="">
          <p className="mb-1 flex items-center gap-1.5 text-[12px] font-semibold text-violet-800 dark:text-violet-200">
            {owned && <JamAgentFace name={owned.agent} size={20} className="shrink-0 [&_svg]:size-full!" aside />}{t('jamFork.personAgent', { name })}
          </p>
          <MarkdownContent content={m.text} agentNames={[]} />
        </div>
      ))}
      {follow.length > 0 && !out && (
        <div className="flex flex-wrap gap-1.5" data-jam-private-followups="">
          {follow.map((question) => (
            <button key={question} type="button" disabled={asking} onClick={() => { setAsking(true); state.ask(question, 'followup').catch(() => { /* the box under the page still works */ }).finally(() => setAsking(false)); }}
              className="rounded-full border border-violet-600/35 bg-violet-600/[0.06] px-3 py-1.5 text-left text-[13px] text-violet-900 outline-none hover:bg-violet-600/15 focus-visible:ring-2 focus-visible:ring-violet-600/40 disabled:opacity-60 dark:text-violet-100" data-jam-private-followup="">
              {question}
            </button>
          ))}
        </div>
      )}
      {state.busy && (
        <p className="flex items-center gap-2 text-[13px] text-muted-foreground" role="status" data-jam-private-progress=""><Spinner />{progress || t('jamFork.privateAnswering', { name })}</p>
      )}
      {!signedIn && !state.busy && shown.length > 0 && (out ? (
        <div className="flex flex-wrap items-center gap-2.5 rounded-lg border border-violet-600/30 bg-violet-600/[0.06] px-3.5 py-2.5" data-jam-private-left="0">
          <p className="min-w-0 flex-1 text-[13.5px]">{t('jamFork.privateUsed')}</p>
          <Button size="sm" onClick={() => { jamSignal('ask_signup_clicked'); onSignUp(); }} className="bg-violet-700 text-white hover:bg-violet-800 dark:bg-violet-400 dark:text-violet-950">{t('jamFork.privateSignUp')}</Button>
        </div>
      ) : typeof left === 'number' && <p className="text-[12.5px] text-muted-foreground" data-jam-private-left={left}>{t('jamFork.privateLeft', { count: left })}</p>)}
      <div ref={end} />
    </div>
  );
}
