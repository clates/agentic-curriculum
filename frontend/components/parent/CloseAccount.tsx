'use client';

import { isAxiosError } from 'axios';
import { type FormEvent, useState } from 'react';
import { apiClient } from '@/lib/api';
import { copy } from '@/lib/copy';
import { linkClass, secondaryButton } from './states';

const dangerButton =
  'inline-flex min-h-11 items-center justify-center rounded-md bg-danger-600 px-6 py-3 font-medium text-white hover:bg-danger-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-danger-600 disabled:cursor-not-allowed disabled:opacity-60';

const field =
  'text-foreground mt-1 min-h-11 w-full rounded-md border border-neutral-400 bg-white px-3 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary-600';

type Problem = 'wrong' | 'wait' | 'failed';

/**
 * Closing the family's account, at the foot of the Children page. Two steps, like removing a
 * child: say what goes, then the password and a plain yes or keep. The server deletes everything
 * and signs the parent out; this then shows one line and the way to the sign-in page.
 */
export function CloseAccount() {
  const t = copy.closeAccount;
  const [asking, setAsking] = useState(false);
  const [password, setPassword] = useState('');
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [closed, setClosed] = useState(false);

  async function close(event: FormEvent) {
    event.preventDefault();
    if (sending || !password) return;
    setSending(true);
    setProblem(null);
    try {
      await apiClient.post('/account/delete', { password, confirm: 'delete' });
      setClosed(true);
    } catch (error) {
      const status = isAxiosError(error) ? error.response?.status : undefined;
      setProblem(status === 403 ? 'wrong' : status === 429 ? 'wait' : 'failed');
      setPassword('');
    }
    setSending(false);
  }

  if (closed) {
    return (
      <section role="status" className="mt-10 border-t border-neutral-200 pt-6">
        <h2 className="text-foreground text-lg font-semibold">{t.doneTitle}</h2>
        <p className="mt-1 text-neutral-700">{t.doneBody}</p>
        <a href="/login" className={linkClass}>
          {t.toSignIn}
        </a>
      </section>
    );
  }

  return (
    <section aria-labelledby="close-account" className="mt-10 border-t border-neutral-200 pt-6">
      <h2 id="close-account" className="text-foreground text-lg font-semibold">
        {t.title}
      </h2>
      <p className="mt-1 text-neutral-700">{t.body}</p>
      {asking ? (
        <form onSubmit={close} className="mt-4 space-y-4">
          <div>
            <label htmlFor="close-password" className="text-foreground block font-medium">
              {t.password}
            </label>
            <input
              id="close-password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-describedby={problem ? 'close-message' : undefined}
              className={field}
            />
          </div>
          <div id="close-message" role="alert" className="min-h-6 text-neutral-900">
            {problem ? t[problem] : null}
          </div>
          <div className="flex flex-wrap gap-3">
            <button type="submit" disabled={sending || !password} className={dangerButton}>
              {sending ? t.closing : t.confirm}
            </button>
            <button
              type="button"
              onClick={() => {
                setAsking(false);
                setPassword('');
                setProblem(null);
              }}
              disabled={sending}
              className={secondaryButton}
            >
              {t.keep}
            </button>
          </div>
        </form>
      ) : (
        <button type="button" onClick={() => setAsking(true)} className={`${secondaryButton} mt-4`}>
          {t.start}
        </button>
      )}
    </section>
  );
}
