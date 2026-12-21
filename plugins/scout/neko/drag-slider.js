// captcha-helper: Neko's slider helper. The web gate counts runs by this marker.
// One human-like drag on a slide-the-piece captcha in the agent's own Neko tab.
// Pass this whole file as `code` to browser_run_code. It finds the gap by matching the
// piece's outline against the background's edges, drags once, and reports what it did.
// Picture grids, text puzzles and logins are left alone for the user.
async (page) => {
  const rand = (low, high) => low + Math.random() * (high - low);
  const WIDGETS = [
    { name: 'geetest4', background: '.geetest_bg', piece: '.geetest_slice_bg', handle: '.geetest_btn', passed: '.geetest_lock_success, .geetest_success_box:visible' },
    { name: 'geetest3', background: 'canvas.geetest_canvas_bg', piece: 'canvas.geetest_canvas_slice', handle: '.geetest_slider_button', passed: '.geetest_success_radar_tip_content:visible' },
    { name: 'lab', background: '#background', piece: '#piece', handle: '#handle', passed: 'body[data-verdict=pass]' },
  ];

  async function findWidget() {
    for (const frame of page.frames()) {
      for (const widget of WIDGETS) {
        const parts = {};
        for (const role of ['background', 'piece', 'handle']) {
          const locator = frame.locator(widget[role]).first();
          const box = await locator.boundingBox({ timeout: 300 }).catch(() => null);
          if (!box || box.width === 0) break;
          parts[role] = { locator, box };
        }
        if (parts.handle) return { ...widget, frame, parts };
      }
    }
    return null;
  }

  // An <img> src, a canvas, or a CSS background image, as a data URL the page can decode.
  async function imageOf(locator) {
    const source = await locator.evaluate((element) => {
      if (element instanceof HTMLCanvasElement) {
        try { return element.toDataURL(); } catch { return null; }
      }
      if (element instanceof HTMLImageElement) return element.currentSrc || element.src;
      const match = getComputedStyle(element).backgroundImage.match(/url\("?(.*?)"?\)/);
      return match ? new URL(match[1], document.baseURI).href : null;
    });
    if (!source || source.startsWith('data:')) return source;
    const response = await page.request.get(source);
    if (!response.ok()) return null;
    const type = response.headers()['content-type'] || 'image/png';
    return `data:${type};base64,${(await response.body()).toString('base64')}`;
  }

  // Runs in the page: the background x (natural pixels) where the piece's outline lands
  // on the strongest edges, and the piece's opaque bounds.
  function locateGap({ backgroundUrl, pieceUrl, pieceTopShown, backgroundHeightShown }) {
    const load = (url) => new Promise((resolve, reject) => {
      const image = new Image();
      image.onload = () => resolve(image);
      image.onerror = reject;
      image.src = url;
    });
    const pixelsOf = (image) => {
      const canvas = document.createElement('canvas');
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      const context = canvas.getContext('2d');
      context.drawImage(image, 0, 0);
      return context.getImageData(0, 0, canvas.width, canvas.height);
    };
    return Promise.all([load(backgroundUrl), load(pieceUrl)]).then(([backgroundImage, pieceImage]) => {
      const background = pixelsOf(backgroundImage);
      const piece = pixelsOf(pieceImage);
      const opaque = (x, y) => x >= 0 && y >= 0 && x < piece.width && y < piece.height && piece.data[(y * piece.width + x) * 4 + 3] > 128;
      const outline = [];
      let left = piece.width, top = piece.height, right = 0, bottom = 0;
      for (let y = 0; y < piece.height; y++) {
        for (let x = 0; x < piece.width; x++) {
          if (!opaque(x, y)) continue;
          left = Math.min(left, x); right = Math.max(right, x);
          top = Math.min(top, y); bottom = Math.max(bottom, y);
          if (!opaque(x - 1, y) || !opaque(x + 1, y) || !opaque(x, y - 1) || !opaque(x, y + 1)) outline.push([x, y]);
        }
      }
      const gray = (x, y) => {
        const i = (y * background.width + x) * 4;
        return 0.299 * background.data[i] + 0.587 * background.data[i + 1] + 0.114 * background.data[i + 2];
      };
      const edge = (x, y) => {
        if (x < 1 || y < 1 || x >= background.width - 1 || y >= background.height - 1) return 0;
        const gx = gray(x + 1, y) - gray(x - 1, y);
        const gy = gray(x, y + 1) - gray(x, y - 1);
        return Math.hypot(gx, gy);
      };
      // A full-height piece strip already carries its row; a small piece image sits where it is shown.
      const rowOffset = piece.height >= background.height * 0.9 ? 0 : Math.round(pieceTopShown * background.height / backgroundHeightShown);
      const scores = [];
      for (let shift = -left; shift + right < background.width; shift++) {
        let total = 0;
        for (const [x, y] of outline) total += edge(x + shift, y + rowOffset);
        scores.push([shift + left, total / outline.length]);
      }
      scores.sort((a, b) => b[1] - a[1]);
      const best = scores[0];
      const runnerUp = scores.find(([x]) => Math.abs(x - best[0]) > (right - left) / 2) ?? [null, 0];
      return {
        gapLeft: best[0],
        pieceLeft: left,
        confidence: runnerUp[1] ? +(best[1] / runnerUp[1]).toFixed(2) : null,
        backgroundWidth: background.width,
        backgroundHeight: background.height,
        pieceHeight: piece.height,
      };
    });
  }

  // Ease out toward the target, then settle with small corrections read off the piece.
  async function humanDrag(handleBox, pieceLocator, pieceTargetX) {
    const startX = handleBox.x + handleBox.width * rand(0.35, 0.65);
    const startY = handleBox.y + handleBox.height * rand(0.35, 0.65);
    const pieceStartX = (await pieceLocator.boundingBox()).x;
    const distance = pieceTargetX - pieceStartX;
    await page.mouse.move(startX - rand(40, 90), startY + rand(20, 60));
    await page.mouse.move(startX, startY, { steps: Math.round(rand(8, 14)) });
    await page.waitForTimeout(rand(120, 300));
    await page.mouse.down();
    const overshoot = rand(2, 6);
    const steps = Math.round(rand(35, 50));
    let x = startX, y = startY;
    for (let i = 1; i <= steps; i++) {
      const eased = 1 - (1 - i / steps) ** 3;
      x = startX + eased * (distance + overshoot);
      y = startY + Math.sin(i / 6) * rand(0.5, 1.5) + rand(-0.6, 0.6);
      await page.mouse.move(x, y);
      await page.waitForTimeout(rand(8, 22));
    }
    let error = 0;
    for (let correction = 0; correction < 6; correction++) {
      error = pieceTargetX - (await pieceLocator.boundingBox()).x;
      if (Math.abs(error) <= 1) break;
      x += error * rand(0.7, 1.0);
      await page.mouse.move(x, y + rand(-0.5, 0.5), { steps: Math.round(rand(3, 6)) });
      await page.waitForTimeout(rand(30, 70));
    }
    await page.waitForTimeout(rand(80, 200));
    await page.mouse.up();
    return { distance: Math.round(distance), finalError: Math.round(error * 10) / 10, steps };
  }

  // The gate reads url and title from here when Neko leaves out its tab list.
  const report = async (fields) => ({ ...fields, url: page.url(), title: await page.title() });
  const startedAt = Date.now();
  const widget = await findWidget();
  if (!widget) return report({ dragged: false, reason: 'no known slider found; hand to the user' });
  const { background, piece, handle } = widget.parts;
  if (!background || !piece) return report({ dragged: false, widget: widget.name, reason: 'slider found but not its images' });
  const [backgroundUrl, pieceUrl] = await Promise.all([imageOf(background.locator), imageOf(piece.locator)]);
  if (!backgroundUrl || !pieceUrl) return report({ dragged: false, widget: widget.name, reason: 'could not read the slider images' });
  const gap = await page.evaluate(locateGap, {
    backgroundUrl,
    pieceUrl,
    pieceTopShown: piece.box.y - background.box.y,
    backgroundHeightShown: background.box.height,
  });
  const scale = background.box.width / gap.backgroundWidth;
  const pieceTargetX = background.box.x + (gap.gapLeft - gap.pieceLeft) * scale;
  const drag = await humanDrag(handle.box, piece.locator, pieceTargetX);
  await page.waitForTimeout(2500);
  const passed = await widget.frame.locator(widget.passed).first().isVisible().catch(() => false);
  return report({
    dragged: true,
    widget: widget.name,
    gapLeft: gap.gapLeft,
    confidence: gap.confidence,
    ...drag,
    passed,
    ms: Date.now() - startedAt,
  });
}
