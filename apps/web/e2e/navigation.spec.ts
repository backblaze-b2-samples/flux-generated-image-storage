import { test, expect } from "@playwright/test";

// Smoke checks for this app's screens: each route renders its page title.
// Generation itself needs a GPU and model weights; it is covered by the live
// self-test (`pnpm test:live:gpu`), not by this suite.
const PAGES: [string, string][] = [
  ["/", "Library"],
  ["/generate", "Generate"],
  ["/archive", "Archive"],
  ["/users", "Users"],
  ["/files", "Bucket Explorer"],
  ["/settings", "Settings"],
];

test.describe("Navigation", () => {
  for (const [path, title] of PAGES) {
    test(`${path} shows the ${title} page`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    });
  }
});
