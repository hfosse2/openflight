import { test } from '@playwright/test';
import {
  expect,
  gotoApp,
  KIOSK_VIEWPORTS,
  simulateShot,
  withControlSocket,
} from './helpers';

/** Dismiss the club picker that opens on every load, keeping the default club. */
async function dismissPicker(page: import('@playwright/test').Page) {
  await page.getByRole('button', { name: 'Close Select club' }).click();
}

/**
 * The dispersion block (per-club stats extension) must never sit on top of
 * the metrics grid: with the block present the panel is shorter, and a grid
 * that shrinks below its cards' natural height let the card values overflow
 * onto the block at every kiosk viewport.
 */
for (const viewport of KIOSK_VIEWPORTS) {
  test.describe(`stats dispersion at ${viewport.width}×${viewport.height}`, () => {
    test.use({ hasTouch: true, viewport });

    test('keeps the dispersion block below the metrics grid', async ({ page }) => {
      await withControlSocket(async (socket) => {
        for (let i = 0; i < 6; i += 1) {
          await simulateShot(socket);
        }
      });

      await gotoApp(page);
      await dismissPicker(page);

      await page.getByRole('button', { name: 'Stats', exact: true }).click();
      // The dispersion block only renders for a selected club.
      await page.locator('.panel-chip', { hasText: 'Driver' }).click();
      await expect(page.locator('.stats-panel__dispersion')).toBeVisible();

      const grid = await page.locator('.stats-panel__grid').boundingBox();
      const dispersion = await page.locator('.stats-panel__dispersion').boundingBox();
      expect(grid).not.toBeNull();
      expect(dispersion).not.toBeNull();

      // The block starts at or below the grid's bottom edge.
      expect(dispersion!.y).toBeGreaterThanOrEqual(grid!.y + grid!.height - 1);

      // It keeps a meaningful height at every viewport (the compact cards
      // and capped ellipse leave room for the readout), rather than being
      // squeezed to its header.
      expect(dispersion!.height).toBeGreaterThanOrEqual(120);

      // And every metric card stays inside the grid box.
      const cardBottoms = await page
        .locator('.stats-panel__grid .metric-card')
        .evaluateAll((cards) =>
          cards.map((card) => (card as HTMLElement).getBoundingClientRect().bottom)
        );
      expect(Math.max(...cardBottoms)).toBeLessThanOrEqual(grid!.y + grid!.height + 1);
    });
  });
}