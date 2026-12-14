import Link from 'next/link';
import { primaryButton } from '@/components/parent/states';

export default function NotFound() {
  return (
    <main className="bg-background flex min-h-screen flex-col items-center justify-center px-4">
      <div className="max-w-md text-center">
        <h1 className="text-foreground mb-2 text-2xl font-semibold">
          We couldn&rsquo;t find that page
        </h1>
        <p className="mb-8 text-neutral-700">The link may be old, or the page may have moved.</p>
        <Link href="/week" className={primaryButton}>
          Go to this week
        </Link>
      </div>
    </main>
  );
}
