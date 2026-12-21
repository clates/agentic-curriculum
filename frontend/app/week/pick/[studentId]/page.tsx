'use client';

import Link from 'next/link';
import { use } from 'react';
import { isAxiosError } from 'axios';
import { copy } from '@/lib/copy';
import { serverMessage, useWeekPlan } from '@/lib/pick';
import { EmptyState, ErrorState, LoadingState, primaryButton } from '@/components/parent/states';
import { PickIdeas } from '@/components/parent/PickIdeas';

export default function PickPage({ params }: { params: Promise<{ studentId: string }> }) {
  const { studentId } = use(params);
  const query = useWeekPlan(studentId);

  if (query.isLoading) return <LoadingState />;
  // While the ideas are being written the plan is checked every few seconds; one failed check
  // leaves the screen up for the next.
  if (query.error && query.data?.status !== 'outlining') {
    const { code } = serverMessage(query.error);
    // A child that is missing or not ours is a plain 404 ("Student not found").
    const notFound = isAxiosError(query.error) && query.error.response?.status === 404;
    if (notFound || code === 'unknown_child' || code === 'no_plan') {
      return (
        <EmptyState
          title={copy.pick.unknownChild}
          body=""
          action={
            <Link href="/week" className={primaryButton}>
              {copy.pick.back}
            </Link>
          }
        />
      );
    }
    return <ErrorState onRetry={() => query.refetch()} />;
  }
  if (!query.data) return <LoadingState />;
  return <PickIdeas plan={query.data} />;
}
