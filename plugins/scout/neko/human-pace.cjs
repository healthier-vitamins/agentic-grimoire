// The speed of one person's hands and eyes, shared by every script that browses in Neko.
// A site sees the same pace whether an agent drives the page or web-facts does.
const KEY_MS = [70, 180]; // 60 to 70 words a minute
const REACTION_MS = [300, 900]; // from seeing something to acting on it
const CLICK_HOLD_MS = [60, 140];
const NOTCH_PX = 120; // one notch of a mouse wheel
const NOTCH_GAP_MS = [40, 120];
const GLANCE_MS = [800, 2_000]; // a skim of what has just scrolled into view
const SCREEN_PX = 840; // most of Neko's page height, so each glance overlaps the one before

const between = ([low, high]) => low + Math.random() * (high - low);
const pause = (range) => new Promise((resolve) => setTimeout(resolve, between(range)));

// Calls `moveNotch` once per wheel notch with that notch's share of `distance`, then stops to look.
// `moveNotch` answers false when nothing moved, which ends the scroll. True when something moved.
async function scrollByHand(distance, moveNotch) {
  const notches = Math.ceil(Math.abs(distance) / NOTCH_PX);
  let hasMoved = false;
  for (let notch = 0; notch < notches; notch++) {
    if ((await moveNotch(distance / notches)) === false) break;
    hasMoved = true;
    await pause(NOTCH_GAP_MS);
  }
  await pause(GLANCE_MS);
  return hasMoved;
}

module.exports = { KEY_MS, REACTION_MS, CLICK_HOLD_MS, SCREEN_PX, between, pause, scrollByHand };
