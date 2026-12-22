import Link from 'next/link';
import type { ReactNode } from 'react';
import { copy } from '@/lib/copy';
import { BrandName } from '@/components/ui/BrandName';
import { linkClass, primaryButton, secondaryButton } from '@/components/parent/classes';
import { InviteRequestForm } from '@/components/landing/InviteRequestForm';

const t = copy.landing;
/** Each sample's pages, printed from its week by scripts/render_sample_weeks.py. */
const sampleFiles = (slug: string) => [
  { href: `/sample-week/${slug}/pages.html`, label: t.samplePages },
  { href: `/sample-week/${slug}/guide.html`, label: t.sampleGuide },
  { href: `/sample-week/${slug}/prep.html`, label: t.samplePrep },
];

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
export function Landing() {
  return (
    <div className="bg-background min-h-screen">
      <header className="mx-auto flex max-w-3xl items-center justify-between px-4 py-4">
        <p className="text-primary-700 text-xl font-semibold">
          <BrandName />
        </p>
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
            <a href="#request" className={primaryButton}>
              {t.askInvite}
            </a>
            <a href="#sample" className={secondaryButton}>
              {t.seeSample}
            </a>
          </div>
          <p className="mt-3 text-neutral-700">{t.smallGroup}</p>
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
                  {'time' in step ? <p className="mt-2 text-neutral-700">{step.time}</p> : null}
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
            <ul className="mt-4 divide-y divide-neutral-200">
              {t.samples.map((sample) => (
                <li key={sample.slug} className="py-3">
                  <h4 id={`sample-${sample.slug}`} className="text-foreground font-semibold">
                    {sample.title}
                  </h4>
                  <p className="text-neutral-700">{sample.subjects}</p>
                  <ul aria-labelledby={`sample-${sample.slug}`} className="mt-1">
                    {sampleFiles(sample.slug).map((file) => (
                      <li key={file.href}>
                        <a href={file.href} className={linkClass}>
                          {file.label}
                        </a>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          </div>
        </Section>

        <Section title={t.progressTitle} id="progress">
          <p className="mt-4 text-neutral-700">{t.progressBody}</p>
        </Section>

        <Section title={t.founderTitle} id="founder">
          <p className="mt-4 max-w-2xl text-neutral-700">{t.founderNote}</p>
          <p className="text-foreground mt-3 font-semibold">{t.founderName}</p>
        </Section>

        <Section title={t.keepTitle} id="keep">
          <ul className="mt-4 list-disc space-y-2 pl-5 text-neutral-700">
            {t.keep.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </Section>

        <Section title={copy.inviteRequest.title} id="request">
          <p className="mt-4 text-neutral-700">{t.price}</p>
          <InviteRequestForm />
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
          <p className="text-neutral-700">
            {t.contact}{' '}
            <a href={`mailto:${t.contactEmail}`} className={linkClass}>
              {t.contactEmail}
            </a>
          </p>
        </div>
      </footer>
    </div>
  );
}
