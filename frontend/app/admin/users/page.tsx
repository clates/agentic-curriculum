'use client';

import Link from 'next/link';
import { useState, type ComponentProps } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AdminOnly } from '@/components/admin/AdminOnly';
import { WeekReviewLoader } from '@/components/loop/LoopConsole';
import { SkillTree } from '@/components/SkillTree';
import { Card } from '@/components/ui/Card';
import { apiClient } from '@/lib/api';
import { useSystemOptions } from '@/lib/hooks';

type Student = { id: string; name: string };
type User = {
  username: string;
  disabled: boolean;
  family: string;
  family_id: string;
  students: Student[];
};
type Week = {
  week_of: string;
  title?: string;
  plan_id?: string;
  status?: string;
  needs_attention?: boolean;
  missing?: boolean;
  packet_id?: string;
  packet_status?: string;
  subject?: string;
  grade_level?: number;
  structured?: number;
  completed_at?: string;
};
type Feedback = {
  version: number;
  completed_at: string;
  quick_rating: string | null;
  quantity_feedback: number | null;
  check_results: Record<string, string> | null;
  checks?: { check_id: string; day: string; prompt: string }[];
  mastery_feedback: Record<string, string> | null;
  derived_mastery: Record<string, string> | null;
};

const link = 'inline-flex min-h-11 items-center text-primary-700 underline font-medium';
const field = 'rounded-md border border-neutral-400 bg-white p-2 min-h-11';
const studentPath = (id: string) => '/loop-admin/students/' + encodeURIComponent(id);

function useAudit<T>(path: string) {
  return useQuery({
    queryKey: ['student-audit', path],
    queryFn: async () => (await apiClient.get<T>(path)).data,
    gcTime: 0,
    retry: false,
  });
}

function ParentFeedback({ path }: { path: string }) {
  const { data, isPending, isError } = useAudit<Feedback | null>(path + '/feedback');
  if (isPending) return <p>Loading feedback…</p>;
  if (isError) return <p role="alert">Could not load parent feedback.</p>;
  if (!data) return <p>No parent feedback submitted.</p>;
  const mastery = data.derived_mastery ?? data.mastery_feedback;
  return (
    <section className="space-y-2 rounded-md bg-neutral-50 p-4">
      <h3 className="font-semibold">Parent feedback</h3>
      <p className="text-sm">
        Submitted {new Date(data.completed_at).toLocaleString()} · Version {data.version}
      </p>
      {data.quick_rating && <p>Quick rating · {data.quick_rating}</p>}
      {data.quantity_feedback != null && <p>Workload · {data.quantity_feedback} (−2 to +2)</p>}
      {Object.entries(data.check_results ?? {}).map(([id, result]) => {
        const check = data.checks?.find((c) => c.check_id === id);
        return (
          <p key={id}>
            <strong>{result.replaceAll('_', ' ')}</strong> ·{' '}
            {check ? check.day + ' · ' + check.prompt : id}
          </p>
        );
      })}
      {mastery && Object.keys(mastery).length > 0 && (
        <details>
          <summary className={link + ' cursor-pointer'}>
            {data.derived_mastery ? 'Derived skill ratings' : 'Skill ratings'}
          </summary>
          {Object.entries(mastery).map(([id, result]) => (
            <p key={id}>
              {id} · {result}
            </p>
          ))}
        </details>
      )}
    </section>
  );
}

function SavedWeek({ week, student }: { week: Week; student: Student }) {
  const [open, setOpen] = useState(false);
  const path =
    studentPath(student.id) + '/weekly-packets/' + encodeURIComponent(week.packet_id ?? '');
  const docs = week.structured ? ['packet', 'guide', 'prep'] : ['packet'];
  return (
    <li className="space-y-3 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold">
            {week.week_of} · {week.title || week.subject || 'Weekly plan'}
          </h3>
          <p className="text-sm text-neutral-700">
            {week.packet_status === 'held'
              ? 'Held'
              : (week.status || week.packet_status)?.replaceAll('_', ' ')}
            {week.grade_level != null && ' · Grade ' + week.grade_level}
            {week.needs_attention && ' · Needs attention'}
            {week.packet_id && (week.completed_at ? ' · Feedback received' : ' · No feedback')}
          </p>
        </div>
        {week.packet_id && (
          <button className={link} aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? 'Close week' : 'Inspect week'}
          </button>
        )}
      </div>
      {week.missing && <p>Saved packet missing.</p>}
      {!week.packet_id && !week.missing && <p>No packet written.</p>}
      {(open || !week.packet_id) && (
        <p className="font-mono text-xs text-neutral-600">
          {[week.plan_id, week.packet_id].filter(Boolean).join(' · ')}
        </p>
      )}
      {open && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-x-5">
            {docs.map((doc, i) => (
              <a
                key={doc}
                className={link}
                href={'/api' + path + '/print?doc=' + doc}
                target="_blank"
                rel="noopener noreferrer"
              >
                Preview {['student packet', 'teacher guide', 'prep sheet'][i]}
              </a>
            ))}
          </div>
          <ParentFeedback path={path} />
          {!!week.structured && week.plan_id && (
            <WeekReviewLoader showDocuments={false} studentId={student.id} planId={week.plan_id} />
          )}
        </div>
      )}
    </li>
  );
}

