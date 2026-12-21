'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';
import { apiClient } from '@/lib/api';
import { copy } from '@/lib/copy';
import { field, linkClass, primaryButton } from '@/components/parent/classes';
import { problemFor } from '@/components/parent/SignUp';

/** The longest note on why they'd like to try homeschooling: the server's REASON_MAX. */
const REASON_MAX = 500;

const t = copy.inviteRequest;
const GRADES = ['K', '1', '2', '3', '4', '5', '6', '7', '8'] as const;

/** Email, a short note on why they'd like to try homeschooling, and, if they like, the grades they
 * teach. Nothing about a child. */
export function InviteRequestForm() {
  const [email, setEmail] = useState('');
  const [reason, setReason] = useState('');
  const [grades, setGrades] = useState<string[]>([]);
  const [website, setWebsite] = useState(''); // hidden: people leave it empty, bots fill it
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState('');
  const [sentTo, setSentTo] = useState<string | null>(null);

  function toggle(grade: string) {
    setGrades((g) => (g.includes(grade) ? g.filter((x) => x !== grade) : [...g, grade]));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (sending) return;
    const why = reason.trim();
    if (!why) {
      setProblem(t.needReason);
      return;
    }
    setSending(true);
    setProblem('');
    const address = email.trim();
    try {
      await apiClient.post('/auth/request-invite', {
        email: address,
        reason: why,
        grades,
        website,
      });
      setSentTo(address);
    } catch (error) {
      setProblem(
        problemFor(error, (d) => (typeof d === 'string' ? d : t.couldNotReach), t.couldNotReach)
      );
    }
    setSending(false);
  }

  if (sentTo)
    return (
      <div role="status" className="mt-4">
        <p className="text-foreground text-lg font-semibold">{t.doneTitle}</p>
        <p className="mt-1 text-neutral-700">{t.doneBody(sentTo)}</p>
      </div>
    );

  return (
    <>
      <p className="mt-4 text-neutral-700">{t.body}</p>
      <form onSubmit={submit} className="mt-6 space-y-5" noValidate>
        <div>
          <label htmlFor="invite-email" className="text-foreground block font-medium">
            {t.email}
          </label>
          <input
            id="invite-email"
            type="email"
            name="email"
            autoComplete="email"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            aria-describedby={problem ? 'invite-problem' : undefined}
            className={`${field} max-w-md`}
          />
        </div>
        <div>
          <label htmlFor="invite-reason" className="text-foreground block font-medium">
            {t.reason}
          </label>
          <p id="invite-reason-hint" className="text-sm text-neutral-700">
            {t.reasonHint}
          </p>
          <textarea
            id="invite-reason"
            name="reason"
            rows={3}
            required
            maxLength={REASON_MAX}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            aria-describedby={problem ? 'invite-reason-hint invite-problem' : 'invite-reason-hint'}
            className={`${field} max-w-xl`}
          />
        </div>
        <fieldset>
          <legend className="text-foreground font-medium">{t.grades}</legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {GRADES.map((grade) => {
              const on = grades.includes(grade);
              return (
                <label
                  key={grade}
                  className={`flex min-h-11 min-w-11 cursor-pointer items-center justify-center rounded-md border px-3 has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-primary-600 ${
                    on
                      ? 'border-primary-600 bg-primary-50 text-primary-800'
                      : 'border-neutral-400 bg-white text-neutral-800'
                  }`}
                >
                  <input
                    type="checkbox"
                    className="sr-only"
                    checked={on}
                    onChange={() => toggle(grade)}
                  />
                  <span aria-hidden="true">{grade}</span>
                  <span className="sr-only">{t.grade(grade)}</span>
                </label>
              );
            })}
          </div>
        </fieldset>
        <div aria-hidden="true" className="absolute -left-[9999px] h-px w-px overflow-hidden">
          <label htmlFor="invite-website">Website</label>
          <input
            id="invite-website"
            type="text"
            name="website"
            tabIndex={-1}
            autoComplete="off"
            value={website}
            onChange={(e) => setWebsite(e.target.value)}
          />
        </div>
        <div id="invite-problem" role="alert" className="min-h-6 text-neutral-900">
          {problem}
        </div>
        <button
          type="submit"
          disabled={sending || !email.trim()}
          className={`${primaryButton} disabled:cursor-not-allowed disabled:opacity-60`}
        >
          {sending ? t.submitting : t.submit}
        </button>
      </form>
      <p className="mt-4 text-sm text-neutral-700">
        {t.note}{' '}
        <Link href="/privacy" className={linkClass}>
          {copy.landing.readPrivacy}
        </Link>
      </p>
    </>
  );
}
