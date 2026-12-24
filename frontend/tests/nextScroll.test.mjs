// LAN-243: back and forward return to where a page was left, although its data comes later.
import assert from "node:assert/strict";
import test from "node:test";
import { entryOf, PATIENCE_MS, placeFor, QUIET_MS, readPlaces, returnTo, savePlaces } from "../src/next/lib/scroll.ts";

/** A page that grows on command, with a clock of its own. */
function stage(limit) {
  const heard = { resize: new Set(), scroll: new Set(), reader: new Set() };
  const timers = new Map();
  let now = 0;
  let top = 0;
  let id = 0;
  const on = (set) => (call) => (set.add(call), () => set.delete(call));
  return {
    get top() {
      return top;
    },
    get listeners() {
      return heard.resize.size + heard.scroll.size + heard.reader.size + timers.size;
    },
    grow(to, shift = 0) {
      limit = to;
      top = Math.min(top + shift, limit);
      for (const call of [...heard.resize]) call();
    },
    read(to, act = "scroll") {
      for (const call of [...heard.reader]) call(act);
      top = to;
    },
    /** The scroll bar: the page moves, and nothing else is heard. */
    drag(to) {
      top = to;
      for (const call of [...heard.scroll]) call();
    },
    wait(ms) {
      now += ms;
      for (const [key, timer] of [...timers]) if (timer.at <= now && timers.delete(key)) timer.then();
    },
    view: {
      top: () => top,
      limit: () => limit,
      scrollTo(to) {
        top = Math.min(to, limit);
      },
      onResize: on(heard.resize),
      onScroll: on(heard.scroll),
      onReader: on(heard.reader),
      after: (ms, then) => {
        const key = ++id;
        timers.set(key, { at: now + ms, then });
        return () => timers.delete(key);
      },
    },
  };
}

test("data that is there: back at once", () => {
  const page = stage(900);
  returnTo(page.view, 430);
  assert.equal(page.top, 430);
});

test("late data: the top until the page is long enough, then the place", () => {
  const page = stage(0);
  returnTo(page.view, 430);
  page.wait(1500);
  page.grow(200);
  assert.equal(page.top, 0);
  page.grow(1800);
  assert.equal(page.top, 430);
});

test("a part above that comes last does not push the place down", () => {
  const page = stage(1000);
  returnTo(page.view, 430);
  page.wait(1500);
  page.grow(1800, 340); // the browser keeps what is on screen in place, which was not the place left
  assert.equal(page.top, 430);
});

test("the reader's own scrolling ends it, before and after the place is reached", () => {
  for (const limit of [0, 900]) {
    const page = stage(limit);
    let ended = 0;
    returnTo(page.view, 430, () => ended++);
    page.read(limit ? 500 : 0);
    page.grow(1800);
    assert.equal(page.top, limit ? 500 : 0);
    assert.equal(ended, 1);
    assert.equal(page.listeners, 0);
  }
});

test("it lets go once the page is quiet, and gives up on data that never comes", () => {
  const quiet = stage(900);
  returnTo(quiet.view, 430);
  quiet.wait(QUIET_MS - 1);
  quiet.grow(1000);
  quiet.wait(QUIET_MS - 1);
  assert.notEqual(quiet.listeners, 0);
  quiet.wait(1);
  assert.equal(quiet.listeners, 0);

  const failed = stage(40);
  returnTo(failed.view, 430);
  failed.wait(PATIENCE_MS);
  assert.equal(failed.top, 0);
  assert.equal(failed.listeners, 0);
  failed.grow(1800);
  assert.equal(failed.top, 0);
});

test("another night: back to the place once its data is there, the lowest position if that night is shorter", () => {
  for (const [length, top] of [[1800, 430], [260, 260]]) {
    const page = stage(900);
    page.read(430);
    returnTo(page.view, 430, undefined, "lowest");
    page.grow(0);
    page.wait(1500);
    page.grow(length);
    assert.equal(page.top, top);
  }
});

test("what comes up and scrolls to itself is put back", () => {
  const page = stage(900);
  returnTo(page.view, 430);
  page.view.scrollTo(80);
  page.wait(0);
  assert.equal(page.top, 430);
});

test("the scroll bar counts as scrolling, a page that changes its length does not", () => {
  const page = stage(900);
  const heard = [];
  returnTo(page.view, 430, (scrolled) => heard.push(scrolled));
  page.drag(430);
  page.grow(1800, 340);
  page.drag(430);
  assert.deepEqual(heard, []);
  page.drag(600);
  page.grow(2000);
  assert.deepEqual(heard, [true]);
  assert.equal(page.top, 600);
});

test("a press is told from scrolling, and both end it", () => {
  for (const act of ["press", "scroll"]) {
    const page = stage(0);
    const heard = [];
    returnTo(page.view, 430, (scrolled) => heard.push(scrolled), "lowest");
    page.read(0, act);
    page.grow(1800);
    assert.deepEqual(heard, [act === "scroll"]);
    assert.equal(page.top, 0);
  }
});

test("another page opened meanwhile ends it", () => {
  const page = stage(0);
  const stop = returnTo(page.view, 430);
  stop();
  stop();
  page.grow(1800);
  assert.equal(page.top, 0);
  assert.equal(page.listeners, 0);
});

test("a link starts at the top, back returns, a change inside a page moves nothing", () => {
  assert.equal(placeFor({ back: false, samePage: false, left: 430 }), 0);
  assert.equal(placeFor({ back: false, samePage: true, left: undefined }), null);
  assert.equal(placeFor({ back: true, samePage: false, left: 430 }), 430);
  assert.equal(placeFor({ back: true, samePage: false, left: undefined }), 0);
  assert.equal(placeFor({ back: true, samePage: true, left: 120 }), 120);
  assert.equal(placeFor({ back: true, samePage: true, left: undefined }), null);
});

test("places are kept per entry and survive a reload, a broken or missing store does no harm", () => {
  assert.notEqual(entryOf("a1", "/deck"), entryOf("b2", "/deck"));
  const kept = new Map();
  const store = () => ({ getItem: (key) => kept.get(key) ?? null, setItem: (key, value) => void kept.set(key, value) });
  savePlaces(store, new Map(Array.from({ length: 60 }, (_, i) => [`k${i} /deck`, i])));
  const read = readPlaces(store);
  assert.equal(read.size, 50);
  assert.equal(read.get("k59 /deck"), 59);
  assert.equal(read.has("k9 /deck"), false);
  for (const text of ["{", "{}", "null", '[["a","b"],[1,2],["c"]]']) assert.equal(readPlaces(() => ({ getItem: () => text })).size, 0);
  const refused = () => {
    throw new Error("denied");
  };
  assert.equal(readPlaces(refused).size, 0);
  assert.doesNotThrow(() => savePlaces(refused, new Map([["a /deck", 1]])));
});
