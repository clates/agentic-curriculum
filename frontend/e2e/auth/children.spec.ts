/**
 * The Children tab with login on: every child listed, edit a child's grades and interests, and
 * remove a child after a plain confirm. Written alongside the /children page; see COVERAGE.md.
 */
import type { Page } from '@playwright/test';
import { test, expect, grant, signIn } from '../fixtures/auth';
import type { Account } from '../fixtures/auth';
import { expectNoViolations, expectNoBannedWords } from '../fixtures/parent';
import { expectNoHorizontalScroll } from '../fixtures/e2e-hardening';

async function signedInWith(page: Page, account: Account, names: string[]) {
  await page.goto('/login');
  await signIn(page, account);
  await expect(page).toHaveURL(/\/(welcome|week)$/);
  for (const name of names) {
    const r = await page.request.post('/api/children', {
      data: { name, interests: ['owls'], math_grade: 2, la_grade: 1, notes: '' },
    });
    expect(r.status()).toBe(201);
  }
}

test.describe('Children', () => {
  test('lists every child with their grades and a link to their page', async ({
    page,
    account,
  }) => {
    await signedInWith(page, account, ['Ada', 'Ben']);
    await page.goto('/children');
    await expect(page.getByRole('heading', { level: 1, name: 'Children' })).toBeVisible();
    for (const name of ['Ada', 'Ben']) {
      await expect(page.getByRole('heading', { name, exact: true })).toBeVisible();
      await expect(page.getByRole('link', { name })).toBeVisible();
    }
    await expect(page.getByText('Math grade 2, reading and writing grade 1').first()).toBeVisible();
    await expectNoViolations(page);
    await expectNoBannedWords(page);
    await expectNoHorizontalScroll(page);
  });

  test('editing a child saves the changes and comes back to Children', async ({
    page,
    account,
  }) => {
    await signedInWith(page, account, ['Ada']);
    await page.goto('/children');
    await page.getByRole('link', { name: 'Ada' }).click();
    await page.getByRole('link', { name: 'Edit Ada' }).click();
    await expect(page.getByLabel('First name')).toHaveValue('Ada');
    await expect(page.getByLabel('Math grade')).toHaveValue('2');
    const sent = page.waitForRequest((r) => r.method() === 'PATCH');
    await page.getByLabel('Math grade').selectOption('4');
    await page.getByLabel('Interests').fill('owls, volcanoes');
    await page.getByRole('button', { name: 'Save changes' }).click();
    expect((await sent).postDataJSON()).toMatchObject({
      name: 'Ada',
      interests: ['owls', 'volcanoes'],
      math_grade: 4,
      la_grade: 1,
    });
    await expect(page).toHaveURL(/\/children$/);
    await expect(page.getByText('Math grade 4, reading and writing grade 1')).toBeVisible();
  });

  test('removing a child asks once, then the child is gone', async ({ page, account }) => {
    await signedInWith(page, account, ['Ada', 'Ben']);
    await page.goto('/children');
    await page.getByRole('link', { name: 'Ben' }).click();
    await page.getByRole('link', { name: 'Edit Ben' }).click();
    await page.getByRole('button', { name: 'Remove Ben' }).click();
    await page.getByRole('button', { name: 'Keep Ben' }).click();
    await expect(page.getByRole('button', { name: 'Yes, remove Ben' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Remove Ben' }).click();
    await page.getByRole('button', { name: 'Yes, remove Ben' }).click();
    await expect(page).toHaveURL(/\/children$/);
    await expect(page.getByRole('heading', { name: 'Ben', exact: true })).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Ada', exact: true })).toBeVisible();
  });

  test('editing a child that is not there says so', async ({ page, account }) => {
    await signedInWith(page, account, []);
    await page.goto('/children/no-such-child/edit');
    await expect(page.getByText('We couldn\u2019t find that child')).toBeVisible();
  });
});

test.describe('Closing the account', () => {
  test('a wrong password deletes nothing; the right one deletes the family and signs out', async ({
    page,
    account,
  }) => {
    await signedInWith(page, account, ['Ada']);
    await page.goto('/children');
    await page.getByRole('button', { name: 'Close your account' }).click();
    await page.getByLabel('Your password').fill('not the password at all');
    await page.getByRole('button', { name: 'Delete everything and close the account' }).click();
    await expect(
      page.getByText('That password didn\u2019t match. Nothing was deleted.')
    ).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Ada', exact: true })).toBeVisible();
    await expectNoViolations(page);
    await expectNoBannedWords(page);
    await expectNoHorizontalScroll(page);

    await page.getByLabel('Your password').fill(account.password);
    await page.getByRole('button', { name: 'Delete everything and close the account' }).click();
    await expect(page.getByRole('heading', { name: 'Your account is closed' })).toBeVisible();
    expect((await page.request.get('/api/students')).status()).toBe(401);
    await page.getByRole('link', { name: 'Go to the sign-in page' }).click();
    await signIn(page, account);
    await expect(page.getByText('That didn’t match. Try again.')).toBeVisible(); // login gone
  });

  test('an admin does not see it', async ({ page, account }) => {
    grant(account.username);
    await signedInWith(page, account, ['Ada']);
    await page.goto('/children');
    await expect(page.getByRole('heading', { name: 'Ada', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Close your account' })).toHaveCount(0);
  });
});
