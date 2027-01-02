#!/usr/bin/env node
// Holds every top-level page load in the tabs one browser_run_code script drives, and
// lets it go only when web_gate.py admits it, as if it were a browser_navigate. The
// script's first lines (added by web_gate.py) POST its tab's target id to /own here;
// popups that tab opens are the script's too. Its page.goto asks at /admit before it sends
// anything, so only loads that start another way (a click, a popup) are held in Chrome. Other tabs (the user's, other agents')
// are never held, so several drivers can share Neko.
// Started and stopped by web_gate.py (before_run_code, stop_warden); see the section
// "page loads inside a browser_run_code script" there.
//
// Usage: node neko_warden.mjs TOOL_USE_ID SESSION_ID FOLDER
// Writes its port to FOLDER/TOOL_USE_ID.ready once it listens, and appends refusals and
// challenge messages to FOLDER/TOOL_USE_ID.notes for the PostToolUse hook.
// Pattern: Interceptor over CDP Fetch on Document requests. Like the gate, any error
// lets the page go (fail open); when this process exits, Chrome releases held loads.

import { execFile } from "node:child_process";
import { appendFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const [toolUseId, sessionId, folder] = process.argv.slice(2);
const GATE = path.join(path.dirname(fileURLToPath(import.meta.url)), "web_gate.py");
const CDP = "http://127.0.0.1:9222";
const LIFETIME_MS = 2 * 60 * 60 * 1000;
const NOTE_END = "\n<<end of note>>\n";
const PAGE_TEXT_CHARS = 5000;
const STALL_MS = 30_000;

const pageTargets = new Map(); // CDP session id -> the page's target id (= its main frame id)
const ownSessions = new Set(); // sessions of the tabs this script drives
const ownTargets = new Set(); // their target ids, to recognise their popups
const askedAhead = new Map(); // address -> { ticket, refusal } the gate gave at /admit, for its next load
const ticketByLoad = new Map(); // Fetch networkId -> the gate ticket of that page load
const stallTimers = new Map(); // CDP session -> timer that stops its page load if no response comes
let loadsSeen = 0;
let stoppedBy = null; // a challenge stops every later load in this run

const version = await (await fetch(`${CDP}/json/version`)).json();
const socket = new WebSocket(version.webSocketDebuggerUrl);
let lastId = 0;
const replies = new Map();

function send(method, params = {}, sessionId) {
  const id = ++lastId;
  socket.send(JSON.stringify({ id, method, params, sessionId }));
  return new Promise((resolve) => replies.set(id, resolve));
}

function askGate(args, input = "") {
  return new Promise((resolve) => {
    const child = execFile(path.join(path.dirname(GATE), "run"), [GATE, ...args], (error, stdout) => {
      try {
        resolve(error ? {} : JSON.parse(stdout));
      } catch {
        resolve({});
      }
    });
    child.stdin.end(input);
  });
}

function leaveNote(message) {
  appendFileSync(path.join(folder, `${toolUseId}.notes`), message + NOTE_END);
}

async function holdLoadsIn(session) {
  ownSessions.add(session);
  ownTargets.add(pageTargets.get(session));
  // A service worker answers page loads inside its scope (all of www.google.com/maps)
  // without a network request, so nothing would reach Fetch. Chrome drops the bypass
  // when this process disconnects.
  await send("Network.enable", {}, session);
  await send("Network.setBypassServiceWorker", { bypass: true }, session);
  await send("Fetch.enable", {
    patterns: [
      { resourceType: "Document", requestStage: "Request" },
      { resourceType: "Document", requestStage: "Response" },
    ],
  }, session);
}

async function watchTarget({ sessionId: session, targetInfo, waitingForDebugger }) {
  if (targetInfo.type === "page") {
    pageTargets.set(session, targetInfo.targetId);
    if (ownTargets.has(targetInfo.openerId)) await holdLoadsIn(session); // the script's popup
  }
  if (waitingForDebugger) await send("Runtime.runIfWaitingForDebugger", {}, session);
  if (targetInfo.type !== "page") await send("Target.detachFromTarget", { sessionId: session });
}

async function claimTab(targetId) {
  for (const [session, pageTarget] of pageTargets) {
    if (pageTarget === targetId) await holdLoadsIn(session);
  }
}

// With the service worker bypass on, a redirect into a worker's scope (maps.google.com/?cid=
// to www.google.com/maps) restarts the request, and Chrome never answers the restart. The
// script's goto then hangs, and the MCP server with it, until the 30-minute tool timeout.
function watchForStall(session, url) {
  clearTimeout(stallTimers.get(session));
  stallTimers.set(session, setTimeout(() => {
    stallTimers.delete(session);
    leaveNote(`A page load in this script got no response ${STALL_MS / 1000} s after the web gate let it go (${url}), so the gate stopped it (the goto fails with ERR_ABORTED). A redirect into a service worker's scope causes this, such as maps.google.com/?cid= to www.google.com/maps. Open the final URL directly.`);
    send("Page.stopLoading", {}, session);
  }, STALL_MS));
}

function endStallWatch(session) {
  clearTimeout(stallTimers.get(session));
  stallTimers.delete(session);
}

async function askForTurn(url) {
  const ticket = `${toolUseId}#${++loadsSeen}`;
  const { refusal } = await askGate(["admit", url, ticket, sessionId]);
  return { ticket, refusal };
}

async function askAhead(address) {
  if (stoppedBy || !URL.canParse(address)) return; // the load itself fails, and says why
  const url = new URL(address);
  url.hash = ""; // Chrome reports the request without it
  askedAhead.set(url.href, await askForTurn(url.href));
}

async function onRequest(session, paused) {
  const url = paused.request.url;
  const loadId = paused.networkId ?? paused.requestId; // redirects keep the networkId
  if (stoppedBy) {
    return send("Fetch.failRequest", { requestId: paused.requestId, errorReason: "BlockedByClient" }, session);
  }
  if (!ticketByLoad.has(loadId)) {
    const { ticket, refusal } = askedAhead.get(url) ?? (await askForTurn(url));
    askedAhead.delete(url);
    ticketByLoad.set(loadId, ticket);
    if (refusal) {
      leaveNote(`The web gate refused a page load in this script (${url}): ${refusal}`);
      return send("Fetch.failRequest", { requestId: paused.requestId, errorReason: "BlockedByClient" }, session);
    }
  }
  watchForStall(session, url);
  return send("Fetch.continueRequest", { requestId: paused.requestId }, session);
}

async function onResponse(session, paused) {
  endStallWatch(session);
  const status = paused.responseStatusCode;
  const ticket = ticketByLoad.get(paused.networkId ?? paused.requestId) ?? `${toolUseId}#${++loadsSeen}`;
  if (status >= 300 && status < 400) {
    return send("Fetch.continueRequest", { requestId: paused.requestId }, session);
  }
  const body = (await send("Fetch.getResponseBody", { requestId: paused.requestId }, session)).result;
  const html = !body ? "" : body.base64Encoded ? Buffer.from(body.body, "base64").toString() : body.body;
  const title = (html.match(/<title[^>]*>([^<]*)/i)?.[1] ?? "").trim();
  const text = html
    .replace(/<(script|style)[\s\S]*?<\/\1>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, PAGE_TEXT_CHARS);
  const { handover } = await askGate(["loaded", paused.request.url, ticket, sessionId, title], text);
  await send("Fetch.continueRequest", { requestId: paused.requestId }, session);
  if (handover && !stoppedBy) {
    stoppedBy = paused.request.url;
    leaveNote(`${handover} The web gate stopped this script's later page loads (they fail with ERR_BLOCKED_BY_CLIENT).`);
  }
}

async function onPaused(session, paused) {
  const isTopLevelPage = paused.frameId === pageTargets.get(session);
  if (!isTopLevelPage) {
    return send("Fetch.continueRequest", { requestId: paused.requestId }, session);
  }
  const atResponse = paused.responseStatusCode !== undefined || paused.responseErrorReason !== undefined;
  return atResponse ? onResponse(session, paused) : onRequest(session, paused);
}

socket.onmessage = ({ data }) => {
  const message = JSON.parse(data);
  if (message.id) {
    replies.get(message.id)?.(message);
    replies.delete(message.id);
    return;
  }
  const work =
    message.method === "Target.attachedToTarget" ? watchTarget(message.params)
    : message.method === "Target.detachedFromTarget"
      ? Promise.resolve(pageTargets.delete(message.params.sessionId) && ownSessions.delete(message.params.sessionId))
    : message.method === "Fetch.requestPaused" ? onPaused(message.sessionId, message.params)
    : message.method === "Network.loadingFailed" && message.params.type === "Document"
      ? Promise.resolve(endStallWatch(message.sessionId))
    : null;
  work?.catch((error) => process.stderr.write(`${error.stack}\n`));
};
socket.onclose = () => process.exit(0);
const server = createServer((request, response) => {
  let body = "";
  request.on("data", (chunk) => (body += chunk));
  request.on("end", async () => {
    if (request.url === "/own") await claimTab(body.trim());
    if (request.url === "/admit") await askAhead(body);
    response.end("ok");
  });
});
socket.onopen = async () => {
  await send("Target.setAutoAttach", { autoAttach: true, waitForDebuggerOnStart: true, flatten: true });
  server.listen(0, "127.0.0.1", () => {
    writeFileSync(path.join(folder, `${toolUseId}.ready`), String(server.address().port));
  });
};
process.on("SIGTERM", () => socket.close());
server.unref();
setTimeout(() => socket.close(), LIFETIME_MS).unref();
