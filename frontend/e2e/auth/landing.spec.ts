/**
 * The front page for a visitor without a session, asking for an invite, and the /signup page.
 * Runs in the login project (AUTH_REQUIRED=1, SIGNUP_MODE unset, so invite-only). The backend
 * writes mail to the outbox file the tests read.
 */
import type { Page } from '@playwright/test';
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
import { copy } from '../../lib/copy';
import sheets from '../../lib/sampleSheets.json';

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

/** How many Letter sheets the open page prints on. */
async function letterPages(page: Page): Promise<number> {
  const pdf = (await page.pdf({ preferCSSPageSize: true })).toString('latin1');
  return pdf.match(/\/Type\s*\/Page\b/g)?.length ?? 0;
}

const REASON = 'Why would you like to try homeschooling?';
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

  for (const width of [360, 768, 1440]) {
    test(`the pictures of real sheets load and fit at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await page.goto('/');
      const pictures = page.getByRole('main').getByRole('img');
      await expect(pictures).toHaveCount(8);
      for (const picture of await pictures.all()) {
        await picture.scrollIntoViewIfNeeded();
        await expect
          .poll(() => picture.evaluate((img: HTMLImageElement) => img.naturalWidth))
          .toBeGreaterThan(0);
        const box = (await picture.boundingBox())!;
        expect(box.x).toBeGreaterThanOrEqual(0);
        expect(box.x + box.width).toBeLessThanOrEqual(width);
      }
      await expectNoHorizontalScroll(page, `front page with the sheets at ${width}px`);
      await expectNoViolations(page);
    });
  }

  test('nothing scrolls sideways at any width, though two sheets are tilted', async ({ page }) => {
    await page.goto('/');
    for (const width of [
      320, 390, 480, 560, 580, 608, 640, 700, 768, 900, 1024, 1100, 1128, 1200,
    ]) {
      await page.setViewportSize({ width, height: 800 });
      await expectNoHorizontalScroll(page, `front page at ${width}px`);
    }
  });

  test('only the three sheets beside the headline load early', async ({ page }) => {
    await page.goto('/');
    const pictures = page.getByRole('main').getByRole('img');
    const lazy = await pictures.evaluateAll((imgs) =>
      imgs.map((img) => img.getAttribute('loading') === 'lazy')
    );
    expect(lazy).toEqual([false, false, false, true, true, true, true, true]);
  });

  test('each sheet under "What you print each week" names its sample and opens it, by keyboard too', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 360, height: 740 });
    for (const { slug, title } of sheets.row) {
      await page.goto('/');
      const sample = copy.landing.samples.find((s) => s.slug === slug)!.title;
      const link = page.locator('#print').getByRole('link', { name: title });
      await expect(link).toContainText(sample);
      await link.focus();
      await expect(link).toBeFocused();
      await page.keyboard.press('Enter');
      await expect(page).toHaveURL(new RegExp(`/sample-week/${slug}/pages\\.html$`));
      await expect(page.getByText(title, { exact: true }).first()).toBeAttached();
    }
  });

  test('the sheets beside the headline and the teacher guide open their sample', async ({
    page,
  }) => {
    await page.goto('/');
    for (const { slug, title } of sheets.hero) {
      await expect(page.getByRole('link', { name: `sample week: ${title}` })).toHaveAttribute(
        'href',
        `/sample-week/${slug}/pages.html`
      );
    }
    await page.getByRole('link', { name: 'Your teacher guide, from the Grade 2 Frogs' }).click();
    await expect(page).toHaveURL(/\/sample-week\/grade-2-frogs\/guide\.html$/);
    await expect(page.getByRole('heading', { level: 1, name: sheets.guide.title })).toBeVisible();
  });

  test('on a tablet each sample week’s description stays clear of its links', async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto('/');
    const rows = page.locator('#sample > ul > li');
    await expect(rows).toHaveCount(4);
    for (const row of await rows.all()) {
      const text = (await row.locator(':scope > p').boundingBox())!;
      const links = (await row.locator(':scope > ul').boundingBox())!;
      const apart =
        text.x + text.width <= links.x ||
        links.x + links.width <= text.x ||
        text.y + text.height <= links.y ||
        links.y + links.height <= text.y;
      expect(apart, `${await row.locator('h4').innerText()}: text and links overlap`).toBe(true);
      expect(text.width, 'the description gets room to read').toBeGreaterThan(200);
    }
  });

  test('a visitor sees who runs it, in his words, and can write to him', async ({ page }) => {
    await page.goto('/');
    const about = page.getByRole('region', { name: 'Why I built this' });
    await expect(about).toContainText('Every morning after breakfast, I sit at the kitchen table');
    await expect(about).toContainText('Chris Lates');
    const write = page
      .getByRole('contentinfo')
      .getByRole('link', { name: 'homeschool@chrislates.com' });
    await expect(write).toHaveAttribute('href', 'mailto:homeschool@chrislates.com');
  });

  test('the sample week opens without a sign-in', async ({ page, request }) => {
    await page.goto('/');
    const links = page.locator('#sample').getByRole('link');
    const hrefs = await links.evaluateAll((els) => els.map((a) => a.getAttribute('href')!));
    expect(hrefs.length).toBe(12);
    for (const href of hrefs) {
      const res = await request.get(href);
      expect(res.status(), href).toBe(200);
      expect(await res.text()).not.toContain('window.print()');
    }
  });

  test('the footer credits the drawings, with links to the project and the license', async ({
    page,
  }) => {
    await page.goto('/');
    const footer = page.getByRole('contentinfo');
    await expect(footer).toContainText(
      'Pictures: OpenMoji (openmoji.org) and drawings made to match, some changed. License: CC BY-SA 4.0.'
    );
    await expect(footer.getByRole('link', { name: 'openmoji.org' })).toHaveAttribute(
      'href',
      'https://openmoji.org'
    );
    await expect(footer.getByRole('link', { name: 'CC BY-SA 4.0' })).toHaveAttribute(
      'href',
      'https://creativecommons.org/licenses/by-sa/4.0/'
    );
  });

  test('a visitor sees what it costs and how much of their day it takes', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('#request')).toContainText(
      'It’s free while I’m testing it, through about the middle of 2027'
    );
    await expect(page.locator('#how')).toContainText(
      'about 30 minutes of your time with a child under 5'
    );
  });

  const samples = [
    { sample: 'Kindergarten: Backyard Birds', slug: 'kindergarten-backyard-birds' },
    { sample: 'Grade 2: Frogs', slug: 'grade-2-frogs' },
    { sample: 'Grade 4: Moon Base', slug: 'grade-4-moon-base' },
    { sample: 'Grade 7: Run a Food Truck', slug: 'grade-7-food-truck' },
  ];
  const files = [
    { link: /The child.s pages/, name: 'pages', date: true },
    { link: 'The teacher guide', name: 'guide', date: false },
    { link: 'The prep sheet', name: 'prep', date: false },
  ];
  for (const { sample, slug, link, name, date } of samples.flatMap((s) =>
    files.map((f) => ({ ...s, ...f }))
  )) {
    const file = `${slug}/${name}`;
    test(`${file} opens in the same tab, fits a 360px phone and leads back`, async ({ page }) => {
      await page.setViewportSize({ width: 360, height: 740 });
      await page.goto('/');
      await page.getByRole('list', { name: sample }).getByRole('link', { name: link }).click();
      await expect(page).toHaveURL(new RegExp(`/sample-week/${file}\\.html$`));
      expect(page.context().pages()).toHaveLength(1);

      // The phone's real width, not the 980px a browser assumes for a page made for desktops.
      const back = page.getByRole('link', { name: 'Back to the front page' });
      await expect(back).toBeInViewport();
      expect(await page.evaluate(() => document.documentElement.clientWidth)).toBe(360);
      await expectNoHorizontalScroll(page, file);
      if (date) await expect(page.getByText(/^Date:/).first()).toBeInViewport({ ratio: 1 });

      // The whole sheet is made smaller, not squeezed: it keeps its 7.5in layout.
      const sheet = page.locator('.page').first();
      expect(await sheet.evaluate((el) => getComputedStyle(el).width)).toBe('720px');
      const box = (await sheet.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.width).toBeGreaterThan(320);
      expect(box.x + box.width).toBeLessThanOrEqual(360);

      // On paper: no link, full-size sheets, and as many Letter pages as without the shared files.
      await page.emulateMedia({ media: 'print' });
      await expect(back).toBeHidden();
      expect(await sheet.evaluate((el) => getComputedStyle(el).zoom)).toBe('1');
      await page.emulateMedia({ media: null });
      const printed = await letterPages(page);
      await page.route('**/sample-week/sample-page.*', (route) => route.abort());
      await page.reload();
      await expect(back).toHaveCount(0);
      expect(printed).toBe(await letterPages(page));

      await page.unroute('**/sample-week/sample-page.*');
      await page.reload();
      await back.click();
      await expect(page).toHaveURL(/\/$/);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    });
  }

  test('the privacy link opens the privacy page', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('contentinfo').getByRole('link', { name: 'Privacy policy' }).click();
    await expect(
      page.getByRole('heading', { level: 1, name: 'Privacy', exact: true })
    ).toBeVisible();
    for (const name of ['Diagnostic information', 'Your information', 'Questions?']) {
      await expect(page.getByRole('heading', { level: 2, name })).toBeVisible();
    }
    const main = page.getByRole('main');
    await expect(main.getByRole('listitem')).toHaveText([
      'Your IP address and approximate location',
      'Your browser, device and operating system',
      'The pages you visit and when you visit them',
      'How you found our website',
      'Errors and other technical information',
    ]);
    await expect(main).toContainText('your family\u2019s learning experience');
    await expect(main).toContainText('We never sell your personal information');
    await expect(main).not.toContainText('in progress');
    await expect(main.getByRole('link', { name: 'privacy@chrislates.com' })).toHaveAttribute(
      'href',
      'mailto:privacy@chrislates.com'
    );
    await page.getByRole('link', { name: 'Back to the front page' }).click();
    await expect(page).toHaveURL('/');
  });

  test('the terms link opens the terms placeholder', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('contentinfo').getByRole('link', { name: 'Terms' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Terms of use' })).toBeVisible();
    await expect(page.getByRole('note')).toContainText('Not yet implemented.');
  });

  test('a bad email gets a plain message', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('Email').fill('not an email');
    await page.getByLabel(REASON).fill('More time together.');
    await page.getByRole('button', { name: 'Ask for an invite' }).click();
    await expect(page.locator('#invite-problem')).toHaveText('Enter a valid email address.');
  });

  test('the form says requests are read every week and asks why, before anything is sent', async ({
    page,
  }) => {
    await page.goto('/');
    const form = page.locator('#request');
    await expect(form).toContainText('I go through the requests every week.');
    await expect(form).toContainText('I only read your note to decide when to invite you.');
    await expect(page.getByLabel(REASON)).toHaveAttribute('maxlength', '500');
    let sent = false;
    page.on('request', (r) => {
      if (r.url().includes('/auth/request-invite')) sent = true;
    });
    await page.getByLabel('Email').fill(newEmail());
    await page.getByLabel(REASON).fill('   ');
    await page.getByRole('button', { name: 'Ask for an invite' }).click();
    await expect(page.locator('#invite-problem')).toHaveText(
      'Tell me a little about why you\u2019d like to try homeschooling.'
    );
    expect(sent).toBe(false);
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
      // Markup in the note stays text wherever it shows.
      const why = `  We'd like <b>more</b> time together. ${email}  `;
      await visitor.getByLabel(REASON).fill(why);
      await visitor.getByRole('checkbox', { name: 'Grade 1' }).check({ force: true });
      await visitor.getByRole('button', { name: 'Ask for an invite' }).click();
      await expect(visitor.getByRole('status')).toContainText(email);
      await expect(visitor.getByRole('status')).toContainText(
        'I go through the requests every week.'
      );
      await expectNoViolations(visitor);

      // The owner hears of it, without the family's email.
      await expect.poll(() => mailTo('ops@example.org').length).toBeGreaterThan(0);
      expect(JSON.stringify(mailTo('ops@example.org'))).not.toContain(email);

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
      await expect(row).toContainText(`\u201c${why.trim()}\u201d`);
      await expect(row.locator('b')).toHaveCount(0);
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
      // "Sent" shows only once the email is out.
      await expect(page.getByText(`Invite sent to ${email}.`)).toBeVisible();
      expect(mailTo(email)).toHaveLength(1);
      await expect(row).toContainText(/Invite sent \d/);
      // The list has refreshed: the row now offers a new invite (axe runs on the settled card).
      const again = row.getByRole('button', { name: 'Send a new invite' });
      await expect(again).toBeEnabled();
      // Enabled, it still fades in from its disabled colours: check the contrast once it is done.
      await again.evaluate((button) =>
        Promise.allSettled(button.getAnimations().map((animation) => animation.finished))
      );
      await expectNoViolations(page);
      await expectNoHorizontalScroll(page, 'admin with requests');

      // The family follows the email to /signup.
      const invite = await latestInvite(email);
      await visitor.goto('/signup');
      await expect(visitor.getByRole('heading', { name: 'Create your account' })).toBeVisible();
      await expect(
        visitor.getByRole('link', { name: 'Don’t have one? Ask for an invite' })
      ).toBeVisible();
      await visitor.getByLabel('Your name').fill('The Askers');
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

  familyTest('the card shows where each invite’s email is', async ({ page, account }) => {
    grant(account.username, 'admin');
    await page.goto('/login');
    await signIn(page, account);
    await expect(page).toHaveURL(/\/week$/);

    // The mail server's troubles are stubbed in the list's answer; pytest covers the real ones.
    const at = '2026-12-24T16:00:00+00:00';
    const request = (email: string, mail: string, problem: string | null, invited = false) => ({
      id: email,
      email,
      grades: ['2'],
      reason: 'More time together.',
      requested_at: at,
      last_requested_at: at,
      times_asked: 1,
      invited_at: invited ? at : null,
      mail,
      problem,
    });
    let answer: object = {};
    await page.route('**/admin-api/invite-requests', (route) => route.fulfill({ json: answer }));
    const on = { missing: [], unsent: 0 };
    const card = page.locator('section, div').filter({
      has: page.getByRole('heading', { name: 'Invite requests' }),
    });
    const row = (name: string) =>
      page.getByTestId('invite-requests').getByRole('listitem').filter({ hasText: name });
    const shot = (name: string) =>
      process.env.E2E_SHOTS
        ? card.last().screenshot({ path: `${process.env.E2E_SHOTS}/${name}.png` })
        : null;

    answer = {
      mode: 'invite',
      notices: { missing: [], unsent: 2 },
      mail_missing: [],
      requests: [
        request('new@example.com', 'none', null),
        request('sending@example.com', 'sending', null),
        request('waiting@example.com', 'retrying', 'connect'),
        request('refused@example.com', 'failed', 'recipient'),
        request('sent@example.com', 'sent', null, true),
        request('before@example.com', 'unknown', null, true),
        request('second@example.com', 'retrying', 'connect', true),
      ],
    };
    await page.goto('/admin');
    await expect(row('new@').getByRole('button', { name: 'Send an invite' })).toBeEnabled();
    await expect(row('sending@').getByRole('button', { name: 'Sending…' })).toBeDisabled();
    await expect(row('waiting@')).toContainText(
      'Not sent yet. The app couldn’t reach the mail server. Check SMTP_HOST and SMTP_PORT. The app will try again.'
    );
    await expect(row('waiting@').getByRole('button', { name: 'Try again now' })).toBeEnabled();
    await expect(row('refused@')).toContainText('Not sent. The mail server refused the address.');
    await expect(row('refused@').getByRole('button', { name: 'Send it again' })).toBeEnabled();
    await expect(row('sent@')).toContainText(/Invite sent \d/);
    await expect(row('before@')).toContainText('no record of whether the email was sent');
    // A new invite that isn't out yet: the date of an earlier one must not read as "sent".
    await expect(row('second@')).toContainText('Not sent yet.');
    await expect(row('second@')).not.toContainText('Invite sent');
    await expect(page.getByText('about 2 waiting families weren’t sent')).toBeVisible();
    await expectNoViolations(page);
    await expectNoBannedWords(page);
    await shot('states');
    await page.setViewportSize({ width: 360, height: 740 });
    await expectNoHorizontalScroll(page, 'admin with every invite state');
    await shot('states-360');
    await page.setViewportSize({ width: 412, height: 839 });

    // The settings are missing: the card names them and offers no test email.
    answer = {
      mode: 'invite',
      notices: { missing: ['ADMIN_NOTIFY_EMAIL', 'SMTP_HOST'], unsent: 0 },
      mail_missing: ['SMTP_HOST'],
      requests: [],
    };
    await page.reload();
    await expect(page.getByText('You won’t get an email when a family asks.')).toContainText(
      'add ADMIN_NOTIFY_EMAIL and SMTP_HOST to .env'
    );
    await expect(page.getByText('Invites can’t be emailed.')).toContainText('add SMTP_HOST');
    await expect(page.getByRole('button', { name: 'Send me a test email' })).toHaveCount(0);
    await expectNoViolations(page);
    await shot('settings-missing');

    // The settings are there: a real test email, then a refused one, then the limit.
    answer = { mode: 'invite', notices: on, mail_missing: [], requests: [] };
    await page.reload();
    const test = page.getByRole('button', { name: 'Send me a test email' });
    const tests = () =>
      mailTo('ops@example.org').filter((m) => m.body.includes('This is the test email')).length;
    const before = tests();
    await test.click();
    await expect(
      page.getByText('The mail server accepted the email to ops@example.org.')
    ).toBeVisible();
    expect(tests()).toBe(before + 1);
    await shot('test-accepted');
    const stub = (status: number, json: object) =>
      page.route('**/admin-api/test-email', (route) => route.fulfill({ status, json }), {
        times: 1,
      });
    await stub(200, { accepted: false, problem: 'login', to: ['ops@example.org'] });
    await test.click();
    await expect(page.getByText('The test email wasn’t sent.')).toContainText(
      'Check SMTP_USER and SMTP_PASSWORD.'
    );
    await expectNoViolations(page);
    await shot('test-refused');
    await stub(429, { detail: 'too_many' });
    await test.click();
    await expect(page.getByText('That’s enough test emails for now.')).toBeVisible();
  });
});
