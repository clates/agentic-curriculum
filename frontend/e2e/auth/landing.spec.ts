/**
 * The front page for a visitor without a session, asking for an invite, and the /signup page.
 * Runs in the login project (AUTH_REQUIRED=1, SIGNUP_MODE unset, so invite-only). The backend
 * writes mail to the outbox file the tests read.
 */
import {
  test,
  familyTest,
  expect,
  PASSWORD,
  grant,
  latestCode,
  mailTo,
  signIn,
  uniqueIp,
} from '../fixtures/auth';
import { expectNoViolations, expectNoBannedWords, uniqueId } from '../fixtures/parent';
import { expectNoHorizontalScroll } from '../fixtures/e2e-hardening';

/** The invite code (10 characters, no 0 O 1 I L U) in the newest mail to this address. */
async function latestInvite(email: string): Promise<string> {
  let code = '';
  await expect
    .poll(
      () =>
        (code =
          mailTo(email)
            .at(-1)
            ?.body.match(/\b[A-HJKMNP-TV-Z2-9]{10}\b/)?.[0] ?? '')
    )
    .not.toBe('');
  return code;
}

const newEmail = () => `${uniqueId('ask')}@example.com`.toLowerCase();

test.describe('The front page', () => {
  test('a visitor sees what it is, in plain words, without signing in, at 360px too', async ({
    page,
  }) => {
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
    await page.setViewportSize({ width: 360, height: 740 });
    await expectNoHorizontalScroll(page, 'front page');
  });

  test('the sample week opens without a sign-in', async ({ page, request }) => {
    await page.goto('/');
    const href = await page.getByRole('link', { name: /The child.s pages/ }).getAttribute('href');
    const res = await request.get(href!);
    expect(res.status()).toBe(200);
    expect(await res.text()).not.toContain('window.print()');
  });

  test('the privacy and terms links open placeholders that say not yet implemented', async ({
    page,
  }) => {
    for (const [link, heading] of [
      ['Privacy policy', 'Privacy policy'],
      ['Terms', 'Terms of use'],
    ]) {
      await page.goto('/');
      await page.getByRole('contentinfo').getByRole('link', { name: link }).click();
      await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
      await expect(page.getByRole('note')).toContainText('Not yet implemented.');
    }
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
        extraHTTPHeaders: { 'x-forwarded-for': uniqueIp() },
      });
      const visitor = await family.newPage();
      await visitor.goto('/');
      await visitor.getByLabel('Email').fill(email);
      await visitor.getByRole('checkbox', { name: 'Grade 1' }).check({ force: true });
      await visitor.getByRole('button', { name: 'Ask for an invite' }).click();
      await expect(visitor.getByRole('status')).toContainText(email);
      await expectNoViolations(visitor);

      // The admin sends it.
      grant(account.username, 'admin');
      await page.goto('/login');
      await signIn(page, account);
      await expect(page).toHaveURL(/\/week$/);
      await page.goto('/admin');
      await expect(page.getByText(/^\d+ famil(y|ies) waiting$/)).toBeVisible();
      const row = page
        .getByTestId('invite-requests')
        .getByRole('listitem')
        .filter({ hasText: email });
      const send = row.getByRole('button', { name: 'Send an invite' });
      // An email that already has an account gets a plain line (stubbed: the backend's 409).
      await page.route(
        '**/admin-api/invite-requests/*/invite',
        (route) => route.fulfill({ status: 409, json: { detail: 'has_account' } }),
        { times: 1 }
      );
      await send.click();
      await expect(
        page.getByText('That email already has an account, so no invite was sent.')
      ).toBeVisible();
      await send.click();
      await expect(page.getByText(`Invite sent to ${email}.`)).toBeVisible();
      // The list has refreshed: the row now offers a new invite (axe runs on the settled card).
      await expect(row.getByRole('button', { name: 'Send a new invite' })).toBeEnabled();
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
      // Invite-only: a blank code is asked for, not called wrong.
      await visitor.getByRole('button', { name: 'Create account' }).click();
      await expect(
        visitor.getByText('Enter the invite code from your invite email.')
      ).toBeVisible();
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
