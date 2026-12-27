import type { Metadata } from 'next';
import Link from 'next/link';
import { linkClass } from '@/components/parent/classes';
import { copy } from '@/lib/copy';

export const metadata: Metadata = { title: copy.landing.privacy };

export default function PrivacyPage() {
  return (
    <main
      id="main"
      className="bg-background text-foreground mx-auto min-h-screen max-w-3xl px-4 py-10"
    >
      <h1 className="text-3xl font-semibold">{copy.landing.privacy}</h1>
      <p role="note" className="mt-4">
        {copy.traffic.scope}
      </p>
      <h2 className="mt-8 text-2xl font-semibold">{copy.traffic.title}</h2>
      {copy.traffic.paragraphs.map((text) => (
        <p className="mt-4" key={text}>
          {text}
        </p>
      ))}
      <Link href="/" className={`${linkClass} mt-6`}>
        {copy.notYet.home}
      </Link>
    </main>
  );
}
