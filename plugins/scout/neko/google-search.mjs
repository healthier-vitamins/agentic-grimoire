#!/usr/bin/env node
// One Google search in Neko, in a tab of its own, for scripts that can't use the MCP tools.
// Usage: node google-search.mjs URL [HITS]   (a https://www.google.com/search?q=... URL; 5 hits by default)
// Prints {"hits": [{"title", "url", "snippet"}], "url", "title"}; or, when Google shows a
// challenge, {"challenge": true, "url", "title"} and leaves that tab open for the user to
// solve in the Neko viewer, as ~/.claude/rules/web-access.md asks. Otherwise it closes its tab.
// The caller paces it through the web gate (web-facts does: it is a Google search there).
// Results are read with the selector from web-access.md ("#rso a:has(h3)").

const CDP = process.env.SCOUT_CDP ?? "http://127.0.0.1:9222"; // a test points it elsewhere
const HITS = Number(process.argv[3] ?? 5);
const WAIT_MS = 20_000;
const UNWRAP_BUDGET_MS = 15_000; // for all wrapped links together; web-facts allows 45 s in all
const UNWRAP_LINK_MS = 5_000; // for one link, so a stuck one leaves time for the others
const UNWRAP_TABS = 3; // links resolved at once
const url = process.argv[2];

const READ_PAGE = `(() => {
  const challenge = location.pathname.startsWith("/sorry") || !!document.querySelector("form#captcha-form, iframe[src*='recaptcha']")
    || /unusual traffic/i.test(document.body?.innerText ?? "");
  const results = document.querySelector("#rso");
  if (!challenge && (document.readyState !== "complete" || !results) && !/did not match any documents/i.test(document.body?.innerText ?? "")) return null;
  const hits = [...document.querySelectorAll("#rso a:has(h3)")].slice(0, ${HITS}).map(a => ({
    title: a.querySelector("h3").innerText,
    url: a.href,
    snippet: (a.closest(".MjjYud, .g")?.innerText ?? "").replace(/\\s+/g, " ").slice(-300),
  }));
  return { challenge, hits, url: location.href, title: document.title };
})()`;

// A new tab at `address`: `send` runs a DevTools command in it, and `onPaused` handles each page
// request that Fetch holds there.
async function openTab(address) {
  const target = await (await fetch(`${CDP}/json/new?${encodeURI(address)}`, { method: "PUT" })).json();
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = () => reject(new Error("could not connect to the new tab"));
  });
  let lastId = 0;
  const pending = new Map();
  const tab = {
    id: target.id, // also the id of its main frame
    onPaused: null,
    send: (method, params = {}) =>
      new Promise((resolve) => {
        const id = ++lastId;
        pending.set(id, resolve);
        socket.send(JSON.stringify({ id, method, params }));
      }),
    leave: () => socket.close(),
    close: async () => {
      socket.close();
      await fetch(`${CDP}/json/close/${target.id}`);
    },
  };
  socket.onmessage = (message) => {
    const reply = JSON.parse(message.data);
    if (reply.method === "Fetch.requestPaused") return tab.onPaused?.(reply.params);
    pending.get(reply.id)?.(reply);
    pending.delete(reply.id);
  };
  return tab;
}

// A signed-out Chrome gets each result as https://www.google.com/goto?url=<opaque token>, and the
// page's address arrives only as that link's redirect (outside the browser Google answers it with a
// "Verifying your request" page). So this tab opens the link, lets Google's own pages through, and
// stops the first request that leaves Google: its URL is the result's, and that site is never loaded.
// Example: /goto?url=CAESYAHE... becomes the project's own page, such as its code repository.
const GOOGLE_HOST = /^https:\/\/([a-z0-9-]+\.)*google\.(com|[a-z]{2,3})(\.[a-z]{2})?\//;
const WRAPPED_LINK = /^https:\/\/www\.google\.(com|[a-z]{2,3})(\.[a-z]{2})?\/goto\?/;
async function unwrap(tab, link, deadline) {
  const patience = Math.min(UNWRAP_LINK_MS, deadline - Date.now());
  if (patience <= 0) return link;
  let hasStarted = false; // until this link's own request shows, a pause belongs to the one before
  const resolved = new Promise((resolve) => {
    const timer = setTimeout(() => resolve(link), patience);
    tab.onPaused = ({ requestId, request, frameId }) => {
      const abort = () => tab.send("Fetch.failRequest", { requestId, errorReason: "Aborted" });
      const isThePage = frameId === tab.id; // not an ad or a check in a frame inside it
      if (isThePage && request.url === link.split("#")[0]) hasStarted = true;
      if (!hasStarted) return abort();
      if (GOOGLE_HOST.test(request.url)) return tab.send("Fetch.continueRequest", { requestId });
      abort();
      if (!isThePage) return;
      clearTimeout(timer);
      resolve(request.url);
    };
  });
  tab.send("Page.navigate", { url: link }); // not awaited: it answers only once Google has
  const address = await resolved;
  tab.onPaused = null;
  return address;
}

// Puts the real address in each wrapped hit, a few tabs at a time. A link that got stuck goes to
// the back of the line for one more try.
async function unwrapAll(hits, searchTab) {
  const waiting = hits.filter((hit) => WRAPPED_LINK.test(hit.url));
  const deadline = Date.now() + UNWRAP_BUDGET_MS;
  const triedOnce = new Set();
  const work = async (tab) => {
    await tab.send("Fetch.enable", { patterns: [{ urlPattern: "*", resourceType: "Document" }] });
    for (let hit; (hit = waiting.shift()); ) {
      hit.url = await unwrap(tab, hit.url, deadline);
      if (WRAPPED_LINK.test(hit.url) && !triedOnce.has(hit)) waiting.push(hit);
      triedOnce.add(hit);
    }
  };
  const helpers = [];
  try {
    while (helpers.length + 1 < Math.min(UNWRAP_TABS, waiting.length)) helpers.push(await openTab("about:blank"));
    await Promise.all([searchTab, ...helpers].map(work));
  } finally {
    for (const tab of helpers) await tab.close();
  }
}

const tab = await openTab(url);
let page = null;
for (const started = Date.now(); !page && Date.now() - started < WAIT_MS; ) {
  await new Promise((resolve) => setTimeout(resolve, 500));
  const answer = await tab.send("Runtime.evaluate", { expression: READ_PAGE, returnByValue: true });
  page = answer.result?.result?.value ?? null;
}
if (page?.challenge) {
  tab.leave();
  console.log(JSON.stringify({ challenge: true, url: page.url, title: page.title }));
  process.exit(0);
}
if (!page) {
  await tab.close();
  console.error("Google results did not load in 20 s");
  process.exit(1);
}
try {
  await unwrapAll(page.hits, tab);
} finally {
  await tab.close();
}
// A link still wrapped opens nowhere but in this browser, so it is no source to cite or read.
const hits = page.hits.filter((hit) => !WRAPPED_LINK.test(hit.url));
if (page.hits.length && !hits.length) {
  console.error("Google's result links did not resolve");
  process.exit(1);
}
console.log(JSON.stringify({ hits, url: page.url, title: page.title }));
process.exit(0);
