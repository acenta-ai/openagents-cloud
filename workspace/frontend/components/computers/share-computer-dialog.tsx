'use client';

/**
 * Share one of your computers with people of this workspace. There is one level:
 * a person it is shared with, and their agents, can open and operate it.
 */

import { useEffect, useState } from 'react';
import { toast } from 'sonner';
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/responsive-dialog';
import { Spinner } from '@/components/ui/spinner';
import { useT } from '@/lib/i18n';
import { getComputerShares, setComputerShares, type ComputerPerson } from '@/lib/computers-api';

/** The people to list: workspace people first, then anyone already on the list who has left the workspace. */
export function shareCandidates(people: ComputerPerson[], sharedWith: ComputerPerson[]): ComputerPerson[] {
  const known = new Set(people.map((p) => p.email));
  return [...people, ...sharedWith.filter((p) => !known.has(p.email))];
}

export function ShareComputerDialog({ open, onOpenChange, workspaceId, idToken, computerId, computerName, onSaved }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  workspaceId: string;
  idToken: string;
  computerId: string;
  computerName: string;
  onSaved: () => void;
}) {
  const t = useT();
  const [people, setPeople] = useState<ComputerPerson[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    let live = true;
    setPeople(null); setError(''); setBusy(false);
    getComputerShares(workspaceId, idToken, computerId).then((got) => {
      if (!live) return;
      setPeople(shareCandidates(got.people, got.sharedWith));
      setPicked(new Set(got.sharedWith.map((p) => p.email)));
    }).catch((e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [open, workspaceId, idToken, computerId]);

  const toggle = (email: string, on: boolean) => setPicked((prev) => {
    const next = new Set(prev);
    if (on) next.add(email); else next.delete(email);
    return next;
  });

  const save = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await setComputerShares(workspaceId, idToken, computerId, [...picked]);
      toast.success(picked.size ? t('computers.shareSaved', { count: picked.size }) : t('computers.shareStopped'));
      onSaved();
      onOpenChange(false);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('computers.shareFailed'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="text-lg">{t('computers.shareTitle', { name: computerName })}</DialogTitle>
          <DialogDescription className="text-sm leading-relaxed">{t('computers.shareDescription')}</DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-1">
          {error ? (
            <p role="alert" className="text-sm text-destructive">{error}</p>
          ) : people === null ? (
            <div className="flex justify-center py-6"><Spinner /></div>
          ) : people.length === 0 ? (
            <p className="py-4 text-sm text-muted-foreground">{t('computers.shareNobody')}</p>
          ) : (
            <ul className="-mx-2 flex max-h-72 flex-col overflow-y-auto">
              {people.map((p) => (
                <li key={p.email}>
                  <label className="flex cursor-pointer items-center gap-3 rounded-md px-2 py-2 hover:bg-accent">
                    <Avatar className="size-8">
                      {p.avatarUrl && <AvatarImage src={p.avatarUrl} alt="" />}
                      <AvatarFallback>{p.name.slice(0, 1).toUpperCase()}</AvatarFallback>
                    </Avatar>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{p.name}</span>
                      <span className="block truncate text-xs text-muted-foreground">{p.email}</span>
                    </span>
                    <Checkbox checked={picked.has(p.email)} onCheckedChange={(on) => toggle(p.email, on === true)}
                      aria-label={t('computers.shareWith', { name: p.name })} />
                  </label>
                </li>
              ))}
            </ul>
          )}
        </DialogBody>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>{t('common.cancel')}</Button>
          <Button onClick={save} disabled={busy || people === null || !!error}>
            {busy && <Spinner />} {t('common.save')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
