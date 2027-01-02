// Loaded into the neko-browser connector by bin/neko-mcp (node --require), before patchright.
//
// Patchright clicks the instant it is told to and fills a whole field in one step. This gives its
// clicks, typing and wheel scrolling a person's speed, for the connector's own tools and for
// browser_run_code scripts alike, so no agent has to remember to slow down.
//
// shortcut: patches the client classes of the pinned patchright-core; recheck them when the pin in
// bin/neko-mcp moves. Element handles and page.mouse.click keep patchright's speed: the connector's
// tools never use them.
const Module = require("node:module");
const path = require("node:path");
const { KEY_MS, REACTION_MS, CLICK_HOLD_MS, between, pause, scrollByHand } = require("./human-pace.cjs");

const CLIENT = path.join("patchright-core", "lib", "client");
const LONGEST_TYPED_TEXT = 200; // a person pastes anything longer
const TYPED_FIELDS = new Set([null, "", "text", "search", "email", "url", "tel", "password"]); // not a date or a slider

const loadJavaScript = Module._extensions[".js"];
Module._extensions[".js"] = (module, filename) => {
  loadJavaScript(module, filename);
  if (filename.endsWith(path.join(CLIENT, "frame.js"))) slowTheHands(module.exports.Frame.prototype);
  if (filename.endsWith(path.join(CLIENT, "input.js"))) {
    slowTheKeys(module.exports.Keyboard.prototype);
    slowTheWheel(module.exports.Mouse.prototype);
  }
};

function slowTheHands(frame) {
  for (const click of ["click", "dblclick"]) {
    const clickNow = frame[click];
    frame[click] = async function (selector, options) {
      await pause(REACTION_MS);
      return clickNow.call(this, selector, { delay: between(CLICK_HOLD_MS), ...options });
    };
  }
  for (const act of ["hover", "tap", "check", "uncheck", "selectOption", "press", "dragAndDrop"]) {
    const actNow = frame[act];
    frame[act] = async function (...args) {
      await pause(REACTION_MS);
      return actNow.apply(this, args);
    };
  }
  const fillNow = frame.fill;
  frame.fill = async function (selector, value, options) {
    await pause(REACTION_MS);
    const isTyped = value.length <= LONGEST_TYPED_TEXT && TYPED_FIELDS.has(await this.getAttribute(selector, "type", options));
    if (!isTyped) return fillNow.call(this, selector, value, options);
    await fillNow.call(this, selector, "", options); // empties the field and puts the cursor in it
    await this.page().keyboard.type(value);
  };
  frame.type = async function (selector, text, options) {
    await pause(REACTION_MS);
    await this.focus(selector, options);
    await this.page().keyboard.type(text, options);
  };
}

// One key at a time: patchright's own `delay` is the same for every key, and counts towards the
// 5 s the connector allows one action.
function slowTheKeys(keyboard) {
  const typeNow = keyboard.type;
  keyboard.type = async function (text) {
    if (text.length > LONGEST_TYPED_TEXT) return this.insertText(text);
    for (const character of text) {
      await typeNow.call(this, character);
      await pause(KEY_MS);
    }
  };
  const pressNow = keyboard.press;
  keyboard.press = async function (...args) {
    await pause(REACTION_MS);
    return pressNow.apply(this, args);
  };
}

function slowTheWheel(mouse) {
  const wheelNow = mouse.wheel;
  mouse.wheel = async function (deltaX, deltaY) {
    const distance = Math.max(Math.abs(deltaX), Math.abs(deltaY));
    if (!distance) return;
    // Chrome takes about a second to confirm a notch in a tab behind another, so the hand moves on. A
    // page that changes halfway rejects the rest, which must not end the connector.
    const confirmations = [];
    await scrollByHand(distance, async (notch) => {
      const turned = wheelNow.call(this, (deltaX * notch) / distance, (deltaY * notch) / distance);
      confirmations.push(turned.catch(() => {}));
    });
    await Promise.all(confirmations);
  };
}
