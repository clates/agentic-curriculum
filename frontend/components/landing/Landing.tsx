import Link from 'next/link';
import type { ReactNode } from 'react';
import { copy } from '@/lib/copy';
import { linkClass, primaryButton, secondaryButton } from '@/components/parent/classes';
import { InviteRequestForm } from '@/components/landing/InviteRequestForm';

const t = copy.landing;
const SAMPLE = {
  pages: '/sample-week/weather-week-pages.html',
  guide: '/sample-week/weather-week-teacher-guide.html',
};

/** A section of the front page: a heading and plain text, set apart by space and one rule. */
function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-heading`}
      className="border-t border-neutral-200 py-10"
    >
      <h2 id={`${id}-heading`} className="text-foreground text-2xl font-semibold">
        {title}
      </h2>
      {children}
    </section>
  );
}

/** The front page for a visitor without a session. Server-rendered; only the form is a client part. */
export function Landing({ mode }: { mode: 'invite' | 'open' }) {
  const invite = mode === 'invite';
  return (
    <div className="bg-background min-h-screen">
      <header className="mx-auto flex max-w-3xl items-center justify-between px-4 py-4">
        <p className="text-primary-700 text-xl font-semibold">{copy.app.name}</p>
        <Link href="/login" className={linkClass}>
          {t.signIn}
        </Link>
      </header>

      <main id="main" className="mx-auto max-w-3xl px-4">
        <div className="py-10">
          <h1 className="text-foreground text-3xl leading-tight font-semibold sm:text-4xl">
            {t.title}
          </h1>
          <p className="mt-4 max-w-2xl text-lg text-neutral-700">{t.lead}</p>
          <div className="mt-6 flex flex-wrap gap-3">
            {invite ? (
              <a href="#request" className={primaryButton}>
                {t.askInvite}
              </a>
            ) : (
              <Link href="/signup" className={primaryButton}>
                {t.createAccount}
              </Link>
            )}
            <a href="#sample" className={secondaryButton}>
              {t.seeSample}
            </a>
          </div>
          {invite ? <p className="mt-3 text-neutral-700">{t.smallGroup}</p> : null}
        </div>

        <Section title={t.howTitle} id="how">
          <ol className="mt-6 space-y-6">
            {t.steps.map((step, i) => (
              <li key={step.title} className="flex gap-4">
                <span
                  aria-hidden="true"
                  className="text-primary-700 w-6 shrink-0 text-xl font-semibold"
                >
                  {i + 1}
                </span>
                <div>
                  <h3 className="text-foreground text-lg font-semibold">{step.title}</h3>
                  <p className="mt-1 text-neutral-700">{step.body}</p>
                </div>
              </li>
            ))}
          </ol>
        </Section>

        <Section title={t.printTitle} id="print">
          <dl className="mt-6 space-y-4">
            {t.printed.map((doc) => (
              <div key={doc.title}>
                <dt className="text-foreground font-semibold">{doc.title}</dt>
                <dd className="text-neutral-700">{doc.body}</dd>
              </div>
            ))}
          </dl>
          <div id="sample" className="mt-8 scroll-mt-4">
            <h3 className="text-foreground text-lg font-semibold">{t.sampleTitle}</h3>
            <p className="mt-1 text-neutral-700">{t.sampleBody}</p>
            <ul className="mt-2">
              <li>
                <a href={SAMPLE.pages} target="_blank" rel="noopener" className={linkClass}>
                  {t.samplePages}
                  <span className="sr-only"> {t.newTab}</span>
                </a>
              </li>
              <li>
                <a href={SAMPLE.guide} target="_blank" rel="noopener" className={linkClass}>
                  {t.sampleGuide}
                  <span className="sr-only"> {t.newTab}</span>
                </a>
              </li>
            </ul>
          </div>
        </Section>

        <Section title={t.progressTitle} id="progress">
          <p className="mt-4 text-neutral-700">{t.progressBody}</p>
        </Section>

        <Section title={t.keepTitle} id="keep">
          <ul className="mt-4 list-disc space-y-2 pl-5 text-neutral-700">
            {t.keep.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <Link href="/privacy" className={`${linkClass} mt-2`}>
            {t.readPrivacy}
          </Link>
        </Section>

        <Section title={invite ? copy.inviteRequest.title : t.openTitle} id="request">
          {invite ? (
            <InviteRequestForm />
          ) : (
            <>
              <p className="mt-4 text-neutral-700">{t.openBody}</p>
              <Link href="/signup" className={`${primaryButton} mt-6`}>
                {t.createAccount}
              </Link>
            </>
          )}
        </Section>
      </main>

      <footer className="border-t border-neutral-200">
        <div className="mx-auto flex max-w-3xl flex-wrap gap-x-6 px-4 py-6">
          <Link href="/privacy" className={linkClass}>
            {t.privacy}
          </Link>
          <Link href="/terms" className={linkClass}>
            {t.terms}
          </Link>
          <Link href="/login" className={linkClass}>
            {t.signIn}
          </Link>
        </div>
      </footer>
    </div>
  );
}
