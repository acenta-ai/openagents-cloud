'use client';
/* For the owner of a published jam: what visitors asked the agent on the page, and its answers
   (lib/jam-ask). Each visitor sees only their own exchange; the owner sees them all, unnamed. */
import { useCallback, useEffect, useState } from 'react';
import { MessageCircleQuestionMark } from 'lucide-react';
import { MarkdownContent } from '@/components/chat/markdown-content';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { fetchVisitorQuestions, type VisitorQuestions } from '@/lib/jam-ask';
import type { JamCredentials } from '@/lib/jam-api';
import { useFormatters, useT } from '@/lib/i18n';

const REFRESH_MS = 60_000;
const SEEN = 'oa-jam-questions-seen:';

function seenCount(slug: string): number {
  try { return Number(window.localStorage.getItem(SEEN + slug)) || 0; } catch { return 0; }
}

export interface VisitorQuestionsState { data: VisitorQuestions | null; failed: boolean; fresh: number; open: boolean; setOpen: (open: boolean) => void }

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
  const setOpen = useCallback((next: boolean) => {
    setOpenState(next);
    if (!next) return;
    void load().then((now) => {
      const count = now?.total ?? total;
      setSeen(count);
      try { window.localStorage.setItem(SEEN + creds.slug, String(count)); } catch { /* this visit only */ }
    });
  }, [load, total, creds.slug]);
  return { data, failed, fresh: Math.max(0, total - seen), open, setOpen };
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

export function VisitorQuestionsDialog({ state }: { state: VisitorQuestionsState }) {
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
          {data && data.total > 0 && (
            <p className="text-[13px] font-medium text-foreground" data-jam-visitor-questions-total={data.total}>
              {t('jamFork.visitorQuestionsCount', { count: data.total })} {t('jamFork.visitorQuestionsFrom', { count: data.visitors })}
            </p>
          )}
          {!data && state.failed && <p className="text-[13px] text-destructive" role="alert">{t('jamFork.visitorQuestionsFailed')}</p>}
          {data && data.total === 0 && <p className="rounded-lg border border-dashed px-4 py-6 text-center text-[13.5px] text-muted-foreground">{t('jamFork.visitorQuestionsNone')}</p>}
          {data?.questions.map((q) => (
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
        </DialogBody>
      </DialogContent>
    </Dialog>
  );
}
