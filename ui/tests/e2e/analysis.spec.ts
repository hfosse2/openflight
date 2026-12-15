import { test, expect } from '@playwright/test';
import { gotoApp, resetSession, setClub, simulateShot, withControlSocket } from './helpers';

/** Dismiss the club picker that opens on every load, keeping the default club. */
async function dismissPicker(page: import('@playwright/test').Page) {
  await page.getByRole('button', { name: 'Close Select club' }).click();
}

test.beforeEach(async () => {
  await withControlSocket(async (socket) => {
    await resetSession(socket);
    await setClub(socket, 'driver');
  });
});

test('analysis tab shows coach insights and runs the what-if sandbox', async ({ page }) => {
  // Five shots clear the coach's minimum-data thresholds (4).
  await withControlSocket(async (socket) => {
    for (let i = 0; i < 5; i += 1) {
      await simulateShot(socket);
    }
  });

  await gotoApp(page);
  await dismissPicker(page);

  await page.getByRole('button', { name: 'Analysis' }).click();
  await expect(page.locator('.panel-header__title')).toHaveText('Analysis');

  // Coach: summary insight reflects the session.
  await expect(page.locator('.analysis-panel__insight').first()).toContainText('Shots: 5');

  // What-if: the default spin sweep (-500..500 step 250) yields baseline + 5 rows.
  await page.getByRole('button', { name: 'Run what-if' }).click();
  await expect(page.locator('.analysis-panel__table tbody tr')).toHaveCount(6);
  await expect(page.locator('.analysis-panel__row--baseline')).toContainText('Baseline');
  await expect(page.locator('.analysis-panel__table')).toContainText('-500 rpm');
  await expect(page.locator('.analysis-panel__table')).toContainText('+500 rpm');
});

test('analysis tab fits the tightest kiosk size', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 400 });

  await withControlSocket(async (socket) => {
    await simulateShot(socket);
  });

  await gotoApp(page);
  await dismissPicker(page);
  await page.getByRole('button', { name: 'Analysis' }).click();

  // The footer must still fit all eight tabs, and the panel must not
  // introduce horizontal overflow.
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(800);
  // The run control sits below the fold inside the scrolling panel body;
  // scrolling it into view is the kiosk user's path to it.
  await page.getByRole('button', { name: 'Run what-if' }).scrollIntoViewIfNeeded();
  await expect(page.getByRole('button', { name: 'Run what-if' })).toBeVisible();
});
