/**
 * The admin panel and the Admin link: only an account with the admin permission sees them.
 * Runs in the login project (AUTH_REQUIRED=1); accounts are made and granted with the real CLI.
 */
import { familyTest as test, expect, signIn, grant, familyWithFeedback } from '../fixtures/auth';
import { expectNoViolations } from '../fixtures/parent';
import { expectNoHorizontalScroll } from '../fixtures/e2e-hardening';

test.describe('Admin', () => {
  test('a parent without admin sees no Admin link and is sent home from /admin and /loop', async ({
    page,
    account,
  }) => {
    await page.goto('/login');
    await expect(page.getByText('Running build')).toHaveCount(0);
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);
    await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible();
    await expect(page.getByText('Running build')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Admin' })).toHaveCount(0);

    for (const path of ['/admin', '/admin/users', '/loop']) {
      await page.goto(path);
      await expect(page).toHaveURL(/\/week$/); // "/" redirects there
      await expect(page.getByRole('heading', { name: 'Loop console' })).toHaveCount(0);
    }
  });

  test('an admin sees the Admin link, opens the panel and reaches the loop console', async ({
    page,
    account,
  }) => {
    grant(account.username, 'admin');
    await page.goto('/login');
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);
    await page.getByRole('link', { name: 'Admin' }).click();
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByRole('heading', { name: 'Loop console' })).toBeVisible();
    await expect(
      page.getByText('Drive your family\u2019s children through each step of the loop.')
    ).toBeVisible();
    await page.getByRole('link', { name: 'Loop console' }).click();
    await expect(page).toHaveURL(/\/loop$/);
    await expect(page.getByRole('heading', { name: 'Loop console', level: 1 })).toBeVisible();
  });

  test('an admin can find a student and switch between history and progress', async ({
    page,
    account,
  }) => {
    grant(account.username);
    await page.goto('/login');
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);
    await page.goto('/admin');
    await page.getByRole('link', { name: 'Browse users' }).click();
    await page.getByRole('searchbox').fill(account.username);
    await page.getByRole('button', { name: 'Sam', exact: true }).click();
    await expect(page.getByText('No packet written.')).toBeVisible();
    await page.getByRole('button', { name: 'Progress map' }).click();
    await page.getByLabel('Subject').selectOption('Science');
    await expect(page.getByText('No skills to display for this subject.')).toBeVisible();
    await page.getByRole('button', { name: /All users/ }).click();
    await expect(page.getByRole('searchbox')).toHaveValue(account.username);
    await expectNoHorizontalScroll(page);
  });

  test('an admin can inspect another family’s check-in and preview the saved packet', async ({
    page,
    account,
  }) => {
    const parent = await familyWithFeedback();
    grant(account.username);
    await page.goto('/login');
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);
    await page.goto('/admin/users');
    await page.getByRole('searchbox').fill(parent.username);
    await page.getByRole('button', { name: 'Sam', exact: true }).click();
    await page.getByRole('button', { name: 'Inspect week' }).click();
    await expect(page.getByText('Quick rating · mixed')).toBeVisible();
    await expect(page.getByText(/Workload · 0/)).toBeVisible();
    const popup = page.waitForEvent('popup');
    await page.getByRole('link', { name: 'Preview student packet' }).click();
    const preview = await popup;
    await expect(preview).toHaveTitle('Weather Week for Sam');
    await expect(preview.getByText('Monday reading').first()).toBeVisible();
  });

  test('the console API answers 404 to a non-admin', async ({ page, account }) => {
    await page.goto('/login');
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);
    const res = await page.request.get('/api/loop-admin/overview');
    expect(res.status()).toBe(404);
  });

  test('the admin panel is accessible and does not scroll sideways at 360px', async ({
    page,
    account,
  }) => {
    grant(account.username, 'admin');
    await page.goto('/login');
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);
    await page.goto('/admin');
    await expect(page.getByRole('heading', { name: 'Loop console' })).toBeVisible();
    // The build line is the operator's; it shows here only. Wait for it so axe sees it.
    await expect(page.getByText(/^Running build /)).toBeVisible();
    await expectNoViolations(page);
    await page.setViewportSize({ width: 360, height: 800 });
    await expectNoHorizontalScroll(page);
  });

  test('an admin makes an invite code and sees it once', async ({ page, account }) => {
    grant(account.username, 'admin');
    await page.goto('/login');
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);
    await page.goto('/admin');
    await expect(page.getByRole('heading', { name: 'Invite a family' })).toBeVisible();
    await page.getByRole('button', { name: 'Make an invite code' }).click();
    const code = page.getByTestId('invite-result').locator('p').first();
    await expect(code).toHaveText(/^[ABCDEFGHJKMNPQRSTVWXYZ23456789]{10}$/);
    await expect(page.getByText('This code is shown only once. Copy it now.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Copy' })).toBeVisible();
    await page.reload(); // gone for good: the server kept only a hash
    await expect(page.getByTestId('invite-result')).toHaveCount(0);
  });
});
