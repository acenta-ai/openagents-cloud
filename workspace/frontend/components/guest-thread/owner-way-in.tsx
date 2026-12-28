'use client';

import { useEffect, useState } from 'react';
import { ArrowRight, KeyRound, X } from 'lucide-react';
import { Alert, AlertAction, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { fetchOwnedJamSlug } from '@/lib/jam-api';
import { ownerPageHref } from '@/lib/jam-host';
import { useT } from '@/lib/i18n';

/**
 * A jam's owner on the link everyone gets. That link opens the visitor page for whoever follows
 * it, the owner included, and the owner page is at another address: people who made a jam kept
 * landing here and could not find their own side. Signed in, the owner is told so and shown the
 * way; signed out, a quiet entry in the header signs them in and takes them there.
 */

const INTENT_PREFIX = 'oa-jam-owner-intent:';

/** The person said "this is my jam" and left to sign in. */
export function rememberOwnerIntent(token: string): void {
  try { sessionStorage.setItem(INTENT_PREFIX + token, '1'); } catch { /* private mode */ }
}

/** Did they leave to sign in as the owner? Reading clears it. */
export function takeOwnerIntent(token: string): boolean {
  try {
    const flagged = !!sessionStorage.getItem(INTENT_PREFIX + token);
    if (flagged) sessionStorage.removeItem(INTENT_PREFIX + token);
    return flagged;
  } catch {
    return false;
  }
}

export type OwnerWayIn =
  /** Not known yet, or nobody is signed in. */
  | { kind: 'unknown' }
  /** The signed-in person owns this jam: where their page is. */
  | { kind: 'owner'; href: string }
  /** Signed in, and the jam is someone else's. `asked`: they came back from signing in as its owner. */
  | { kind: 'visitor'; asked: boolean };

/**
 * Whether the signed-in person owns the jam behind this link. Someone who signed in from the
 * header's "Your jam?" entry is taken straight to the owner page (`go`, the browser by default).
 */
export function useOwnerWayIn(token: string, idToken: string | null, enabled: boolean, go: (href: string) => void = (href) => { window.location.assign(href); }): OwnerWayIn {
  const [state, setState] = useState<OwnerWayIn>({ kind: 'unknown' });
  useEffect(() => {
    if (!enabled || !idToken) { setState({ kind: 'unknown' }); return; }
    let live = true;
    fetchOwnedJamSlug(token, idToken).then((slug) => {
      if (!live) return;
      const asked = takeOwnerIntent(token);
      if (!slug) { setState({ kind: 'visitor', asked }); return; }
      const href = ownerPageHref(slug);
      setState({ kind: 'owner', href });
      if (asked) go(href);
    }).catch(() => { /* the page stays as a visitor sees it */ });
    return () => { live = false; };
    // `go` is the caller's to keep stable; the answer depends on who is signed in.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, idToken, enabled]);
  return state;
}

/** Across the top of the visitor page, for its owner: this is what visitors see, and the way to the owner page. */
export function OwnerWayInStrip({ way, onDismiss }: { way: OwnerWayIn; onDismiss?: () => void }) {
  const t = useT();
  if (way.kind === 'owner') {
    return (
      <Alert role="status" className="flex items-center rounded-none border-x-0 border-t-0 bg-primary/5 px-3 py-2 sm:px-4" data-jam-owner-way-in="">
        <AlertDescription className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1.5 text-[13px] text-foreground">
          <span className="min-w-0"><span className="font-medium">{t('jamOwnerWayIn.yours')}</span>{' '}<span className="text-muted-foreground">{t('jamOwnerWayIn.visitorView')}</span></span>
          <Button asChild size="xs" data-jam-owner-way-in-open="">
            <a href={way.href}>{t('jamOwnerWayIn.open')}<ArrowRight /></a>
          </Button>
        </AlertDescription>
      </Alert>
    );
  }
  if (way.kind === 'visitor' && way.asked) {
    return (
      <Alert role="status" className="flex items-center rounded-none border-x-0 border-t-0 bg-muted/40 px-3 py-2 sm:px-4" data-jam-owner-way-in-other="">
        <AlertDescription className="min-w-0 flex-1 pr-6 text-[13px] text-foreground/80">{t('jamOwnerWayIn.notYours')}</AlertDescription>
        {onDismiss && (
          <AlertAction>
            <Button variant="ghost" size="icon-xs" onClick={onDismiss} aria-label={t('jamOwnerWayIn.dismiss')}><X /></Button>
          </AlertAction>
        )}
      </Alert>
    );
  }
  return null;
}

/** In the header, for someone who is not signed in: "Your jam? Sign in". */
export function OwnerSignInEntry({ token, onSignIn }: { token: string; onSignIn: () => void }) {
  const t = useT();
  return (
    <Button variant="ghost" size="sm" className="h-8 shrink-0 gap-1.5 px-2 text-[13px] text-muted-foreground hover:text-foreground" title={t('jamOwnerWayIn.signInHint')}
      onClick={() => { rememberOwnerIntent(token); onSignIn(); }} data-jam-owner-sign-in="">
      <KeyRound className="size-3.5" />
      <span className="hidden sm:inline">{t('jamOwnerWayIn.signIn')}</span>
      <span className="sm:hidden">{t('jamOwnerWayIn.signInShort')}</span>
    </Button>
  );
}
