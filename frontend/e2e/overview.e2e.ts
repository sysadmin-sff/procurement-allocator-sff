import { expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';

const report = JSON.parse(execFileSync('python', ['e2e/installation.py'], { encoding: 'utf8' }));

test.beforeEach(async ({ page }) => {
  await page.route('**/auth/me', (route) =>
    route.fulfill({
      json: {
        id: 'test',
        name: 'Demo',
        role: 'admin',
        modules: ['installation'],
        email: 'test@example.org',
      },
    }),
  );
  await page.route('**/installation/report*', (route) => route.fulfill({ json: report }));
  await page.goto('/installation');
  await expect(page.getByRole('heading', { name: 'Расходы по статьям' })).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
});

test('annual overview, cumulative totals, monthly drilldown and linked concrete controls', async ({
  page,
}, info) => {
  await page.screenshot({ path: info.outputPath('overview.png'), fullPage: true });
  const month = page.getByLabel('Месяц', { exact: true });
  await expect(month).toHaveValue('year');
  const feb = page.getByRole('button', { name: /Февраль, Факт/ });
  await expect(feb).toHaveAttribute('title', /170,000/);
  await page.getByText('С начала года', { exact: true }).click();
  await expect(feb).toHaveAttribute('title', /338,000/);
  await feb.click();
  await expect(month).toHaveValue('2');
  await page.getByRole('button', { name: 'Все работы', exact: true }).click();
  await expect(page.getByLabel('Учитывать бетон')).toBeChecked();
  await expect(page.getByRole('button', { name: 'Бетон', exact: true })).toBeVisible();
  await page.getByLabel('Показывать доли расходов').selectOption('expense');
  await expect(page.getByText('100%', { exact: true }).first()).toBeVisible();
  await page.getByRole('button', { name: 'New Cage', exact: true }).click();
  await expect(page.getByRole('table', { name: /Показатели по месяцам/ })).toBeVisible();
});

test('monthly overhead reduces New Cage profit once in products', async ({ page }) => {
  const products = page.getByRole('table', { name: 'Продукты', exact: true });
  await expect(products).not.toContainText('Прочие расходы отдела');
  await expect(page.getByText(/В расходах New Cage учтено/)).toContainText('$37,200');
  await page.getByRole('button', { name: 'New Cage', exact: true }).click();
  const detail = page.getByRole('table', { name: /Показатели по месяцам/ });
  const january = detail.getByRole('row', { name: /Январь/ });
  await expect(january).toContainText('$3,100');
  await expect(january).toContainText('$60,462');
});

test('multiple products, amount mode and small viewports', async ({ page }, info) => {
  await page.getByRole('checkbox', { name: 'Repair' }).check();
  await page.getByText('Сумма, тыс. $').click();
  const value = report.annual.trends['New Cage|Repair'].months[0].AB;
  await expect(page.getByTitle('Январь, Монтаж $' + value.toLocaleString('en-US'))).toBeVisible();
  for (const width of [1366, 390]) {
    await page.setViewportSize({ width, height: 880 });
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
      .toBeLessThanOrEqual(width);
    const december = page.getByRole('button', { name: /Декабрь, Факт/ });
    const bounds = await december.boundingBox();
    expect(bounds).not.toBeNull();
    expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(width);
    await page.screenshot({ path: info.outputPath(width + '.png'), fullPage: true });
  }
});

test('dashboard uses both columns on wide screens and preserves the month', async ({ page }, info) => {
  await page.getByRole('button', { name: /^Март, Факт/ }).click();
  const cards = page.getByRole('region', { name: 'Итоги за период' });
  const trends = page.getByRole('heading', { name: 'Динамика расходов' });
  for (const width of [3440, 2560, 2334, 2333, 1920, 1440, 1280, 1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: width >= 2334 ? 1440 : 900 });
    if ([3440, 1440, 390].includes(width))
      await page.screenshot({ path: info.outputPath(width + '.png') });
    const left = (await cards.boundingBox())!;
    const right = (await trends.boundingBox())!;
    expect.soft(await page.evaluate(() => document.documentElement.scrollWidth), String(width)).toBe(width);
    expect.soft(left.x, String(width)).toBeLessThan(width * 0.05);
    if (width >= 2334) {
      expect.soft(right.x).toBeGreaterThan(left.x + left.width);
      expect.soft(right.y).toBeLessThan(left.y + left.height);
    } else {
      expect.soft(right.y).toBeGreaterThan(left.y + left.height);
    }
    await expect(page.getByLabel('Месяц', { exact: true })).toHaveValue('3');
  }
  await page.getByRole('button', { name: 'Сумма, тыс. $' }).click();
  await expect(page.getByRole('button', { name: 'Сумма, тыс. $' })).toHaveAttribute('aria-pressed', 'true');
});

test('selects each metric and keeps the month across layouts', async ({ page }) => {
  for (const label of ['Расходы', 'Прибыль', 'Проекты']) {
    const tab = page.getByRole('button', { name: label, exact: true });
    await tab.click();
    await expect(tab).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByRole('button', { name: new RegExp('^Март, ' + label) })).toBeVisible();
  }
  await page.getByRole('button', { name: /^Март, Проекты/ }).press('Enter');
  await page.getByRole('button', { name: 'Как в таблице' }).click();
  await expect(page.getByLabel('Месяц', { exact: true })).toHaveValue('3');
  await page.getByRole('button', { name: 'Обзор' }).click();
  await expect(page.getByRole('button', { name: /^Март, Факт/ })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
});
