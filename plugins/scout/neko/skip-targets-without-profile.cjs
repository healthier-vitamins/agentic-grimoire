// Loaded into the neko-browser connector by bin/neko-mcp (node --require), before patchright.
//
// Chrome can list a target with no browserContextId (the profile it belongs to). Seen 2026-12-31:
// the service worker of Chrome's built-in Google Meet extension had died, and stayed listed.
// patchright-core 1.58.2, which patchright-mcp 0.0.68 pins, asserts on that id for every target it
// is attached to, so one such target killed each new connector on its first tool call ("Connection
// closed"). This detaches from the target and carries on, as patchright-core 1.66.1 does itself.
//
// shortcut: patches one method of the pinned patchright-core, delete when patchright-mcp ships
// patchright 1.66.1 or newer. From there browser_run_code is named browser_run_code_unsafe, so
// gate/web_gate.py and hooks/ must learn the new name in the same change.
const Module = require("node:module");
const path = require("node:path");

const BROWSER_FILE = path.join("patchright-core", "lib", "server", "chromium", "crBrowser.js");

const loadJavaScript = Module._extensions[".js"];
Module._extensions[".js"] = (module, filename) => {
  loadJavaScript(module, filename);
  if (filename.endsWith(BROWSER_FILE)) skipTargetsWithoutProfile(module.exports.CRBrowser);
};

function skipTargetsWithoutProfile(CRBrowser) {
  const onAttachedToTarget = CRBrowser.prototype._onAttachedToTarget;
  CRBrowser.prototype._onAttachedToTarget = function (event) {
    const { targetInfo, sessionId } = event;
    const belongsToAProfile = targetInfo.type === "browser" || targetInfo.browserContextId;
    if (belongsToAProfile) return onAttachedToTarget.call(this, event);
    this._session.createChildSession(sessionId).detach().catch(() => {}); // it may be gone already
  };
}
