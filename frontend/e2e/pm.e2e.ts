import { expect, test } from '@playwright/test';
import { dashboardSnapshot } from '../src/routes/pm/snapshot.fixture';

test.beforeEach(async ({ page }) => {
  const data = dashboardSnapshot();
  data.work.team.call = { total: 140, incoming: 70, outgoing: 70, uniqueNumbers: 38,
    internal: 14, external: 56, connected: 32, accepted: 48, missed: 20, voicemail: 2 };
  data.work.team.sms = { total: 120, incoming: 50, outgoing: 70, uniqueNumbers: 26,
    delivered: 64, failed: 6 };
  data.work.team.gmail = { total: 1124, incoming: 846, outgoing: 278 };
  data.synced = '02.12 18:30';
  await page.route('**/auth/me', route => route.fulfill({ json: {
    id: 'test', name: 'Demo', role: 'superadmin', modules: ['pm'], email: 'demo@example.org',
  } }));
  await page.route('**/api/pm', route => route.fulfill({ json: data }));
  // Vite otherwise resolves /pm to the standalone pilot's pm.html.
  await page.route('/pm', route =>
    route.continue({ url: new URL('/index.html', route.request().url()).href }));
  await page.goto('/pm');
  await expect(page.locator('.pm-overview')).toBeVisible();
  await expect(page.locator('.pm-scope header')).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
});

for (const width of [320, 390, 561, 621, 768, 841, 861, 1024, 1041, 1280, 1440, 1920, 2399, 2400, 2560, 3440, 3840]) {
  test(`PM layout and task review at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: width >= 2400 ? 1440 : 900 });
    const main = page.locator('.pm-main');
    const overview = page.locator('.pm-overview');
    const top = page.locator('.top');
    const box = (await main.boundingBox())!;
    const left = (await overview.boundingBox())!;
    const right = (await top.boundingBox())!;
    if ([390, 1280, 3440].includes(width))
      await page.screenshot({ path: info.outputPath('pm.png'), fullPage: true });
    const overflow = await page.evaluate(() =>
      [...document.querySelectorAll('html, .pm-main, .pm-overview, .pm-work button, .pm-rates, .score, .risk, .activity > div, .tools, .task')]
        .filter(el => el.scrollWidth > el.clientWidth + 1)
        .map(el => el.className || el.tagName));
    expect.soft(overflow).toEqual([]);
    expect.soft(box.width).toBeGreaterThan(width * 0.9);
    expect.soft(Math.abs(width - box.width - 2 * box.x)).toBeLessThan(2);
    if (width >= 2400) {
      expect.soft(right.x).toBeGreaterThan(left.x + left.width);
      expect.soft(Math.abs(right.y - left.y)).toBeLessThan(2);
    } else {
      expect.soft(right.y).toBeGreaterThanOrEqual(left.y + left.height - 1);
    }
    await page.locator('.pm-work').getByText('Email').click();
    const drawer = page.getByRole('dialog');
    await expect(drawer).toContainText('Входящие 846');
    await expect(drawer).toBeInViewport({ ratio: 0.98 });
    await page.getByLabel('Закрыть', { exact: true }).click();
    await page.getByRole('searchbox').fill('7');
    await page.locator('.task').getByText('#7').click();
    await expect(drawer).toContainText('Контроль · #7');
    await expect(drawer).toBeInViewport({ ratio: 0.98 });
  });
}

test('keeps the task filter and drawer when resizing from ultrawide to phone', async ({ page }) => {
  await page.setViewportSize({ width: 3440, height: 1440 });
  await page.getByRole('searchbox').fill('7');
  await page.locator('.task').click();
  await page.setViewportSize({ width: 360, height: 780 });
  await expect(page.getByRole('dialog')).toBeInViewport({ ratio: 0.98 });
  await page.getByLabel('Закрыть', { exact: true }).click();
  await expect(page.getByRole('searchbox')).toHaveValue('7');
  await expect(page.locator('.task')).toHaveCount(1);
});

test('period error stays above both columns', async ({ page }) => {
  await page.setViewportSize({ width: 2560, height: 1080 });
  await page.route('**/api/pm?*', route => route.fulfill({ status: 503 }));
  await page.locator('.pm-controls button').click();
  await page.getByText('День среза', { exact: true }).click();
  const warning = page.getByRole('alert');
  await expect(warning).toBeVisible();
  const box = (await warning.boundingBox())!;
  for (const selector of ['.pm-overview', '.top']) {
    expect((await page.locator(selector).boundingBox())!.y).toBeGreaterThan(box.y + box.height);
  }
});
