import Link from 'next/link';
import { copy } from '@/lib/copy';
import { linkClass } from '@/components/parent/classes';

/** A placeholder for a page the front page links to that hasn't been written yet. */
export function NotYet({ title, notice }: { title: string; notice: string }) {
  return (
    <main id="main" className="bg-background mx-auto min-h-screen max-w-3xl px-4 py-10">
      <h1 className="text-foreground text-3xl font-semibold">{title}</h1>
      <p
        role="note"
        className="border-danger-500 bg-danger-50 text-danger-700 mt-6 rounded-md border-2 p-4 text-lg font-semibold"
      >
        {notice}
      </p>
      <Link href="/" className={`${linkClass} mt-6`}>
        {copy.notYet.home}
      </Link>
    </main>
  );
}
