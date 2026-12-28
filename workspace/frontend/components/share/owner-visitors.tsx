'use client';
/* The owner page's Visitors tab: what visitors get when they open the link, and what they did there.
   Owners said they could not tell their own page from the visitor page, nor see what others did. */
import { useEffect, useState } from 'react';
import { Check, Copy, Eye, GitFork, Heart, MessageCircleQuestionMark, Users } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { fetchJamSocial, type JamSocial } from '@/lib/jam-social';
import { useT } from '@/lib/i18n';
import { VisitorQuestionList, type VisitorQuestionsState } from './jam-visitor-questions';

function tokenOf(url: string | null): string | null {
  if (!url) return null;
  try { return new URL(url).pathname.split('/').filter(Boolean).pop() ?? null; } catch { return null; }
}

export function OwnerVisitorsPanel({ url, published, guestCount, questions, onPreview, onPublish, onSeePeople, active }: {
  /** The link visitors open (null: sharing is off). */
  url: string | null;
  published: boolean;
  /** People who joined through the link. */
  guestCount: number | null;
  questions: VisitorQuestionsState;
  onPreview: () => void;
  onPublish?: () => void;
  onSeePeople?: () => void;
  /** The tab is showing: numbers are read then, and the questions count as seen. */
  active?: boolean;
}) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const [social, setSocial] = useState<JamSocial | null>(null);
  const token = tokenOf(url);
  useEffect(() => {
    if (!published || !token) { setSocial(null); return; }
    let live = true;
    fetchJamSocial(token, null).then((next) => { if (live) setSocial(next); }).catch(() => { /* the numbers stay empty */ });
    return () => { live = false; };
  }, [published, token, active]);
  const copy = async () => {
    if (!url) return;
    try { await navigator.clipboard.writeText(url); setCopied(true); window.setTimeout(() => setCopied(false), 1600); } catch { /* the address is on screen */ }
  };
  const asked = questions.data?.total ?? 0;
  const numbers = [
    { key: 'views', icon: Eye, value: social?.views, label: t('jamVisitors.views') },
    { key: 'likes', icon: Heart, value: social?.likes, label: t('jamVisitors.likes') },
    { key: 'forks', icon: GitFork, value: social?.forks, label: t('jamVisitors.forks') },
    { key: 'questions', icon: MessageCircleQuestionMark, value: questions.data ? asked : undefined, label: t('jamVisitors.questions') },
  ];
  return (
    <div className="flex flex-col gap-5" data-owner-visitors="">
      <section className="flex flex-col gap-2.5">
        <h3 className="text-[13.5px] font-semibold text-foreground">{t('jamVisitors.pageTitle')}</h3>
        <p className="text-[12.5px] text-muted-foreground">{t(url ? 'jamVisitors.pageLead' : 'jamVisitors.pageOff')}</p>
        {url && <code className="truncate rounded-md border bg-muted/40 px-2.5 py-1.5 font-mono text-[12.5px] text-foreground" data-owner-visitors-url="">{url.replace(/^https?:\/\//, '')}</code>}
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={onPreview} disabled={!url} data-owner-visitors-preview=""><Eye data-icon="inline-start" />{t('jamVisitors.preview')}</Button>
          <Button size="sm" variant="outline" className="bg-background" onClick={() => void copy()} disabled={!url} data-owner-visitors-copy="">
            {copied ? <Check data-icon="inline-start" /> : <Copy data-icon="inline-start" />}{t(copied ? 'jamVisitors.copied' : 'jamVisitors.copy')}
          </Button>
        </div>
      </section>

      <section className="flex flex-col gap-2.5">
        <h3 className="text-[13.5px] font-semibold text-foreground">{t('jamVisitors.activityTitle')}</h3>
        {published ? (
          <div className="grid grid-cols-4 gap-2" data-owner-visitors-numbers="">
            {numbers.map(({ key, icon: Icon, value, label }) => (
              <div key={key} className="flex flex-col gap-0.5 rounded-lg border bg-card px-2.5 py-2" data-owner-visitors-number={key}>
                <span className="text-[19px] font-semibold tabular-nums text-foreground">{value ?? '–'}</span>
                <span className="flex items-center gap-1 text-[11.5px] text-muted-foreground"><Icon className="size-3" />{label}</span>
              </div>
            ))}
          </div>
        ) : (
          <div className="flex flex-col items-start gap-2 rounded-lg border border-dashed px-3.5 py-3 text-[12.5px] text-muted-foreground" data-owner-visitors-private="">
            <span>{t('jamVisitors.notPublished')}</span>
            {onPublish && <Button size="xs" variant="outline" className="bg-background" onClick={onPublish}>{t('jamVisitors.publish')}</Button>}
          </div>
        )}
        <button type="button" onClick={onSeePeople} className="flex items-center gap-1.5 self-start rounded-sm text-[12.5px] text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring" data-owner-visitors-people="">
          <Users className="size-3.5" />{t('jamVisitors.joined', { count: guestCount ?? 0 })}
        </button>
      </section>

      {published && (
        <section className="flex flex-col gap-2.5">
          <div className="flex items-baseline gap-2">
            <h3 className="min-w-0 flex-1 text-[13.5px] font-semibold text-foreground">{t('jamVisitors.questionsTitle')}</h3>
            {asked > 5 && <button type="button" onClick={() => questions.setOpen(true)} className="text-[12.5px] text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">{t('jamVisitors.seeAll', { count: asked })}</button>}
          </div>
          <p className="text-[12.5px] text-muted-foreground">{t('jamVisitors.questionsLead')}</p>
          <VisitorQuestionList state={questions} limit={5} />
        </section>
      )}
    </div>
  );
}
