import type { Metadata } from 'next';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { Landing } from '@/components/landing/Landing';
import { SESSION_COOKIE, loginRequired, signupMode } from '@/lib/auth';
import { copy } from '@/lib/copy';

// Decided per request: the login setting, the sign-up mode and the visitor's cookie.
export const dynamic = 'force-dynamic';

export const metadata: Metadata = {
  title: { absolute: copy.landing.metaTitle },
  description: copy.landing.metaDescription,
};

/**
 * The front page. A visitor without a session sees what CurricuLearn is and how to get in. A
 * signed-in family goes straight to This week, and so does everyone on a server without login
 * (one family, self-hosted), as before.
 */
export default async function Home() {
  if (!loginRequired()) redirect('/week');
  if ((await cookies()).get(SESSION_COOKIE)?.value) redirect('/week');
  return <Landing mode={signupMode()} />;
}
