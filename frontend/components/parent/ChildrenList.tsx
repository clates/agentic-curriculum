'use client';

import Link from 'next/link';
import { copy } from '@/lib/copy';
import { MAX_CHILDREN } from '@/lib/childLimits';
import { useChildren } from '@/lib/childProfile';
import { useMe } from '@/lib/useMe';
import { CloseAccount } from './CloseAccount';
import { EmptyState, QueryState, linkClass, primaryButton, secondaryButton } from './states';

const grade = copy.childForm.gradeOption;

/** Every child in the family: a line each, the way into their page and their details. */
export function ChildrenList() {
  const query = useChildren();
  // Closing the account needs a login, and the site owner's own account closes from the command
  // line (python -m auth delete-family), so the section is left out for admins.
  const { data: me } = useMe();
  const canClose = Boolean(me?.auth_required && me.user && !me.permissions.includes('admin'));
  return (
    <>
      <h1 className="text-foreground text-2xl font-semibold">{copy.children.title}</h1>
      <div className="mt-4">
        <QueryState
          isLoading={query.isLoading}
          error={query.error}
          data={query.data}
          isEmpty={(rows) => rows.length === 0}
          onRetry={() => query.refetch()}
          empty={
            <EmptyState
              title={copy.children.emptyTitle}
              body={copy.children.emptyBody}
              action={
                <Link href="/children/new?from=children" className={primaryButton}>
                  {copy.childForm.addButton}
                </Link>
              }
            />
          }
        >
          {(rows) => (
            <>
              <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
                {rows.map((child) => {
                  const name = child.firstName || copy.childPage.noName;
                  return (
                    <li key={child.student_id} className="py-4">
                      <h2 className="text-foreground text-lg font-semibold">{name}</h2>
                      <p className="text-neutral-700">
                        {child.hasGrades
                          ? copy.children.grades(grade(child.math_grade), grade(child.la_grade))
                          : copy.children.noGrades}
                      </p>
                      <div className="mt-1 flex flex-wrap gap-x-6">
                        <Link href={`/children/${child.student_id}`} className={linkClass}>
                          {copy.children.open(name)}
                        </Link>
                        <Link href={`/children/${child.student_id}/edit`} className={linkClass}>
                          {copy.children.edit(name)}
                        </Link>
                      </div>
                    </li>
                  );
                })}
              </ul>
              {rows.length < MAX_CHILDREN ? (
                <Link href="/children/new?from=children" className={`${secondaryButton} mt-6`}>
                  {copy.childForm.addButton}
                </Link>
              ) : (
                <p className="mt-6 text-neutral-700">{copy.childForm.tooMany}</p>
              )}
            </>
          )}
        </QueryState>
      </div>
      {canClose ? <CloseAccount /> : null}
    </>
  );
}
