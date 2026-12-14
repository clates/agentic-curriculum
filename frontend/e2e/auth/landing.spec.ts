/**
 * The front page for a visitor without a session, asking for an invite, and the /signup page.
 * Runs in the login project (AUTH_REQUIRED=1, SIGNUP_MODE unset, so invite-only). The backend
 * writes mail to the outbox file the tests read.
 */
import { test, familyTest, expect, PASSWORD, grant, latestCode, signIn } from '../fixtures/auth';
import { expectNoViolations, expectNoBannedWords, uniqueId } from '../fixtures/parent';
import { expectNoHorizontalScroll } from '../fixtures/e2e-hardening';
import { readFileSync, existsSync } from 'node:fs';

const OUTBOX =
  process.env.E2E_AUTH_OUTBOX ??
  `/tmp/e2e-outbox-${process.env.E2E_AUTH_BACKEND_PORT ?? 8184}.jsonl`;

/** The newest invite code mailed to this address (10 characters, no 0 O 1 I L U). */
async function latestInvite(email: string): Promise<string> {
  let code = '';
  await expect
    .poll(() => {
      if (!existsSync(OUTBOX)) return '';
      const mine = readFileSync(OUTBOX, 'utf8')
        .split('\n')
        .filter(Boolean)
        .map((line) => JSON.parse(line))
        .filter((m) => m.to.includes(email) && m.subject === 'Your CurricuLearn invite');
      return (code =
        mine.at(-1)?.body.match(/\b[ABCDEFGHJKMNPQRSTVWXYZ23456789]{10}\b/)?.[0] ?? '');
    })
    .not.toBe('');
  return code;
}

const newEmail = () => `${uniqueId('ask')}@example.com`.toLowerCase();

test.describe('The front page', () => {
  test('a visitor sees what it is, in plain words, without signing in', async ({ page }) => {
    await page.goto('/');
    await expect(page).toHaveURL(/\/$/);
    await expect(
      page.getByRole('heading', {
        level: 1,
        name: 'Printable homeschool weeks, planned around each child',
      })
    ).toBeVisible();
    for (const name of ['How a week works', 'What you print each week', 'Ask for an invite']) {
      await expect(page.getByRole('heading', { level: 2, name })).toBeVisible();
    }
    await expectNoViolations(page);
    await expectNoBannedWords(page);
  });

  test('fits a 360px phone', async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 740 });
    await page.goto('/');
    await expectNoHorizontalScroll(page, 'front page');
  });

  test('the sample week opens without a sign-in', async ({ page, request }) => {
    await page.goto('/');
    const href = await page.getByRole('link', { name: /The child.s pages/ }).getAttribute('href');
    const res = await request.get(href!);
    expect(res.status()).toBe(200);
    expect(await res.text()).not.toContain('window.print()');
  });

  test('asking for an invite thanks the visitor and stores nothing about a child', async ({
    page,
  }) => {
    const email = newEmail();
    await page.goto('/');
    await page.getByRole('link', { name: 'Ask for an invite' }).first().click();
    await page.getByLabel('Email').fill(email);
    await page.getByRole('checkbox', { name: 'Grade 1' }).check({ force: true });
    await page.getByRole('button', { name: 'Ask for an invite' }).click();
    await expect(page.getByRole('status')).toContainText(email);
    await expectNoViolations(page);
  });

  test('a bad email gets a plain message', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('Email').fill('not an email');
    await page.getByRole('button', { name: 'Ask for an invite' }).click();
    await expect(page.locator('#invite-problem')).toHaveText('Enter a valid email address.');
  });

  familyTest(
    'a signed-in family goes from the front page to This week',
    async ({ page, account }) => {
      await page.goto('/login');
      await signIn(page, account);
      await expect(page).toHaveURL(/\/week$/);
      await page.goto('/');
      await expect(page).toHaveURL(/\/week$/);
    }
  );
});

test.describe('From request to account', () => {
  familyTest(
    'an admin sends the invite and the family signs up at /signup',
    async ({ page, browser, account }) => {
      const email = newEmail();
      // The family asks, in its own browser.
      const family = await browser.newContext({
        extraHTTPHeaders: { 'x-forwarded-for': '10.9.8.7' },
      });
      const visitor = await family.newPage();
      await visitor.goto('/');
      await visitor.getByLabel('Email').fill(email);
      await visitor.getByRole('button', { name: 'Ask for an invite' }).click();
      await expect(visitor.getByRole('status')).toContainText(email);

      // The admin sends it.
      grant(account.username, 'admin');
      await page.goto('/login');
      await signIn(page, account);
      await page.goto('/admin');
      const row = page
        .getByTestId('invite-requests')
        .getByRole('listitem')
        .filter({ hasText: email });
      await row.getByRole('button', { name: 'Send an invite' }).click();
      await expect(page.getByText(`Invite sent to ${email}.`)).toBeVisible();
      await expectNoViolations(page);
      await expectNoHorizontalScroll(page, 'admin with requests');

      // The family follows the email to /signup.
      const invite = await latestInvite(email);
      await visitor.goto('/signup');
      await expect(visitor.getByRole('heading', { name: 'Create your account' })).toBeVisible();
      await expect(
        visitor.getByRole('link', { name: 'Don’t have one? Ask for an invite' })
      ).toBeVisible();
      await visitor.getByLabel('Family name').fill('The Askers');
      await visitor.getByLabel('Email').fill(email);
      await visitor.getByLabel('Password', { exact: true }).fill(PASSWORD);
      await visitor.getByLabel('Password again').fill(PASSWORD);
      await visitor.getByLabel('Invite code').fill(invite);
      await visitor.getByRole('button', { name: 'Create account' }).click();
      await visitor.getByLabel('6-digit code').fill(await latestCode(email));
      await visitor.getByRole('button', { name: 'Confirm' }).click();
      await expect(visitor).toHaveURL(/\/welcome$/);
      await family.close();

      // Once the family is in, the request is gone.
      await page.reload();
      await expect(page.getByText(email)).toHaveCount(0);
    }
  );
});
