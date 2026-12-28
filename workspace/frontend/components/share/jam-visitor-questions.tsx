'use client';
/* For the owner of a published jam: what visitors asked the agent on the page, and its answers
   (lib/jam-ask). Each visitor sees only their own exchange; the owner sees them all, unnamed. */
import { useCallback, useEffect, useState, useRef } from 'react';
import { MessageCircleQuestionMark, Pencil, Sparkles } from 'lucide-react';
import { MarkdownContent } from '@/components/chat/markdown-content';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Spinner } from '@/components/ui/spinner';
import { GuestThreadError } from '@/lib/guest-thread-api';
import { fetchVisitorQuestions, type VisitorQuestions } from '@/lib/jam-ask';
import { setAskExamples, writeAskExamples, type AskExamples } from '@/lib/jam-fork';
import type { JamCredentials } from '@/lib/jam-api';
import { useFormatters, useT } from '@/lib/i18n';

const REFRESH_MS = 60_000;
const SEEN = 'oa-jam-questions-seen:';

function seenCount(slug: string): number {
  try { return Number(window.localStorage.getItem(SEEN + slug)) || 0; } catch { return 0; }
}

export interface VisitorQuestionsState { data: VisitorQuestions | null; failed: boolean; fresh: number; open: boolean; setOpen: (open: boolean) => void; /** The owner is looking at the list (the Visitors tab): read it again, and nothing in it is new any more. */ markSeen: () => void }

