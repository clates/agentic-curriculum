/**
 * Helpers for the login project (e2e/auth/**): its own backend and database, started with
 * AUTH_REQUIRED=1 (see playwright.config.ts).
 *
 * Every test gets its own account and its own client address, so lockout state never leaks between
 * tests running in parallel. The address travels the same way a real visitor's does: as
 * X-Forwarded-For into the Next proxy, which forwards it to the backend.
 */
import { execFileSync } from 'child_process';
import { existsSync, readFileSync } from 'fs';
import { resolve } from 'path';
import type { BrowserContext, Page } from '@playwright/test';
import { test as base, expect } from './test';
import { uniqueId } from './parent';

const BACKEND_PORT = Number(process.env.E2E_AUTH_BACKEND_PORT ?? 8184);
const DB_FILE = process.env.E2E_AUTH_DB_FILE ?? `/tmp/playwright-auth-${BACKEND_PORT}.db`;
const OUTBOX = process.env.E2E_AUTH_OUTBOX ?? `/tmp/e2e-outbox-${BACKEND_PORT}.jsonl`;
const ROOT = resolve(__dirname, '../../..');

export const PASSWORD = 'correct horse battery';
export const COOKIE = 'curriculum_session';

export interface Account {
  username: string;
  password: string;
}

/** Make a family of its own (accounts made with the command line tool share one by default). */
function createFamily(): string {
  const out = execFileSync(
    `${ROOT}/venv/bin/python`,
    [
      '-c',
      'from auth import store; c = store.connect(); print(store.create_family(c, "E2E")); c.commit()',
    ],
    {
      cwd: `${ROOT}/src`,
      env: { ...process.env, PYTHONPATH: `${ROOT}/src`, CURRICULUM_DB_PATH: DB_FILE },
      encoding: 'utf8',
    }
  );
  return out.trim();
}

/**
 * Make an account the way the owner does on the server: with the command line tool. Each one gets
 * its own family, so children one test adds never show up in another test.
 */
export function createAccount(prefix = 'parent'): Account {
  const username = uniqueId(prefix).toLowerCase();
  execFileSync(
    `${ROOT}/venv/bin/python`,
    ['-m', 'auth', 'create-user', username, '--family', createFamily()],
    {
      cwd: `${ROOT}/src`,
      env: {
        ...process.env,
        PYTHONPATH: `${ROOT}/src`,
        CURRICULUM_DB_PATH: DB_FILE,
        AUTH_NEW_PASSWORD: PASSWORD,
      },
      stdio: 'pipe',
    }
  );
  return { username, password: PASSWORD };
}

/** Give an account a permission the way the owner does: `python -m auth grant`. */
export function grant(username: string, permission = 'admin') {
  execFileSync(`${ROOT}/venv/bin/python`, ['-m', 'auth', 'grant', username, permission], {
    cwd: `${ROOT}/src`,
    env: { ...process.env, PYTHONPATH: `${ROOT}/src`, CURRICULUM_DB_PATH: DB_FILE },
    stdio: 'pipe',
  });
}

/** Make a one-time invite code the way the owner does: `python -m auth invite`. */
export function createInvite(): string {
  const out = execFileSync(`${ROOT}/venv/bin/python`, ['-m', 'auth', 'invite'], {
    cwd: `${ROOT}/src`,
    env: { ...process.env, PYTHONPATH: `${ROOT}/src`, CURRICULUM_DB_PATH: DB_FILE },
    encoding: 'utf8',
  });
  return out.trim().split(/\s+/).pop()!;
}

export function mailTo(email: string): { body: string }[] {
  if (!existsSync(OUTBOX)) return [];
  return readFileSync(OUTBOX, 'utf8')
    .split('\n')
    .filter(Boolean)
    .map((line) => JSON.parse(line))
    .filter((m) => m.to.includes(email));
}

/** How many messages the backend has "sent" to this address (it writes them to the outbox). */
export const mailCount = (email: string) => mailTo(email).length;

/** The 6-digit code in the newest message to this address; waits for it (mail goes out after the reply). */
export async function latestCode(email: string): Promise<string> {
  let code = '';
  await expect
    .poll(
      () =>
        (code =
          mailTo(email)
            .at(-1)
            ?.body.match(/\b\d{6}\b/)?.[0] ?? ''),
      {
        message: `a code mailed to ${email}`,
      }
    )
    .not.toBe('');
  return code;
}

/** A made-up client address, unique to one test. */
export function uniqueIp(): string {
  const r = () => Math.floor(Math.random() * 254) + 1;
  return `10.${r()}.${r()}.${r()}`;
}

export const test = base.extend<{ account: Account; clientIp: string }>({
  clientIp: [
    async ({ context }, use) => {
      const ip = uniqueIp();
      await context.setExtraHTTPHeaders({ 'x-forwarded-for': ip });
      await use(ip);
    },
    { auto: true },
  ],
  account: async ({}, provide) => {
    await provide(createAccount());
  },
});

export { expect };

const FRONTEND = `http://localhost:${process.env.E2E_AUTH_FRONTEND_PORT ?? 3003}`;

/** Give an account its first child, through the API, signed in as that account. */
async function addFirstChild(account: Account, ip: string) {
  const headers = { 'content-type': 'application/json', 'x-forwarded-for': ip };
  const login = await fetch(`${FRONTEND}/api/auth/login`, {
    method: 'POST',
    headers,
    body: JSON.stringify(account),
  });
  const cookie = login.headers
    .getSetCookie()
    .map((c) => c.split(';')[0])
    .join('; ');
  const res = await fetch(`${FRONTEND}/api/children`, {
    method: 'POST',
    headers: { ...headers, cookie },
    body: JSON.stringify({ name: 'Sam', interests: [], math_grade: 1, la_grade: 1, notes: '' }),
  });
  expect(res.status).toBe(201);
}

/**
 * Like `test`, but the account already has a child. A family with none is sent to /welcome, so
 * specs that need the parent shell (This week, the Admin link) use this one.
 */
export const familyTest = test.extend({
  account: async ({ account, clientIp }, provide) => {
    await addFirstChild(account, clientIp);
    await provide(account);
  },
});

/** Type the credentials and press Sign in. */
export async function signIn(page: Page, who: { username: string; password: string }) {
  await page.getByLabel('Email or username').fill(who.username);
  await page.getByLabel('Password', { exact: true }).fill(who.password);
  await page.getByRole('button', { name: 'Sign in' }).click();
}

export async function sessionCookie(context: BrowserContext) {
  return (await context.cookies()).find((c) => c.name === COOKIE);
}

/** A separate parent with an archived packet and a completed check-in. */
export async function familyWithFeedback() {
  const parent = createAccount();
  await addFirstChild(parent, uniqueIp());
  execFileSync(
    `${ROOT}/venv/bin/python`,
    [
      '-c',
      `
import sys
from auth import store
from week_store import save_week
from packet_store import save_packet_feedback
from tests.authoring_fixtures import good_week

family, student = store.connect().execute(
    "SELECT family_id, student_id FROM app_user JOIN student_profiles USING (family_id) WHERE username=?",
    (sys.argv[1],),
).fetchone()
packet = "archive_" + student
save_week(student, packet, good_week(), grade_level=2, week_of="2025-01-06", family_id=family)
save_packet_feedback(student, packet, None, 0, quick_rating="mixed", family_id=family)
`,
      parent.username,
    ],
    {
      cwd: ROOT,
      env: { ...process.env, PYTHONPATH: `${ROOT}/src`, CURRICULUM_DB_PATH: DB_FILE },
    }
  );
  return parent;
}