function History({ student }: { student: Student }) {
  const q = useAudit<Week[]>(studentPath(student.id) + '/history');
  if (q.isPending) return <p>Loading weeks…</p>;
  if (q.isError) return <p role="alert">Could not load weekly history.</p>;
  if (!q.data.length) return <p>No weeks yet.</p>;
  return (
    <ul className="divide-y divide-neutral-200">
      {q.data.map((week) => (
        <SavedWeek key={week.plan_id || week.packet_id} week={week} student={student} />
      ))}
    </ul>
  );
}

function Progress({ student }: { student: Student }) {
  const [subject, setSubject] = useState('English');
  const [full, setFull] = useState(false);
  const options = useSystemOptions();
  const q = useAudit<ComponentProps<typeof SkillTree>>(
    studentPath(student.id) + '/progress-map/' + encodeURIComponent(subject) + '?prune=' + !full
  );
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-4">
        <label>
          Subject{' '}
          <select className={field} value={subject} onChange={(e) => setSubject(e.target.value)}>
            {(options.data?.subjects ?? [subject]).map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label>
          <input type="checkbox" checked={full} onChange={(e) => setFull(e.target.checked)} /> Show
          all skills
        </label>
      </div>
      {options.isError && <p role="alert">Could not load subjects.</p>}
      {q.isPending ? (
        <p>Loading progress…</p>
      ) : q.isError ? (
        <p role="alert">Could not load progress.</p>
      ) : q.data.nodes.length ? (
        <SkillTree key={subject + full} {...q.data} />
      ) : (
        <p>No skills to display for this subject.</p>
      )}
    </div>
  );
}

function Directory() {
  const users = useAudit<User[]>('/loop-admin/users');
  const [filter, setFilter] = useState('');
  const [selected, setSelected] = useState<{ user: User; student: Student } | null>(null);
  const [map, setMap] = useState(false);
  if (users.isPending) return <p>Loading users…</p>;
  if (users.isError)
    return (
      <p role="alert">
        Could not load users.{' '}
        <button className={link} onClick={() => users.refetch()}>
          Try again
        </button>
      </p>
    );
  if (selected)
    return (
      <>
        <button className={link} onClick={() => setSelected(null)}>
          ← All users
        </button>
        <h1 className="text-3xl font-semibold">{selected.student.name}</h1>
        <p>
          {selected.user.username} · {selected.user.family}
        </p>
        <p className="font-mono text-xs">
          {selected.user.family_id} · {selected.student.id}
        </p>
        <div className="my-4 flex flex-wrap gap-2">
          {['Weekly history', 'Progress map'].map((name, i) => (
            <button
              key={name}
              aria-pressed={map === !!i}
              className="rounded-md border border-primary-700 px-4 min-h-11 aria-pressed:bg-primary-700 aria-pressed:text-white"
              onClick={() => setMap(!!i)}
            >
              {name}
            </button>
          ))}
        </div>
        <Card>
          {map ? <Progress student={selected.student} /> : <History student={selected.student} />}
        </Card>
      </>
    );
  const shown = users.data.filter((u) =>
    [u.username, u.family, u.family_id, ...u.students.flatMap((s) => [s.name, s.id])].some((v) =>
      v?.toLowerCase().includes(filter.trim().toLowerCase())
    )
  );
  return (
    <>
      <Link href="/admin" className={link}>
        ← Admin
      </Link>
      <h1 className="text-3xl font-semibold">Users and students</h1>
      <p className="mt-2">
        Select a student to inspect their weeks and progress. This view is read-only.
      </p>
      <label className="my-4 block">
        Search by account, family or student
        <input
          className={field + ' mt-1 block w-full'}
          type="search"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      </label>
      <p role="status" className="mb-2 text-sm">
        {shown.length} of {users.data.length} users
      </p>
      <Card>
        <ul className="divide-y divide-neutral-200">
          {shown.map((user) => (
            <li key={user.username} className="grid gap-2 py-3 sm:grid-cols-2">
              <div>
                <h2 className="font-semibold">
                  {user.username}
                  {user.disabled && ' · Disabled'}
                </h2>
                <p className="text-sm text-neutral-700">{user.family || user.family_id}</p>
              </div>
              <div className="flex flex-wrap items-center gap-x-5">
                {user.students.length
                  ? user.students.map((student) => (
                      <button
                        key={student.id}
                        className={link}
                        onClick={() => {
                          setMap(false);
                          setSelected({ user, student });
                        }}
                      >
                        {student.name}
                      </button>
                    ))
                  : 'No students'}
              </div>
            </li>
          ))}
        </ul>
        {!shown.length && <p>No matching users.</p>}
      </Card>
    </>
  );
}

export default function UsersPage() {
  return (
    <AdminOnly>
      <main id="main" className="mx-auto max-w-5xl px-4 py-8 [overflow-wrap:anywhere]">
        <Directory />
      </main>
    </AdminOnly>
  );
}