/** `on`: the jam is published. The list is read again every minute, and when the dialog opens. */
export function useVisitorQuestions(creds: JamCredentials, on: boolean): VisitorQuestionsState {
  const [data, setData] = useState<VisitorQuestions | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpenState] = useState(false);
  const [seen, setSeen] = useState(0);
  useEffect(() => { setSeen(seenCount(creds.slug)); }, [creds.slug]);
  const load = useCallback(() => fetchVisitorQuestions(creds).then((next) => { setData(next); setFailed(false); return next; }).catch(() => { setFailed(true); return null; }), [creds]);
  useEffect(() => {
    if (!on) return;
    void load();
    const timer = setInterval(() => { if (document.visibilityState === 'visible') void load(); }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [on, load]);
  const total = data?.total ?? 0;
  const markSeen = useCallback(() => {
    if (!on) return;
    void load().then((now) => {
      const count = now?.total ?? total;
      setSeen(count);
      try { window.localStorage.setItem(SEEN + creds.slug, String(count)); } catch { /* this visit only */ }
    });
  }, [on, load, total, creds.slug]);
  const setOpen = useCallback((next: boolean) => {
    setOpenState(next);
    if (next) markSeen();
  }, [markSeen]);
  // The link in the owner's email (?questions=1) opens the list once the page is ready.
  const asked = useRef(false);
  useEffect(() => {
    if (!on || asked.current || typeof window === 'undefined') return;
    if (new URLSearchParams(window.location.search).get('questions') !== '1') return;
    asked.current = true;
    setOpen(true);
  }, [on, setOpen]);
  return { data, failed, fresh: Math.max(0, total - seen), open, setOpen, markSeen };
}

/** Header button (under More on a narrow page): opens the list, with the count once there is one. */
export function VisitorQuestionsButton({ state }: { state: VisitorQuestionsState }) {
  const t = useT();
  const total = state.data?.total ?? 0;
  return (
    <Button variant="outline" size="sm" onClick={() => state.setOpen(true)} data-jam-visitor-questions-open={total}>
      <MessageCircleQuestionMark data-icon="inline-start" />{t('jamFork.visitorQuestions')}
      {total > 0 && <span className="ml-1 rounded-full bg-violet-600/15 px-1.5 text-[11px] font-semibold text-violet-800 tabular-nums dark:text-violet-200">{total}</span>}
    </Button>
  );
}

/** Above the page while there are questions the owner hasn't looked at. */
export function VisitorQuestionsStrip({ state }: { state: VisitorQuestionsState }) {
  const t = useT();
  if (!state.fresh) return null;
  return (
    <Alert role="status" className="rounded-none border-x-0 border-t-0 border-violet-600/30 bg-violet-600/[0.07] text-[13px]" data-jam-visitor-questions-strip={state.fresh}>
      <MessageCircleQuestionMark className="text-violet-700 dark:text-violet-300" />
      <AlertDescription className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-foreground">
        <span>{t('jamFork.visitorQuestionsStrip', { count: state.fresh })}</span>
        <Button size="xs" variant="outline" className="bg-background" onClick={() => state.setOpen(true)}>{t('jamFork.visitorQuestionsSee')}</Button>
      </AlertDescription>
    </Alert>
  );
}

const MAX_EXAMPLES = 4;

/** The questions a visitor can tap on the published page: written for the jam, and the owner's to replace. */
export function ExampleQuestionsEditor({ creds, examples, onChange }: { creds: JamCredentials; examples: AskExamples; onChange: (next: AskExamples) => void }) {
  const t = useT();
  const [draft, setDraft] = useState<string[] | null>(null);
  const [busy, setBusy] = useState<'save' | 'write' | 'reset' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = (kind: 'save' | 'write' | 'reset', work: () => Promise<AskExamples>) => {
    setBusy(kind); setError(null);
    work().then((next) => { onChange(next); setDraft(null); })
      .catch((e) => setError(e instanceof GuestThreadError && e.message ? e.message : t('jamFork.examplesFailed'))).finally(() => setBusy(null));
  };
  const editing = draft !== null;
  return (
    <section className="rounded-lg border bg-muted/30 px-3.5 py-3" data-jam-examples-editor={examples.custom ? 'custom' : examples.generated.length ? 'written' : 'none'}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <h3 className="min-w-0 flex-1 text-[13.5px] font-semibold text-foreground">{t('jamFork.examplesTitle')}</h3>
        {!editing && <Button size="xs" variant="outline" className="bg-background" disabled={!!busy} onClick={() => setDraft(examples.questions.length ? [...examples.questions] : [''])} data-jam-examples-edit=""><Pencil data-icon="inline-start" />{t('jamFork.examplesEdit')}</Button>}
        {!editing && examples.canWrite && (
          <Button size="xs" variant="outline" className="bg-background" disabled={!!busy} onClick={() => run('write', () => writeAskExamples(creds))} data-jam-examples-write="">
            {busy === 'write' ? <Spinner data-icon="inline-start" /> : <Sparkles data-icon="inline-start" />}{t(busy === 'write' ? 'jamFork.examplesWriting' : 'jamFork.examplesWrite')}
          </Button>
        )}
      </div>
      <p className="mt-0.5 text-[12.5px] text-muted-foreground">
        {t(examples.custom ? 'jamFork.examplesYours' : examples.generated.length ? 'jamFork.examplesWritten' : 'jamFork.examplesNone')}
        {examples.custom && examples.generated.length > 0 && !editing && (
          <>{' '}<button type="button" disabled={!!busy} className="text-violet-700 underline-offset-4 hover:underline dark:text-violet-300" onClick={() => run('reset', () => setAskExamples(creds, []))} data-jam-examples-reset="">{t('jamFork.examplesReset')}</button></>
        )}
      </p>
      {editing ? (
        <div className="mt-2.5 flex flex-col gap-1.5">
          {draft.map((value, at) => (
            <Input key={at} value={value} maxLength={140} placeholder={t('jamFork.examplesPlaceholder')} aria-label={t('jamFork.examplesNumber', { number: at + 1 })} className="bg-background text-[13.5px]" data-jam-examples-input={at}
              onChange={(e) => setDraft((now) => (now ?? []).map((old, i) => (i === at ? e.target.value : old)))} />
          ))}
          <div className="mt-1 flex flex-wrap items-center gap-2">
            {draft.length < MAX_EXAMPLES && <Button size="xs" variant="ghost" onClick={() => setDraft((now) => [...(now ?? []), ''])} data-jam-examples-add="">{t('jamFork.examplesAdd')}</Button>}
            <span className="flex-1" />
            <Button size="xs" variant="ghost" disabled={!!busy} onClick={() => { setDraft(null); setError(null); }}>{t('jamFork.examplesCancel')}</Button>
            <Button size="xs" disabled={!!busy} onClick={() => run('save', () => setAskExamples(creds, draft.map((q) => q.trim()).filter(Boolean)))} data-jam-examples-save="">
              {busy === 'save' && <Spinner data-icon="inline-start" />}{t('jamFork.examplesSave')}
            </Button>
          </div>
        </div>
      ) : examples.questions.length > 0 && (
        <ul className="mt-2.5 flex flex-wrap gap-1.5" data-jam-examples-shown={examples.questions.length}>
          {examples.questions.map((question) => (
            <li key={question} className="rounded-full border border-violet-600/35 bg-violet-600/[0.06] px-3 py-1 text-[13px] text-violet-900 dark:text-violet-100">{question}</li>
          ))}
        </ul>
      )}
      {error && <p className="mt-2 text-[12.5px] text-destructive" role="alert" data-jam-examples-error="">{error}</p>}
    </section>
  );
}

export function VisitorQuestionsDialog({ state, creds, examples, onExamples }: {
  state: VisitorQuestionsState; creds?: JamCredentials; examples?: AskExamples; onExamples?: (next: AskExamples) => void;
}) {
  const t = useT();
  const { formatDateTime } = useFormatters();
  const data = state.data;
  return (
    <Dialog open={state.open} onOpenChange={state.setOpen}>
      <DialogContent className="sm:max-w-2xl" data-jam-visitor-questions="">
        <DialogHeader>
          <DialogTitle>{t('jamFork.visitorQuestions')}</DialogTitle>
          <DialogDescription>{t('jamFork.visitorQuestionsLead')}</DialogDescription>
        </DialogHeader>
        <DialogBody className="flex max-h-[62dvh] flex-col gap-3 overflow-y-auto">
          {creds && examples && onExamples && <ExampleQuestionsEditor creds={creds} examples={examples} onChange={onExamples} />}
          <VisitorQuestionList state={state} />
        </DialogBody>
      </DialogContent>
    </Dialog>
  );
}

/** The questions and the agent's answers, newest first: in the dialog and on the owner page's Visitors tab. */
export function VisitorQuestionList({ state, limit }: { state: VisitorQuestionsState; limit?: number }) {
  const t = useT();
  const { formatDateTime } = useFormatters();
  const data = state.data;
  const shown = limit && data ? data.questions.slice(0, limit) : data?.questions;
  return (
    <>
          {data && data.total > 0 && (
            <p className="text-[13px] font-medium text-foreground" data-jam-visitor-questions-total={data.total}>
              {t('jamFork.visitorQuestionsCount', { count: data.total })} {t('jamFork.visitorQuestionsFrom', { count: data.visitors })}
            </p>
          )}
          {!data && state.failed && <p className="text-[13px] text-destructive" role="alert">{t('jamFork.visitorQuestionsFailed')}</p>}
          {data && data.total === 0 && <p className="rounded-lg border border-dashed px-4 py-6 text-center text-[13.5px] text-muted-foreground">{t('jamFork.visitorQuestionsNone')}</p>}
          {shown?.map((q) => (
            <article key={q.id} className="rounded-lg border bg-card px-3.5 py-3" data-jam-visitor-question={q.id}>
              <p className="flex flex-wrap items-baseline gap-x-2 text-[12px] text-muted-foreground">
                <span className="font-medium text-foreground/80">{t('jamFork.visitorQuestionsVisitor', { id: q.visitor.slice(1) })}</span>
                {q.signedIn && <span>{t('jamFork.visitorQuestionsAccount')}</span>}
                {q.at ? <span>{formatDateTime(q.at)}</span> : null}
              </p>
              <p className="mt-1 text-[14.5px] font-medium whitespace-pre-wrap text-foreground">{q.question}</p>
              <div className="mt-2 border-l-2 border-violet-600/30 pl-3 text-[13.5px] text-foreground/90">
                {q.answer ? <MarkdownContent content={q.answer} agentNames={[]} />
                  : <p className="text-muted-foreground">{t(q.at && Date.now() - q.at < 10 * 60_000 ? 'jamFork.visitorQuestionsWaiting' : 'jamFork.visitorQuestionsNoAnswer')}</p>}
              </div>
            </article>
          ))}
    </>
  );
}
