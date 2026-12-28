#!/usr/bin/env node
// One Google search in Neko, in a tab of its own, for scripts that can't use the MCP tools.
// Usage: node google-search.mjs URL [HITS]   (a https://www.google.com/search?q=... URL; 5 hits by default)
// Prints {"hits": [{"title", "url", "snippet"}], "url", "title"}; or, when Google shows a
// challenge, {"challenge": true, "url", "title"} and leaves that tab open for the user to
// solve in the Neko viewer, as ~/.claude/rules/web-access.md asks. Otherwise it closes its tab.
// The caller paces it through the web gate (web-facts does: it is a Google search there).
// Results are read with the selector from web-access.md ("#rso a:has(h3)").

const CDP = "http://127.0.0.1:9222";
const HITS = Number(process.argv[3] ?? 5);
const WAIT_MS = 20_000;
const UNWRAP_BUDGET_MS = 15_000; // for all wrapped links together; web-facts allows 45 s in all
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

const target = await (await fetch(`${CDP}/json/new?${encodeURI(url)}`, { method: "PUT" })).json();
const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.onopen = resolve;
  socket.onerror = () => reject(new Error("could not connect to the new tab"));
});
let lastId = 0;
const pending = new Map();
let onPaused = null; // the handler for Fetch.requestPaused while a link is being resolved
socket.onmessage = (message) => {
  const reply = JSON.parse(message.data);
  if (reply.method === "Fetch.requestPaused") return onPaused?.(reply.params);
  pending.get(reply.id)?.(reply);
  pending.delete(reply.id);
};
const send = (method, params = {}) =>
  new Promise((resolve) => {
    const id = ++lastId;
    pending.set(id, resolve);
    socket.send(JSON.stringify({ id, method, params }));
  });
const evaluate = async (expression) =>
  (await send("Runtime.evaluate", { expression, returnByValue: true })).result?.result?.value ?? null;

// A signed-out Chrome gets each result as https://www.google.com/goto?url=<opaque token>, and the
// page's address arrives only as that link's redirect (outside the browser Google answers it with a
// "Verifying your request" page). So this tab opens the link, lets Google's own pages through, and
// stops the first request that leaves Google: its URL is the result's, and that site is never loaded.
// Example: /goto?url=CAESYAHE... becomes the project's own page, such as its code repository.
const GOOGLE_HOST = /^https:\/\/([a-z0-9-]+\.)*google\.(com|[a-z]{2,3})(\.[a-z]{2})?\//;
async function unwrap(link, deadline) {
  if (!/^https:\/\/www\.google\.(com|[a-z]{2,3})(\.[a-z]{2})?\/goto\?/.test(link)) return link;
  if (Date.now() >= deadline) return link;
  const resolved = new Promise((resolve) => {
    const timer = setTimeout(() => resolve(link), deadline - Date.now());
    onPaused = ({ requestId, request }) => {
      if (GOOGLE_HOST.test(request.url)) return send("Fetch.continueRequest", { requestId });
      clearTimeout(timer);
      send("Fetch.failRequest", { requestId, errorReason: "Aborted" });
      resolve(request.url);
    };
  });
  await send("Page.navigate", { url: link });
  const address = await resolved;
  onPaused = null;
  return address;
}

let page = null;
for (const started = Date.now(); !page && Date.now() - started < WAIT_MS; ) {
  await new Promise((resolve) => setTimeout(resolve, 500));
  page = await evaluate(READ_PAGE);
}
if (page?.challenge) {
  socket.close();
  console.log(JSON.stringify({ challenge: true, url: page.url, title: page.title }));
} else {
  if (!page) {
    socket.close();
    await fetch(`${CDP}/json/close/${target.id}`);
    console.error("Google results did not load in 20 s");
    process.exit(1);
  }
  const hits = [];
  try {
    await send("Fetch.enable", { patterns: [{ urlPattern: "*", resourceType: "Document" }] });
    const deadline = Date.now() + UNWRAP_BUDGET_MS;
    for (const hit of page.hits) hits.push({ ...hit, url: await unwrap(hit.url, deadline) });
  } finally {
    socket.close();
    await fetch(`${CDP}/json/close/${target.id}`);
  }
  console.log(JSON.stringify({ hits, url: page.url, title: page.title }));
}
process.exit(0);
