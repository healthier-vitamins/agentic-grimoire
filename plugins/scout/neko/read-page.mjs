#!/usr/bin/env node
// One page read in Neko, for scripts whose plain readers could not open it.
// Usage: node read-page.mjs URL BLOCK_SIGNAL   (BLOCK_SIGNAL: the web gate's pattern for a block page)
// Prints {"text", "url"}, the text read after scrolling to the end at a person's pace, with its
// "show more" sections opened; or {"pdf": "<base64>", "url"} when the address holds a PDF.
//
// The page opens in a private window of its own, with no cookies: Neko's normal window holds the
// owner's signed-in accounts, and the address may come from a page or a caller that nobody vetted.
// Page visits to a private address are refused, on every redirect too. A page's own scripts are
// held back from the home network by Chrome, which asks for a permission this window never has.
// The caller paces it through the web gate, as web-facts does.

import dns from "node:dns/promises";
import net from "node:net";
import humanPace from "./human-pace.cjs";

const { REACTION_MS, SCREEN_PX, pause, scrollByHand } = humanPace;

const CDP = process.env.SCOUT_CDP ?? "http://127.0.0.1:9222"; // a test points it elsewhere
const WAIT_MS = 25_000; // a "checking your browser" page often lets Chrome through in 5 to 10 s
const POLL_MS = 750;
const MIN_TEXT_CHARS = 200; // less is a page still loading, or one with nothing to read
const LOGIN_WALL = /log ?in required|(log|sign) ?in to (continue|view|see)/i; // tested on a short page only
const SCROLL_MS = 70_000; // about 30 screens; an endless feed never stops growing
const MAX_SECTIONS_OPENED = 8;
const QUIET_SCROLLS = 3; // a section can take a second or two to arrive after it scrolls into view
const MAX_PDF_BYTES = 50 * 1024 * 1024;
const [url, blockSignal] = process.argv.slice(2);
const BLOCK_SIGNAL = new RegExp(blockSignal, "i");
const BLOCK_PAGE_MAX_CHARS = 3_000; // as in the web gate: a longer page only mentions a captcha

const NOT_PUBLIC = new net.BlockList();
for (const [network, bits] of [
  ["0.0.0.0", 8], ["10.0.0.0", 8], ["100.64.0.0", 10], ["127.0.0.0", 8], ["169.254.0.0", 16],
  ["172.16.0.0", 12], ["192.0.0.0", 24], ["192.0.2.0", 24], ["192.168.0.0", 16],
  ["198.18.0.0", 15], ["198.51.100.0", 24], ["203.0.113.0", 24], ["224.0.0.0", 3],
]) NOT_PUBLIC.addSubnet(network, bits, "ipv4");
const PUBLIC_IPV6 = new net.BlockList();
PUBLIC_IPV6.addSubnet("2000::", 3, "ipv6");
// Documentation addresses, and the ranges that can carry a private IPv4 address inside them.
for (const [network, bits] of [["2001:db8::", 32], ["2001::", 23], ["2002::", 16]])
  NOT_PUBLIC.addSubnet(network, bits, "ipv6");

function isPublicAddress(address) {
  const bare = address.replace(/^\[|\]$/g, "");
  if (net.isIPv4(bare)) return !NOT_PUBLIC.check(bare, "ipv4");
  return net.isIPv6(bare) && PUBLIC_IPV6.check(bare, "ipv6") && !NOT_PUBLIC.check(bare, "ipv6");
}

async function isPublicPage(address) {
  const { protocol, hostname } = new URL(address);
  if (protocol !== "http:" && protocol !== "https:") return false;
  const found = await dns.lookup(hostname.replace(/^\[|\]$/g, ""), { all: true }).catch(() => []);
  return found.length > 0 && found.every((entry) => isPublicAddress(entry.address));
}

