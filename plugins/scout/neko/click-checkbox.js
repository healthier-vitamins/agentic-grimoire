// captcha-helper: Neko's checkbox helper. The web gate counts runs by this marker.
// One human-like click on a captcha checkbox in the agent's own Neko tab.
// Pass this whole file as `code` to browser_run_code. It clicks at most once and reports
// what it saw; image grids, sliders and logins are left alone for the user.
async (page) => {
  const rand = (low, high) => low + Math.random() * (high - low);

  async function findTarget() {
    for (const frame of page.frames()) {
      const url = frame.url();
      if (/recaptcha\/(api2|enterprise)\/anchor/.test(url)) {
        const box = await frame.locator('#recaptcha-anchor').boundingBox().catch(() => null);
        if (box) return { widget: 'recaptcha', box, frame };
      }
      if (/hcaptcha\.com.*frame=checkbox/.test(url)) {
        const box = await frame.locator('#checkbox').boundingBox().catch(() => null);
        if (box) return { widget: 'hcaptcha', box, frame };
      }
      if (/challenges\.cloudflare\.com/.test(url)) {
        const element = await frame.frameElement().catch(() => null);
        const outer = element && (await element.boundingBox());
        // The Turnstile box sits in a closed shadow root; it is 30px in from the left.
        if (outer && outer.width > 0) {
          return { widget: 'turnstile', box: { x: outer.x + 18, y: outer.y + outer.height / 2 - 12, width: 24, height: 24 } };
        }
      }
    }
    const button = page.getByRole('button', { name: /verify you are human|i am human|i'm not a robot/i }).first();
    const box = await button.boundingBox({ timeout: 500 }).catch(() => null);
    return box ? { widget: 'button', box } : null;
  }

  async function humanMove(toX, toY) {
    const viewport = page.viewportSize() ?? { width: 1280, height: 720 };
    const fromX = rand(viewport.width * 0.3, viewport.width * 0.7);
    const fromY = rand(viewport.height * 0.6, viewport.height * 0.9);
    const bendX = (fromX + toX) / 2 + rand(-120, 120);
    const bendY = (fromY + toY) / 2 + rand(-80, 80);
    const steps = Math.round(rand(28, 45));
    await page.mouse.move(fromX, fromY);
    for (let i = 1; i <= steps; i++) {
      const t = 1 - (1 - i / steps) ** 3;
      const x = (1 - t) ** 2 * fromX + 2 * (1 - t) * t * bendX + t * t * toX;
      const y = (1 - t) ** 2 * fromY + 2 * (1 - t) * t * bendY + t * t * toY;
      await page.mouse.move(x + rand(-0.8, 0.8), y + rand(-0.8, 0.8));
      await page.waitForTimeout(rand(6, 18));
    }
    await page.mouse.move(toX, toY);
  }

  // The gate reads url and title from here when Neko leaves out its tab list.
  const report = async (fields) => ({ ...fields, url: page.url(), title: await page.title() });
  const target = await findTarget();
  if (!target) return report({ clicked: false, reason: 'no checkbox or verify button found; hand to the user' });
  const { box } = target;
  await humanMove(box.x + box.width * rand(0.35, 0.65), box.y + box.height * rand(0.35, 0.65));
  await page.waitForTimeout(rand(120, 350));
  await page.mouse.down();
  await page.waitForTimeout(rand(60, 140));
  await page.mouse.up();
  await page.waitForTimeout(5000);

  const imageGrid = page.frames().some((frame) => /recaptcha\/(api2|enterprise)\/bframe|hcaptcha\.com.*frame=challenge/.test(frame.url()))
    && (await page.locator('iframe[src*="bframe"], iframe[src*="frame=challenge"]').first().isVisible().catch(() => false));
  const ticked = target.widget === 'recaptcha'
    ? (await target.frame.locator('#recaptcha-anchor').getAttribute('aria-checked').catch(() => null)) === 'true'
    : null;
  return report({ clicked: true, widget: target.widget, ticked, imageGrid });
}
