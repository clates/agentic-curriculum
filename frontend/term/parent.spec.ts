import { test, expect } from '@playwright/test';
import { readFileSync, writeFileSync, renameSync, existsSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
const dir = process.env.TERM_DIR!;
const start = Date.parse(process.env.TERM_START!);
const child = process.env.TERM_NAME!;
const weeks = Number(process.env.TERM_WEEKS ?? 13);
const read = (file: string) => readFileSync(dir + '/' + file, 'utf8');

test('a term as a parent', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const card = page.getByTestId('child-card');
  const email = 'parent@example.com';
  const password = randomUUID();
  async function tick(step: string, day: number) {
    const now = new Date(start + day * 86400000);
    await page.clock.setFixedTime(now);
    writeFileSync(dir + '/tmp', JSON.stringify([step, now.toISOString()]));
    renameSync(dir + '/tmp', dir + '/command');
    const file = step + '.json';
    await expect
      .poll(() => existsSync(dir + '/' + file), {
        timeout: process.env.TERM_LIVE === '1' ? 2700000 : 30000,
        intervals: [100, 250, 500, 1000],
      })
      .toBe(true);
    const result = JSON.parse(read(file));
    expect(result.error).toBeUndefined();
    console.log(
      step,
      result.plans.at(-1)?.status,
      result.usage.map((r: { task: string; calls: number }) => r.task + '=' + r.calls).join(' ')
    );
    await page.goto('/week');
    return result;
  }
  await test.step('Register, verify and add ' + child, async () => {
    await page.clock.setFixedTime(new Date(start));
    await page.goto('/login');
    await button('Create an account').click();
    await page.getByLabel('Your name').fill('Example Family');
    await page.getByLabel('Email').fill(email);
    await page.getByLabel('Password', { exact: true }).fill(password);
    await page.getByLabel('Password again').fill(password);
    await page.getByLabel('Invite code').fill(read('invite'));
    await button('Create account').click();
    await expect(page.getByLabel('6-digit code')).toBeVisible();
    await expect.poll(() => existsSync(dir + '/mail.jsonl')).toBe(true);
    await page
      .getByLabel('6-digit code')
      .fill(JSON.parse(read('mail.jsonl').trim()).body.match(/\b\d{6}\b/)[0]);
    await button('Confirm').click();
    await expect(page).toHaveURL(/\/welcome$/);
    await page.getByLabel('First name').fill(child);
    await page.getByLabel('Interests').fill(process.env.TERM_INTERESTS!);
    await page.getByLabel('Math grade').selectOption(process.env.TERM_MATH!);
    await page.getByLabel('Reading and writing grade').selectOption(process.env.TERM_READING!);
    await button('Save and plan the week').click();
    await expect(card).toContainText(child);
  });
  for (let i = 0; i < weeks; i++) {
    const n = i + 1;
    await test.step('Week ' + n, async () => {
      const monday = i * 7;
      // The first plan starts on onboarding. Pick subsequent weeks on Saturday,
      // before the Sunday auto-pick window.
      const planning = i === 0 ? monday : monday - 2;
      const state = await tick('ideas' + n, planning);
      expect(state.plans.at(-1).status).toBe('awaiting_pick');
      await card.getByRole('link', { name: 'See the ideas' }).click();
      const choices = page.getByTestId('idea-card');
      await expect(choices).toHaveCount(3);
      if (i === 0) await page.screenshot({ path: dir + '/ideas.png', fullPage: true });
      await choices.nth(i % 3).click();
      await button('Use this one').click();
      await button('Yes, use this one').click();
      await expect(page).toHaveURL(/\/week$/);
      const ready = await tick('written' + n, planning);
      const plan = ready.plans.at(-1);
      expect(plan.plan_id).toBe(state.plans.at(-1).plan_id);
      expect(plan.picked_option).toBe('abc'[i % 3]);
      expect(plan.status).toBe('ready');
      expect(plan.week_start).toBe(new Date(start + monday * 86400000).toISOString().slice(0, 10));
      await card.getByRole('link', { name: 'Print it' }).click();
      await expect(page.getByTestId('week-title')).toBeVisible();
      if (i === 0) await page.screenshot({ path: dir + '/documents.png', fullPage: true });
      for (const doc of ['packet', 'guide', 'prep']) {
        const [popup] = await Promise.all([
          page.waitForEvent('popup'),
          page
            .getByTestId('doc-' + doc)
            .getByRole('link')
            .click(),
        ]);
        await popup.waitForLoadState();
        expect(popup.url()).toContain('/' + plan.packet_id + '/print?doc=' + doc);
        await expect(popup.locator('body')).toContainText('Monday');
        await popup.close();
      }
      await button('I’ve printed it').click();
      await expect(page.getByRole('status')).toContainText('You’re all set');
      const friday = await tick('friday' + n, monday + 4);
      expect(friday.plans[i].status).toBe('printed');
      await card.getByRole('link', { name: 'Check in' }).click();
      let checks = 0;
      if (i % 3 === 1) {
        await page.getByRole('link', { name: 'Check each skill instead' }).click();
        const count = parseInt(
          (await page.getByText(/Check 1 of \d+/).innerText()).split(' of ')[1],
          10
        );
        expect(count).toBeGreaterThan(0);
        checks = count;
        for (let j = 1; j <= count; j++) {
          await expect(
            page.getByRole('group', { name: 'Check ' + j + ' of ' + count, exact: true })
          ).toBeVisible();
          await button(j % 5 === 0 ? 'Shaky' : j % 7 === 0 ? 'Missed' : 'Got it').click();
        }
      } else await page.getByText(i % 4 === 0 ? 'Shaky' : 'Got it', { exact: true }).click();
      await page.getByText(i % 5 === 0 ? 'Too much' : 'Just right', { exact: true }).click();
      if (i === 1) await page.screenshot({ path: dir + '/feedback.png', fullPage: true });
      await button('Send').click();
      await expect(page.getByRole('status')).toContainText('Thank you!');
      const saved = await tick('check' + n, monday + 4);
      expect(saved.feedback).toHaveLength(n);
      const feedback = saved.feedback.at(-1);
      expect(feedback.packet_id).toBe(plan.packet_id);
      expect(feedback.completed_at.slice(0, 10)).toBe(friday.date.slice(0, 10));
      expect(feedback.version).toBe(1);
      expect(feedback.quantity_feedback).toBe(i % 5 === 0 ? -2 : 0);
      if (checks) expect(Object.keys(JSON.parse(feedback.check_results_json))).toHaveLength(checks);
      else expect(feedback.quick_rating).toBe(i % 4 === 0 ? 'mixed' : 'smooth');
      expect(saved.plans).toHaveLength(n + 1);
      expect(errors).toEqual([]);
      expect(saved.plans.at(-1).status).toBe('outlining');
    });
  }
});
