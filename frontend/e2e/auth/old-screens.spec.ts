/**
 * With login on, /dashboard and /plans lead to This week and /students to Children (and anything
 * under them). /progress stays open in the parent shell, and How it's going links to it.
 */
import { familyTest as test, expect, signIn, COOKIE } from '../fixtures/auth';
import { expectNoHorizontalScroll } from '../fixtures/e2e-hardening';
import { shot } from '../fixtures/shots';

test.describe('Older screens with login on', () => {
  test.beforeEach(async ({ page, account }) => {
    await page.goto('/login');
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);
  });

  for (const from of ['/dashboard', '/plans', '/plans/abc', '/dashboard/x/y', '/plans?x=1']) {
    test(`${from} sends a signed-in parent to /week`, async ({ page }) => {
      await page.goto(from);
      await expect(page).toHaveURL(/\/week$/);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    });
  }

  test('a trailing slash redirects, and a look-alike path does not', async ({ page }) => {
    await page.goto('/plans/');
    await expect(page).toHaveURL(/\/week$/);
    const res = await page.goto('/plansx');
    expect(res?.status()).toBe(404);
    await expect(page).toHaveURL(/\/plansx$/);
  });

  test('/students sends a signed-in parent to /children', async ({ page }) => {
    await page.goto('/students');
    await expect(page).toHaveURL(/\/children$/);
    await expect(page.getByRole('heading', { level: 1, name: 'Children' })).toBeVisible();
  });

  test('/progress still opens', async ({ page }) => {
    await page.goto('/progress');
    await expect(page).toHaveURL(/\/progress$/);
    await expect(page.getByRole('heading', { name: 'Progress map' })).toBeVisible();
  });

  test('/progress has the parent screens’ navigation, not the old menu', async ({ page }) => {
    await page.goto('/progress');
    await expect(page.getByRole('heading', { name: 'Progress map' })).toBeVisible();
    await expect(page.getByRole('main')).toHaveCount(1);
    await expect(page.getByRole('button', { name: 'Open navigation' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible();
    await expectNoHorizontalScroll(page, 'progress map');
    await shot(page, 'progress-map-parent-shell');
    await page.getByTestId('tab-bar').getByRole('link', { name: 'This week' }).click();
    await expect(page).toHaveURL(/\/week$/);
  });

  test('How it’s going links to the progress map', async ({ page }) => {
    await page.goto('/how-its-going');
    await page.getByRole('link', { name: 'See the full progress map' }).click();
    await expect(page).toHaveURL(/\/progress$/);
    await expect(page.getByRole('heading', { name: 'Progress map' })).toBeVisible();
  });

  test('without a session, /plans goes to sign-in and then to This week', async ({
    page,
    context,
    account,
  }) => {
    await context.clearCookies({ name: COOKIE });
    await page.goto('/plans');
    await expect(page).toHaveURL(/\/login\?next=%2Fweek$/);
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);
  });
});
