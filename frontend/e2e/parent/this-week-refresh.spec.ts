/**
 * While the server is writing a week, the page checks for it and changes by itself. The plan moves
 * in the real backend; the browser's clock is wound forward so no test waits out the interval.
 */
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures/test';
import { finishWriting } from '../fixtures/api';
import { printChild } from '../fixtures/print';

const ONE_CHECK = 10_000; // WRITING_CHECK_MS in lib/thisWeek.ts

/**
 * Real answers from the backend, cut down to one child: the suite shares one family, and another
 * test's child being written would keep the page checking. `fail` makes the server unreachable.
 */
async function onlyThisChild(page: Page, studentId: string) {
  const server = { answered: 0, fail: false };
  await page.clock.install();
  await page.route('**/api/this-week', async (route) => {
    if (server.fail) {
      await route.fulfill({ status: 500, body: 'x' });
    } else {
      const response = await route.fetch();
      const { children } = await response.json();
      await route.fulfill({
        json: {
          children: children.filter((c: { student_id: string }) => c.student_id === studentId),
        },
      });
    }
    server.answered += 1;
  });
  return server;
}

async function setHidden(page: Page, hidden: boolean) {
  await page.evaluate((value) => {
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => (value ? 'hidden' : 'visible'),
    });
    document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
  }, hidden);
}

test.describe('A week being written shows up without a reload', () => {
  test('This week changes to "Print it" when the week is ready, then stops checking', async ({
    page,
    request,
  }) => {
    const kid = await printChild(request, 'rw', { status: 'authoring' });
    const server = await onlyThisChild(page, kid.id);
    await page.goto('/week');
    const card = page.getByTestId('child-card');
    await expect(card).toHaveAttribute('data-next-action', 'writing', { timeout: 20_000 });
    await page.evaluate(() => Object.assign(window, { sameDocument: true }));

    // Still writing: it asks again and keeps asking.
    for (const n of [2, 3]) {
      await page.clock.fastForward(ONE_CHECK);
      await expect.poll(() => server.answered).toBe(n);
    }
    await expect(card).toHaveAttribute('data-next-action', 'writing');

    finishWriting(kid.id, kid.packetId);
    await page.clock.fastForward(ONE_CHECK);
    await expect(card).toHaveAttribute('data-next-action', 'print');
    await expect(card.getByRole('link', { name: 'Print it' })).toBeVisible();
    expect(await page.evaluate(() => 'sameDocument' in window), 'no reload').toBe(true);

    // Nothing is being written now, so ten more minutes bring no more requests.
    const before = server.answered;
    await page.clock.runFor(10 * 60_000);
    expect(server.answered).toBe(before);
  });

  test('a failed check leaves the screen up, and the next one carries on', async ({
    page,
    request,
  }) => {
    const kid = await printChild(request, 'rf', { status: 'authoring' });
    const server = await onlyThisChild(page, kid.id);
    await page.goto('/week');
    const card = page.getByTestId('child-card');
    await expect(card).toHaveAttribute('data-next-action', 'writing', { timeout: 20_000 });

    server.fail = true;
    await page.clock.fastForward(ONE_CHECK);
    await expect.poll(() => server.answered).toBe(2);
    await page.clock.runFor(1_000); // the one quick retry fails too, and the query gives up
    await expect.poll(() => server.answered).toBe(3);
    await page.clock.runFor(1_000);
    await expect(page.locator('main [role="alert"]')).toHaveCount(0);
    await expect(card).toBeVisible();

    server.fail = false;
    finishWriting(kid.id, kid.packetId);
    await page.clock.fastForward(ONE_CHECK);
    await expect(card).toHaveAttribute('data-next-action', 'print');
  });

  test('a hidden tab does not check; it catches up once it is shown', async ({ page, request }) => {
    const kid = await printChild(request, 'rh', { status: 'authoring' });
    const server = await onlyThisChild(page, kid.id);
    await page.goto('/week');
    const card = page.getByTestId('child-card');
    await expect(card).toHaveAttribute('data-next-action', 'writing', { timeout: 20_000 });

    await setHidden(page, true);
    const before = server.answered;
    await page.clock.runFor(5 * 60_000);
    expect(server.answered).toBe(before);

    finishWriting(kid.id, kid.packetId);
    await setHidden(page, false);
    await page.clock.fastForward(ONE_CHECK);
    await expect(card).toHaveAttribute('data-next-action', 'print');
  });

  test('the print screen opened too early turns into the print screen', async ({
    page,
    request,
  }) => {
    const kid = await printChild(request, 'rp', { status: 'authoring' });
    await onlyThisChild(page, kid.id);
    await page.goto(`/week/print/${kid.id}`);
    await expect(page.getByRole('heading', { name: 'Nothing to print yet' })).toBeVisible({
      timeout: 20_000,
    });

    finishWriting(kid.id, kid.packetId);
    await page.clock.fastForward(ONE_CHECK);
    await expect(page.getByRole('link', { name: /Open to print/ })).toHaveCount(3);
  });

  test('the pick screen stays up when a check fails while the ideas are being written', async ({
    page,
    request,
  }) => {
    const kid = await printChild(request, 'ri', { status: 'outlining' });
    await page.clock.install();
    await page.goto(`/week/pick/${kid.id}`);
    const writing = page.getByRole('status').filter({ hasText: 'We’re writing the ideas' });
    await expect(writing).toBeVisible({ timeout: 20_000 });

    let failed = 0;
    await page.route(`**/api/students/${kid.id}/week-plan`, async (route) => {
      await route.fulfill({ status: 500, body: 'x' });
      failed += 1;
    });
    await page.clock.fastForward(4_000);
    await expect.poll(() => failed).toBe(1);
    await page.clock.runFor(1_000);
    await expect.poll(() => failed).toBe(2);
    await page.clock.runFor(1_000);
    await expect(page.locator('main [role="alert"]')).toHaveCount(0);
    await expect(writing).toBeVisible();
  });
});
