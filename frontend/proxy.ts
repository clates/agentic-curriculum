import { NextResponse, type NextRequest } from 'next/server';
import { PUBLIC_PAGES, SESSION_COOKIE, loginRequired } from '@/lib/auth';

/**
 * The older desktop screens that send a family to This week when login is on. The path itself and
 * anything under it (`/plans/abc`) go; the query string is dropped. /students and /progress are
 * not here: they stay reachable (the Children page and the progress map are decided elsewhere).
 */
export const OLD_SCREENS: Record<string, string> = {
  '/dashboard': '/week',
  '/plans': '/week',
};

function parentScreenFor(pathname: string): string | undefined {
  for (const [old, parentScreen] of Object.entries(OLD_SCREENS)) {
    if (pathname === old || pathname.startsWith(`${old}/`)) return parentScreen;
  }
  return undefined;
}

/**
 * Sends a visitor without a session to /login, remembering where they were going. The pages in
 * PUBLIC_PAGES (the front page, sign-in, sign-up) stay open.
 *
 * Only active when AUTH_REQUIRED is on (read here on the server, at request time). It checks that
 * the cookie exists, nothing more: the backend is the one that says whether a session is real, and
 * a refused call from the page sends the person back here. /api/* stays open so the app's own
 * health check and the sign-in call reach the backend, which protects every other route itself.
 */
export function proxy(request: NextRequest) {
  if (!loginRequired()) return NextResponse.next();

  const { pathname, search } = request.nextUrl;
  if (PUBLIC_PAGES.includes(pathname) || pathname.startsWith('/api/')) return NextResponse.next();

  // With login on, families use the parent screens; the older ones stay for a self-hosted server
  // without login (returned above). Someone without a session goes via /week on to /login.
  const parentScreen = parentScreenFor(pathname);
  if (parentScreen) {
    const url = request.nextUrl.clone();
    url.pathname = parentScreen;
    url.search = '';
    return NextResponse.redirect(url);
  }
  if (request.cookies.get(SESSION_COOKIE)?.value) return NextResponse.next();

  const url = request.nextUrl.clone();
  url.pathname = '/login';
  url.search = '';
  if (pathname !== '/') url.searchParams.set('next', pathname + search);
  return NextResponse.redirect(url);
}

export const config = {
  // Everything except Next's own assets and files in public/ (anything with a file extension).
  matcher: ['/((?!_next/static|_next/image|favicon.ico|.*\\.[a-zA-Z0-9]+$).*)'],
};
