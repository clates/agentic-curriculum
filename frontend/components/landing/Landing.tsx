import Image from 'next/image';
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

/** Pictures of the Grade 2 Frogs sample: the first page of each day, then the teacher guide.
 * Screenshots of the live pages (480 by 621, letter shape); see that week's README. */
const THUMBS = '/sample-week/grade-2-frogs/thumbs';
const strip = [
  ...['monday', 'tuesday', 'wednesday', 'thursday', 'friday'].map((file, i) => ({
    src: `${THUMBS}/${file}.jpg`,
    label: t.stripDays[i],
  })),
  { src: `${THUMBS}/teacher-guide.jpg`, label: t.stripGuide },
];

/** A printed page shown on screen: white paper, a thin edge, letter-shaped. */
const paper = 'block h-auto rounded-sm border border-neutral-300 bg-white';

/** The page's width, shared by the header, every band and the footer. */
const wrap = 'mx-auto max-w-6xl px-4';

/** A section with its heading, labelled so it reads as a region. */
function Section({
  id,
  title,
  className = '',
  headingClass = 'text-foreground text-2xl font-semibold sm:text-3xl',
  children,
}: {
  id: string;
  title: string;
  className?: string;
  headingClass?: string;
  children: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-heading`} className={`scroll-mt-4 ${className}`}>
      <h2 id={`${id}-heading`} className={headingClass}>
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
      <header className={`${wrap} flex items-center justify-between py-4`}>
        <p className="text-primary-700 text-xl font-semibold">
          <BrandName />
        </p>
        <Link href="/login" className={linkClass}>
          {t.signIn}
        </Link>
      </header>

      <main id="main">
        <div
          className={`${wrap} grid gap-10 py-10 sm:py-14 md:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] md:items-center`}
        >
          <div>
            <h1 className="text-foreground text-3xl leading-tight font-semibold sm:text-5xl">
              {t.title}
            </h1>
            <p className="mt-5 max-w-2xl text-lg text-neutral-700">{t.lead}</p>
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
          <div className="flex max-w-md items-start gap-4">
            <Image
              src={strip[0].src}
              alt={t.heroPagesAlt}
              width={480}
              height={621}
              priority
              className={`${paper} w-[52%] min-w-0`}
            />
            <Image
              src={strip[5].src}
              alt={t.heroGuideAlt}
              width={480}
              height={621}
              priority
              className={`${paper} mt-12 w-[44%] min-w-0`}
            />
          </div>
        </div>

        <div className="border-y border-neutral-200 bg-white">
          <Section id="print" title={t.printTitle} className={`${wrap} py-12`}>
            <p id="strip-week" className="text-foreground mt-5 font-semibold">
              {t.stripWeek}
            </p>
            {/* On a phone the strip scrolls sideways; tabIndex lets a keyboard reach and scroll it. */}
            <div
              role="region"
              aria-labelledby="strip-week"
              tabIndex={0}
              className="focus-visible:outline-accent-600 mt-3 overflow-x-auto pb-2 focus-visible:outline-2 focus-visible:outline-offset-2"
            >
              <ul className="flex gap-4">
                {strip.map((page) => (
                  <li key={page.src} className="w-36 shrink-0 sm:w-40">
                    <Image
                      src={page.src}
                      alt={t.stripAlt(page.label)}
                      width={480}
                      height={621}
                      className={`${paper} w-full`}
                    />
                    <p className="mt-2 text-neutral-700">{page.label}</p>
                  </li>
                ))}
              </ul>
            </div>
            <dl className="mt-8 grid gap-6 sm:grid-cols-3">
              {t.printed.map((doc) => (
                <div key={doc.title}>
                  <dt className="text-foreground text-lg font-semibold">{doc.title}</dt>
                  <dd className="mt-1 text-neutral-700">{doc.body}</dd>
                </div>
              ))}
            </dl>
            <div id="sample" className="mt-10 scroll-mt-4 border-t border-neutral-200 pt-8">
              <h3 className="text-foreground text-xl font-semibold">{t.sampleTitle}</h3>
              <p className="mt-1 max-w-3xl text-neutral-700">{t.sampleBody}</p>
              <ul className="mt-4 divide-y divide-neutral-200">
                {t.samples.map((sample) => (
                  <li
                    key={sample.slug}
                    className="grid gap-x-6 py-3 md:grid-cols-[16rem_minmax(0,1fr)_auto] md:items-center"
                  >
                    <h4 id={`sample-${sample.slug}`} className="text-foreground font-semibold">
                      {sample.title}
                    </h4>
                    <p className="text-neutral-700">{sample.subjects}</p>
                    <ul
                      aria-labelledby={`sample-${sample.slug}`}
                      className="flex flex-wrap gap-x-5"
                    >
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
        </div>

        <Section id="how" title={t.howTitle} className={`${wrap} py-14`}>
          <ol className="mt-8 grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
            {t.steps.map((step, i) => (
              <li key={step.title}>
                <span aria-hidden="true" className="text-primary-500 block text-4xl font-bold">
                  {i + 1}
                </span>
                <h3 className="text-foreground mt-2 text-lg font-semibold">{step.title}</h3>
                <p className="mt-1 text-neutral-700">{step.body}</p>
              </li>
            ))}
          </ol>
          <p className="text-foreground mt-10 max-w-3xl border-t border-neutral-200 pt-6 text-xl">
            {t.dayTime}
          </p>
        </Section>

        <div className="bg-primary-800">
          <Section
            id="founder"
            title={t.founderTitle}
            className="mx-auto max-w-3xl px-4 py-16"
            headingClass="text-primary-200 text-2xl font-semibold"
          >
            <p className="mt-5 text-xl leading-relaxed text-neutral-50">{t.founderNote}</p>
            <p className="mt-4 text-lg font-semibold text-neutral-50">{t.founderName}</p>
          </Section>
        </div>

        <div className={`${wrap} grid gap-12 py-14 md:grid-cols-2`}>
          <div>
            <Section id="keep" title={t.keepTitle}>
              <ul className="mt-4 list-disc space-y-2 pl-5 text-neutral-700">
                {t.keep.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </Section>
            <Section
              id="progress"
              title={t.progressTitle}
              className="mt-10 border-t border-neutral-200 pt-8"
              headingClass="text-foreground text-xl font-semibold"
            >
              <p className="mt-2 text-neutral-700">{t.progressBody}</p>
            </Section>
          </div>
          <Section id="request" title={copy.inviteRequest.title}>
            <p className="mt-4 text-neutral-700">{t.price}</p>
            <InviteRequestForm />
          </Section>
        </div>
      </main>

      <footer className="border-t border-neutral-200">
        <div className={`${wrap} flex flex-wrap gap-x-6 py-6`}>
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