// `send` runs a DevTools command; `on` handles one kind of event.
async function connectToBrowser() {
  const { webSocketDebuggerUrl } = await (await fetch(`${CDP}/json/version`)).json();
  const socket = new WebSocket(webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = () => reject(new Error("could not connect to Neko"));
  });
  let lastId = 0;
  const pending = new Map();
  const handlers = new Map();
  socket.onmessage = (message) => {
    const reply = JSON.parse(message.data);
    if (reply.method) return handlers.get(reply.method)?.(reply.params);
    const { resolve, reject } = pending.get(reply.id);
    pending.delete(reply.id);
    if (reply.error) reject(new Error(reply.error.message));
    else resolve(reply.result);
  };
  return {
    on: (event, handler) => handlers.set(event, handler),
    send: (method, params = {}, sessionId = undefined) =>
      new Promise((resolve, reject) => {
        const id = ++lastId;
        pending.set(id, { resolve, reject });
        socket.send(JSON.stringify({ id, method, params, sessionId }));
      }),
  };
}

const READ_PAGE = `({
  text: document.body?.innerText ?? "",
  isLoaded: document.readyState === "complete",
  isPdf: document.contentType === "application/pdf",
  url: location.href,
})`;

// Reviews and listings often load only when they scroll into view, and a map's results scroll in
// a panel of their own. Panels on screen go first: once the page moves on, they are out of view.
// True when something moved.
const scrollDown = (pixels) => `(() => {
  const moveDown = (box) => {
    const before = box.scrollTop;
    box.scrollBy({ top: ${pixels}, behavior: "instant" });
    return box.scrollTop > before;
  };
  let hasMoved = false;
  for (const panel of document.querySelectorAll("body *")) {
    if (panel.clientHeight < 200 || panel.scrollHeight <= panel.clientHeight) continue;
    const { top, bottom } = panel.getBoundingClientRect();
    const isOnScreen = top < innerHeight && bottom > 0;
    if (isOnScreen && /auto|scroll/.test(getComputedStyle(panel).overflowY) && moveDown(panel)) hasMoved = true;
  }
  return hasMoved || moveDown(document.scrollingElement);
})()`;

// Clicks the next "Show more" on screen, and answers whether there was one. Only a button that says
// it shows more of this page counts: a link would leave the page, and a form's button would send it.
const OPEN_NEXT_SECTION = `(() => {
  const opensMore = /^(show|read|see|view|load)\\b.*\\b(more|all|full)\\b|^(more|expand)\\b/i;
  for (const button of document.querySelectorAll("button, [role=button], summary")) {
    if (button.dataset.scoutOpened || button.closest("a, form")) continue;
    const { top, bottom, height } = button.getBoundingClientRect();
    const isOnScreen = height > 0 && top >= 0 && bottom <= innerHeight;
    const isClosedSection = button.matches("details:not([open]) > summary");
    if (!isOnScreen || !(isClosedSection || opensMore.test(button.innerText.trim()))) continue;
    button.dataset.scoutOpened = "true";
    button.click();
    return true;
  }
  return false;
})()`;

// Chrome shows a PDF in a viewer with no text to read, so the page downloads its own address again.
const READ_PDF = `(async () => {
  const response = await fetch(location.href);
  const file = await response.blob();
  if (!response.ok || file.size > ${MAX_PDF_BYTES}) return null;
  const reader = new FileReader();
  await new Promise((resolve) => { reader.onload = resolve; reader.readAsDataURL(file); });
  return reader.result.split(",")[1];
})()`;

function isBlockPage(text) {
  return text.length <= BLOCK_PAGE_MAX_CHARS && BLOCK_SIGNAL.test(text);
}

// The page's text once scrolling brings no more of it. A feed that drops its first rows, or a page
// that turns into a login form on the way, must not replace what was already read: the longest wins.
async function scrolledText(evaluate, firstText) {
  const deadline = Date.now() + SCROLL_MS;
  let longest = firstText;
  let lastText = firstText;
  let quietScrolls = 0;
  let sectionsOpened = 0;
  while (quietScrolls < QUIET_SCROLLS && Date.now() < deadline) {
    while (sectionsOpened < MAX_SECTIONS_OPENED && (await evaluate(OPEN_NEXT_SECTION).catch(() => false))) {
      sectionsOpened++;
      await pause(REACTION_MS);
    }
    const hasMoved = await scrollByHand(SCREEN_PX, (pixels) => evaluate(scrollDown(pixels)).catch(() => false));
    const page = await evaluate(READ_PAGE).catch(() => null);
    const text = page?.text ?? lastText;
    quietScrolls = hasMoved || text !== lastText ? 0 : quietScrolls + 1;
    lastText = text;
    if (text.length > longest.length) longest = text;
  }
  return longest;
}

