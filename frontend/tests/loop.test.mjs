import assert from "node:assert/strict";
import test from "node:test";
import { cockpitLink, otherNight } from "../src/next/lib/dates.ts";
import { composingKey, editingElement, historyShortcut, shortcutBlocked } from "../src/next/lib/keys.ts";
import { backupDevicePath, deviceCopyText, deviceDetailPath, deviceInBackupPath, deviceParam, hardwarePath, historyDevicePath } from "../src/next/lib/loop.ts";

const idle = { editing: false, dialog: false, ctrlKey: false, altKey: false, metaKey: false, isComposing: false };

test("the copied text is the device id, and only an id may cross pages", () => {
  assert.equal(deviceCopyText("dev-07"), "dev-07");
  assert.equal(deviceParam("dev-07"), "dev-07");
  assert.equal(deviceParam("dev-07/../x"), null);
  assert.equal(deviceParam("dev 07"), null);
  assert.equal(deviceParam(null), null);
  assert.equal(deviceDetailPath("dev-07"), "/deck/device/dev-07");
});

test("hardware, backup and history links keep the same device", () => {
  const hardware = hardwarePath("dev-07");
  assert.ok(hardware.includes("/device/dev-07"));
  assert.ok(hardware.endsWith("#hardware"));
  const dated = cockpitLink(hardware, "2026-12-24", "2026-12-25", 30);
  assert.ok(dated.includes("/device/dev-07"));
  assert.ok(dated.endsWith("#hardware"));
  assert.match(dated, /[?&]date=2026-12-24/);

  const backup = backupDevicePath("dev-07", "2026-12-20");
  assert.equal(deviceInBackupPath(backup), "dev-07");
  for (const path of [cockpitLink(backup, null, "2026-12-25", 30), cockpitLink(backup, "2026-12-24", "2026-12-25", 30)]) {
    assert.equal(deviceInBackupPath(path), "dev-07");
    assert.match(path, /diff=dev-07(?:@|%40)2026-12-20/);
  }

  const history = cockpitLink(historyDevicePath("dev-07"), null, "2026-12-25", 90);
  const params = new URLSearchParams(history.split("?")[1]);
  assert.equal(params.get("device"), "dev-07");
  assert.equal(params.get("days"), "90");
  assert.equal(params.get("date"), null);
});

test("another night keeps the device and still drops a backup diff", () => {
  assert.equal(otherNight("?device=dev-07&days=90", "2026-12-20"), "?date=2026-12-20&days=90&device=dev-07");
  assert.equal(otherNight("?date=2026-12-21&device=dev-07&diff=dev-07@2026-12-21", null), "?device=dev-07");
});

test("history j and k only change the list index", () => {
  assert.deepEqual(historyShortcut(idle, "list", 2, 10, "j"), { kind: "list", index: 3 });
  assert.deepEqual(historyShortcut(idle, "list", 2, 10, "k"), { kind: "list", index: 1 });
  assert.deepEqual(historyShortcut(idle, "list", -1, 10, "j"), { kind: "list", index: 0 });
  assert.deepEqual(historyShortcut(idle, "list", -1, 10, "k"), { kind: "list", index: 0 });
  assert.deepEqual(historyShortcut(idle, "list", 9, 10, "j"), { kind: "list", index: 9 });
  assert.deepEqual(historyShortcut(idle, "list", 1, 10, "Enter"), { kind: "ignore" });
  const moved = historyShortcut(idle, "list", 2, 10, "j");
  assert.equal("open" in moved, false);
  assert.equal("path" in moved, false);
});

test("history chart keys select a date, and Enter is the activation", () => {
  assert.deepEqual(historyShortcut(idle, "cell", 3, 10, "ArrowLeft"), { kind: "cell", index: 2, open: false });
  assert.deepEqual(historyShortcut(idle, "cell", 3, 10, "ArrowRight"), { kind: "cell", index: 4, open: false });
  assert.deepEqual(historyShortcut(idle, "cell", 3, 10, "Home"), { kind: "cell", index: 0, open: false });
  assert.deepEqual(historyShortcut(idle, "cell", 3, 10, "End"), { kind: "cell", index: 9, open: false });
  assert.deepEqual(historyShortcut(idle, "cell", -1, 10, "ArrowLeft"), { kind: "cell", index: 8, open: false });
  assert.deepEqual(historyShortcut(idle, "cell", 3, 10, "Enter"), { kind: "cell", index: 3, open: true });
  assert.deepEqual(historyShortcut(idle, "cell", 3, 10, " "), { kind: "cell", index: 3, open: true });
  assert.deepEqual(historyShortcut(idle, "cell", 3, 10, "j"), { kind: "ignore" });
});

test("shortcuts do nothing while typing, in a dialog, with a modifier, or during IME composition", () => {
  const typing = [{ tagName: "INPUT" }, { tagName: "TEXTAREA" }, { tagName: "DIV", isContentEditable: true }];
  for (const el of typing) {
    assert.equal(editingElement(el), true);
    const state = { ...idle, editing: editingElement(el) };
    assert.equal(shortcutBlocked(state), true);
    assert.deepEqual(historyShortcut(state, "list", 1, 5, "j"), { kind: "ignore" });
    assert.deepEqual(historyShortcut(state, "list", 1, 5, "k"), { kind: "ignore" });
    assert.deepEqual(historyShortcut(state, "cell", 1, 5, "ArrowRight"), { kind: "ignore" });
    assert.deepEqual(historyShortcut(state, "cell", 1, 5, "Enter"), { kind: "ignore" });
  }
  assert.equal(editingElement({ tagName: "DIV" }), false);
  assert.equal(editingElement({ tagName: "BUTTON" }), false);
  assert.equal(editingElement(null), false);

  const blocked = [
    { ...idle, dialog: true },
    { ...idle, ctrlKey: true },
    { ...idle, altKey: true },
    { ...idle, metaKey: true },
    { ...idle, isComposing: composingKey({ isComposing: true, key: "j" }) },
    { ...idle, isComposing: composingKey({ key: "Process" }) },
    { ...idle, isComposing: composingKey({ key: "j", keyCode: 229 }) },
    { ...idle, key: "Process" },
  ];
  for (const state of blocked) {
    assert.equal(shortcutBlocked(state), true);
    assert.deepEqual(historyShortcut(state, "list", 1, 5, "j"), { kind: "ignore" });
    assert.deepEqual(historyShortcut(state, "cell", 1, 5, "Enter"), { kind: "ignore" });
  }
  assert.equal(composingKey({ key: "j" }), false);
  assert.equal(composingKey({ key: "j", keyCode: 229 }), true);
  assert.equal(shortcutBlocked(idle), false);
  assert.equal(historyShortcut(idle, "list", 0, 0, "j").kind, "ignore");
});
