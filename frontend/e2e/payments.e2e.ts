import { expect, test } from '@playwright/test';
import { fixture, row } from '../src/routes/gantt/payments.fixture';

test.beforeEach(async ({ page }) => {
  await page.route('**/auth/me', route => route.fulfill({ json: {
    id: 'test', name: 'Demo', role: 'admin', modules: ['gantt'], email: 'demo@example.org',
  } }));
  const rows = Array.from({ length: 12 }, (_, i) => ({
    ...row, lead_id: i + 1, number: '#' + (4672 + i),
  }));
  await page.route('**/gantt/payments/dashboard*', route => {
    const owner = new URL(route.request().url()).searchParams.get('owner');
    return route.fulfill({ json: { ...fixture, rows: owner === '1' ? [row] : rows } });
  });
  await page.goto('/gantt/payments');
  await expect(page.getByText('#4672')).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
});

test('wide schedule keeps periods accessible and compacts a single deal', async ({ page }) => {
  await page.setViewportSize({ width: 3440, height: 1000 });
  await page.locator('#sfcp .tail').scrollIntoViewIfNeeded();
  await expect(page.locator('#sfcp .tiles')).toBeInViewport({ ratio: 0.99 });
  await page.getByLabel('Ответственный').selectOption('1');
  await expect(page.locator('.mr:not(.mhead)')).toHaveCount(1);
  const summary = (await page.locator('#sfcp .risk').boundingBox())!;
  const deals = (await page.locator('#sfcp .mg').boundingBox())!;
  expect(deals.y - summary.y - summary.height).toBeLessThan(24);
  await page.getByLabel('Способ оплаты 2 · #4672').click();
  await expect(page.getByRole('option', { name: 'Wire' })).toBeInViewport();
});

test('periods, payment matrix and ledger adapt to the available width', async ({ page }, info) => {
  await page.getByText('Следующая неделя').click();
  const period = page.getByRole('button', { name: /Следующая неделя/ });
  for (const width of [3440, 2560, 2188, 2187, 1920, 1440, 1280, 1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: width >= 2188 ? 1440 : 900 });
    await expect(period).toHaveAttribute('aria-pressed', 'true');
    if ([3440, 1440, 390].includes(width))
      await page.screenshot({ path: info.outputPath(width + '.png') });
    const cards = (await page.locator('#sfcp .tiles').boundingBox())!;
    const matrix = (await page.locator('#sfcp .mg').boundingBox())!;
    expect.soft(matrix.x + matrix.width, String(width)).toBeGreaterThan(width * 0.95);
    if (width >= 2188) {
      expect.soft(matrix.x).toBeGreaterThan(cards.x + cards.width);
    } else {
      expect.soft(matrix.y).toBeGreaterThan(cards.y + cards.height);
    }
    const overflow = await page.evaluate(() =>
      [...document.querySelectorAll('html, #sfcp, .tiles, .tile, .risk, .mg, .mr, .cheqs, .tail')]
        .filter(el => el.scrollWidth > el.clientWidth + 1)
        .map(el => el.className || el.tagName));
    expect.soft(overflow, String(width)).toEqual([]);
  }
  await page.getByText('Платежи', { exact: true }).click();
  await expect(page.getByRole('table')).toContainText('Оплата №2');
  for (const width of [320, 768, 1440, 3440]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
});
