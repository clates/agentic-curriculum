import Image from 'next/image';
import Link from 'next/link';
import type { ReactNode } from 'react';
import { copy } from '@/lib/copy';
import sheets from '@/lib/sampleSheets.json';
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

type Sheet = { slug: string; title: string };

/** A picture of one Letter sheet, taken by scripts/shoot_sample_sheets.py from the sample's pages. */
const sheetPicture = ({ slug, title }: Sheet) =>
  `/sample-week/${slug}/sheets/${title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')}.webp`;
const SHEET_SIZE = { width: 1224, height: 1584 };

const sampleTitle = (slug: string) => t.samples.find((s) => s.slug === slug)?.title ?? '';

/** A printed page shown on screen: white paper, a thin edge, letter-shaped. */
const paper = 'block h-auto w-full rounded-sm border border-neutral-300 bg-white';
const sheetLink =
  'group focus-visible:outline-accent-600 rounded-sm focus-visible:outline-3 focus-visible:outline-offset-4';

/** A link inside the footer's small print. */
const quietLink =
  'focus-visible:outline-accent-600 underline focus-visible:outline-2 focus-visible:outline-offset-2';

/** The three sheets beside the headline: two fanned behind, one upright in front. The tilt takes
 * each outer corner 3% past its box; the inset and the page's gutter hold that. */
const fan = [
  { place: 'top-[9%] left-[1.5%] w-[46%] -rotate-6', sizes: '(min-width: 1152px) 277px, 44vw' },
  { place: 'top-[9%] right-[1.5%] w-[46%] rotate-6', sizes: '(min-width: 1152px) 277px, 44vw' },
  { place: 'top-0 left-[23%] w-[54%]', sizes: '(min-width: 1152px) 318px, 50vw' },
];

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
          className={`${wrap} grid gap-10 py-10 sm:py-14 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:items-center`}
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
          <div className="relative mx-auto aspect-[10/7] w-full max-w-xl">
            {sheets.hero.map((sheet, i) => (
              <a
                key={sheet.title}
                href={`/sample-week/${sheet.slug}/pages.html`}
                className={`${sheetLink} absolute focus-visible:z-10 ${fan[i].place}`}
              >
                <Image
                  src={sheetPicture(sheet)}
                  alt={t.sheetAlt(sampleTitle(sheet.slug), sheet.title)}
                  {...SHEET_SIZE}
                  sizes={fan[i].sizes}
                  priority
                  className={`${paper} group-hover:border-primary-500`}
                />
              </a>
            ))}
          </div>
        </div>

        <div className="border-y border-neutral-200 bg-white">
          <Section id="print" title={t.printTitle} className={`${wrap} py-12`}>
            <ul className="mt-6 grid grid-cols-2 gap-x-4 gap-y-8 sm:gap-x-6 lg:grid-cols-4">
              {sheets.row.map((sheet) => (
                <li key={sheet.title}>
                  <a
                    href={`/sample-week/${sheet.slug}/pages.html`}
                    className={`${sheetLink} block`}
                  >
                    <Image
                      src={sheetPicture(sheet)}
                      alt={t.sheetAlt(sampleTitle(sheet.slug), sheet.title)}
                      {...SHEET_SIZE}
                      sizes="(min-width: 1152px) 262px, (min-width: 1024px) 23vw, 46vw"
                      className={`${paper} group-hover:border-primary-500`}
                    />
                    <span className="text-foreground mt-3 block font-semibold">
                      {sampleTitle(sheet.slug)}
                    </span>
                    <span className="block text-neutral-700 group-hover:underline">
                      {sheet.title}
                    </span>
                  </a>
                </li>
              ))}
            </ul>
            <div className="mt-10 grid gap-8 border-t border-neutral-200 pt-10 sm:grid-cols-[14rem_minmax(0,1fr)] sm:items-center sm:gap-10 lg:grid-cols-[18rem_minmax(0,1fr)]">
              <a
                href={`/sample-week/${sheets.guide.slug}/guide.html`}
                className={`${sheetLink} mx-auto block w-full max-w-64 sm:max-w-none`}
              >
                <Image
                  src={sheetPicture(sheets.guide)}
                  alt={t.guideAlt}
                  {...SHEET_SIZE}
                  sizes="(min-width: 1024px) 288px, 256px"
                  className={`${paper} group-hover:border-primary-500`}
                />
              </a>
              <dl className="grid max-w-2xl gap-6">
                {t.printed.map((doc) => (
                  <div key={doc.title}>
                    <dt className="text-foreground text-lg font-semibold">{doc.title}</dt>
                    <dd className="mt-1 text-neutral-700">{doc.body}</dd>
                  </div>
                ))}
              </dl>
            </div>
            <div id="sample" className="mt-10 scroll-mt-4 border-t border-neutral-200 pt-8">
              <h3 className="text-foreground text-xl font-semibold">{t.sampleTitle}</h3>
              <p className="mt-1 max-w-3xl text-neutral-700">{t.sampleBody}</p>
              <ul className="mt-4 divide-y divide-neutral-200">
                {t.samples.map((sample) => (
                  <li
                    key={sample.slug}
                    className="grid gap-x-6 py-3 lg:grid-cols-[16rem_minmax(0,1fr)_auto] lg:items-center"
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
          <p className="basis-full text-sm text-neutral-600">
            {t.pictureCredit.map((part) =>
              'href' in part ? (
                <a key={part.text} href={part.href} className={quietLink}>
                  {part.text}
                </a>
              ) : (
                part.text
              )
            )}
          </p>
        </div>
      </footer>
    </div>
  );
}
