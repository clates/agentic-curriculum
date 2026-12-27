import type { Metadata } from 'next';
import Link from 'next/link';
import { linkClass } from '@/components/parent/classes';
import { copy } from '@/lib/copy';

const t = copy.privacy;

export const metadata: Metadata = { title: t.title };

export default function PrivacyPage() {
  return (
    <main
      id="main"
      className="bg-background text-foreground mx-auto min-h-screen max-w-3xl px-4 py-10"
    >
      <h1 className="text-3xl font-semibold">{t.title}</h1>
      <p className="mt-4">{t.intro}</p>
      <h2 className="mt-8 text-2xl font-semibold">{t.diagnosticTitle}</h2>
      <p className="mt-4">{t.diagnosticIntro}</p>
      <ul className="mt-4 list-disc space-y-2 pl-5">
        {t.diagnosticItems.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      <p className="mt-4">{t.diagnosticUse}</p>
      <h2 className="mt-8 text-2xl font-semibold">{t.informationTitle}</h2>
      {t.informationParagraphs.map((text) => (
        <p className="mt-4" key={text}>
          {text}
        </p>
      ))}
      <h2 className="mt-8 text-2xl font-semibold">{t.questionsTitle}</h2>
      <p className="mt-4">
        {t.questions}{' '}
        <a href={`mailto:${t.contactEmail}`} className={linkClass}>
          {t.contactEmail}
        </a>
        .
      </p>
      <Link href="/" className={`${linkClass} mt-6`}>
        {copy.notYet.home}
      </Link>
    </main>
  );
}