function refuseLoginWall(text) {
  if (text.length <= BLOCK_PAGE_MAX_CHARS && LOGIN_WALL.test(text)) throw new Error("the site asks a visitor to sign in");
}

async function readPage(browser, browserContextId) {
  const { targetId } = await browser.send("Target.createTarget", { url: "about:blank", browserContextId, background: true });
  const { sessionId } = await browser.send("Target.attachToTarget", { targetId, flatten: true });
  const send = (method, params) => browser.send(method, params, sessionId);
  const evaluate = async (expression) => {
    const { result } = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    return result.value;
  };

  let refusedHost = null;
  browser.on("Fetch.requestPaused", async ({ requestId, request, frameId }) => {
    if (await isPublicPage(request.url)) return send("Fetch.continueRequest", { requestId }).catch(() => {}); // the page moved on
    // An ad whose address is dead or private loses only its own frame. A page's id is its main frame's.
    if (frameId === targetId) refusedHost = new URL(request.url).host;
    return send("Fetch.failRequest", { requestId, errorReason: "AddressUnreachable" }).catch(() => {});
  });
  // The name may answer Chrome with another address than it gave the check above. In a frame too this
  // ends the read: a page can copy text out of a frame that shares its name.
  browser.on("Network.responseReceived", ({ type, response }) => {
    if (type === "Document" && response.remoteIPAddress && !isPublicAddress(response.remoteIPAddress))
      refusedHost = new URL(response.url).host;
  });
  // Chrome holds back what loads on scroll in a window it takes for hidden, and this one is in the background.
  await send("Emulation.setFocusEmulationEnabled", { enabled: true });
  await send("Network.enable");
  await send("Fetch.enable", { patterns: [{ urlPattern: "*", resourceType: "Document" }] });

  const deadline = Date.now() + WAIT_MS;
  const opened = send("Page.navigate", { url }).then(({ errorText }) => errorText);
  let failure = null;
  opened.then((errorText) => (failure = errorText ?? null), () => {});
  let lastText = null;
  while (Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    if (refusedHost) throw new Error(`${refusedHost} is a private address, or has none`);
    if (failure) throw new Error(failure);
    // A page that is moving to the next one has nothing to answer with; ask again.
    const page = await evaluate(READ_PAGE).catch(() => null);
    if (!page || page.url === "about:blank") continue;
    if (page.isPdf) {
      const pdf = await evaluate(READ_PDF);
      if (!pdf) throw new Error("the PDF did not download, or is over 50 MB");
      return { pdf, url: page.url };
    }
    const hasSettled = page.isLoaded && page.text === lastText;
    lastText = page.text;
    if (hasSettled) refuseLoginWall(page.text);
    if (hasSettled && page.text.length >= MIN_TEXT_CHARS && !isBlockPage(page.text)) {
      const text = await scrolledText(evaluate, page.text);
      if (refusedHost) break; // the page moved to a private address while it scrolled
      return { text, url: page.url };
    }
  }
  if (refusedHost) throw new Error(`${refusedHost} is a private address, or has none`);
  if (lastText && isBlockPage(lastText)) throw new Error("the site showed a challenge or a block page");
  if (lastText && lastText.length >= MIN_TEXT_CHARS) return { text: lastText, url };
  throw new Error("the page showed no text");
}

try {
  if (!(await isPublicPage(url))) throw new Error(`${new URL(url).host} is a private address, or has none`);
  const browser = await connectToBrowser();
  const { browserContextId } = await browser.send("Target.createBrowserContext", { disposeOnDetach: true });
  try {
    await browser.send("Browser.setDownloadBehavior", { behavior: "deny", browserContextId });
    console.log(JSON.stringify(await readPage(browser, browserContextId)));
  } finally {
    await browser.send("Target.disposeBrowserContext", { browserContextId });
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
process.stdout.write("", () => process.exit());
