import type { Metadata } from 'next';
import { Navigation } from '@/components/Navigation';
import { ParentShell } from '@/components/parent/ParentShell';
import { loginRequired } from '@/lib/auth';

export const metadata: Metadata = { title: 'Progress Map' };

// Decided per request: the login setting is read when the page is asked for, not at build time.
export const dynamic = 'force-dynamic';

/**
 * With login on, the other older screens lead to the parent screens, so the map sits in the parent
 * shell. With login off it keeps the older menu, which reaches all four older screens.
 */
export default function ProgressLayout({ children }: { children: React.ReactNode }) {
  if (loginRequired()) return <ParentShell>{children}</ParentShell>;
  return (
    <div className="bg-background min-h-screen">
      <Navigation />
      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">{children}</main>
    </div>
  );
}
