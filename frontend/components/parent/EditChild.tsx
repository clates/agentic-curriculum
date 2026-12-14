'use client';

import Link from 'next/link';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useQueryClient } from '@tanstack/react-query';
import { studentsApi } from '@/lib/api';
import { copy } from '@/lib/copy';
import { isNotFound } from '@/lib/child';
import { useChild } from '@/lib/childProfile';
import { ChildForm } from './ChildForm';
import {
  BackLink,
  EmptyState,
  ErrorState,
  LoadingState,
  primaryButton,
  secondaryButton,
} from './states';

const dangerButton =
  'inline-flex min-h-11 items-center justify-center rounded-md bg-danger-600 px-6 py-3 font-medium text-white hover:bg-danger-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-danger-600 disabled:cursor-not-allowed disabled:opacity-60';

/** Removing a child is two steps: say what goes with them, then a plain yes or keep. */
function RemoveChild({ studentId, name }: { studentId: string; name: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [failed, setFailed] = useState(false);
  const t = copy.editChild;

  async function remove() {
    if (removing) return;
    setRemoving(true);
    setFailed(false);
    try {
      await studentsApi.deleteStudent(studentId);
      await queryClient.invalidateQueries({ queryKey: ['students'] });
      await queryClient.invalidateQueries({ queryKey: ['this-week'] });
      router.push('/children');
    } catch {
      setFailed(true);
      setRemoving(false);
    }
  }

  return (
    <section aria-labelledby="remove-child" className="mt-10 border-t border-neutral-200 pt-6">
      <h2 id="remove-child" className="text-foreground text-lg font-semibold">
        {t.removeTitle(name)}
      </h2>
      <p className="mt-1 text-neutral-700">{t.removeBody(name)}</p>
      {asking ? (
        <div className="mt-4 flex flex-wrap gap-3">
          <button type="button" onClick={remove} disabled={removing} className={dangerButton}>
            {removing ? t.removing : t.removeConfirm(name)}
          </button>
          <button
            type="button"
            onClick={() => setAsking(false)}
            disabled={removing}
            className={secondaryButton}
          >
            {t.removeKeep(name)}
          </button>
        </div>
      ) : (
        <button type="button" onClick={() => setAsking(true)} className={`${secondaryButton} mt-4`}>
          {t.remove(name)}
        </button>
      )}
      <div role="alert" className="mt-2 min-h-6 text-neutral-900">
        {failed ? t.removeFailed : null}
      </div>
    </section>
  );
}

export function EditChild({ studentId }: { studentId: string }) {
  const child = useChild(studentId);
  if (child.isLoading) return <LoadingState />;
  if (isNotFound(child.error)) {
    return (
      <EmptyState
        title={copy.childPage.unknownChild}
        body=""
        action={
          <Link href="/children" className={primaryButton}>
            {copy.children.title}
          </Link>
        }
      />
    );
  }
  if (child.error || !child.data) return <ErrorState onRetry={() => child.refetch()} />;

  const name = child.data.firstName || copy.childPage.noName;
  return (
    <>
      <BackLink label={copy.children.title} href="/children" />
      <h1 className="text-foreground text-2xl font-semibold">{copy.editChild.title(name)}</h1>
      <p className="mt-2 text-neutral-700">{copy.editChild.intro}</p>
      <ChildForm doneHref="/children" edit={{ studentId, initial: child.data }} />
      <RemoveChild studentId={studentId} name={name} />
    </>
  );
}
