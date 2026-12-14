'use client';

import { isAxiosError } from 'axios';
import { type FormEvent, useState } from 'react';
import { apiClient } from '@/lib/api';
import { copy } from '@/lib/copy';
import { dangerButton, field, linkClass, secondaryButton } from './states';

const t = copy.closeAccount;

/** At the foot of the Children page: say what goes, then the password and a plain yes or keep.
 * The server deletes everything and signs the parent out. */
export function CloseAccount() {
  const [asking, setAsking] = useState(false);
  const [password, setPassword] = useState('');
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState('');
  const [closed, setClosed] = useState(false);

  async function close(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setProblem('');
    try {
      await apiClient.post('/account/delete', { password, confirm: 'delete' });
      setClosed(true);
    } catch (error) {
      const status = isAxiosError(error) ? error.response?.status : undefined;
      setProblem(status === 403 ? t.wrong : status === 429 ? t.wait : t.failed);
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
          <label htmlFor="close-password" className="text-foreground block font-medium">
            {t.password}
          </label>
          <input
            id="close-password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-describedby="close-message"
            className={field}
          />
          <div id="close-message" role="alert" className="min-h-6 text-neutral-900">
            {problem}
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
                setProblem('');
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
