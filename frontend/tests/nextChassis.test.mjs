// LAN-256: the front of a device from what the night has of it.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { chipOf, frontOf, layOut, noteAt, placeOf } from "../src/next/lib/chassis.ts";
import { buildPanel } from "../src/next/lib/panel.ts";

const range = (prefix, from, to) => Array.from({ length: to - from + 1 }, (_, i) => `${prefix}${from + i}`);
const ports = (names, state = "up") => names.map((name) => ({ name, state, line: name }));
const part = (chassis, id, state) => ({ chassis, id, state, online: "Present" });
const stack = (...ids) => ({ stack_type: "istack", members: ids.map((chassis_id) => ({ chassis_id })) });
const member = (n) => [...ports(range(`GigabitEthernet${n}/0/`, 1, 48)), ...ports(range(`XGigabitEthernet${n}/0/`, 1, 4), "down")];
const access = buildPanel(
  {
    interfaces: { totals: null, sample: [...member(0), ...member(1), ...ports(["MEth0/0/1", "Vlanif10"])] },
    environment: { fans: { items: [part(0, "FAN1", "Normal"), part(1, "FAN1", "Abnormal")] }, power: { items: [part(0, "PWR1", "Normal"), part(1, "PWR1", "Normal")] } },
    stack: stack(0, 1),
  },
  new Map([["GigabitEthernet1/0/9", "端口 Down"]]),
);
const recorded = (path) =>
  readFileSync(new URL(`../../tests/fixtures/${path}`, import.meta.url), "utf8")
    .split(/\r?\n/)
    .map((line) => line.trim().split(/\s+/))
    .filter(([name, state]) => /\d(?:\([^)]*\))?$/.test(name ?? "") && /^\*?(?:up|down)/i.test(state ?? ""))
    .map(([name, state]) => ({ name, state: state.toLowerCase(), line: name }));
const line = (code, extra = {}) => ({ row: { device_id: "d", code, ...extra } });

test("a face per stack member with its own ports, fans and power; management ports are left out", () => {
  const units = frontOf(access);
  assert.deepEqual(units.map((unit) => [unit.rows.length, unit.fans.length, unit.powers.length]), [[1, 1, 1], [1, 1, 1]]);
  const { faces } = layOut(units, 560, 330, 70, 72);
  assert.deepEqual(faces.map((face) => face.ports.length), [52, 52]);
  assert.ok(!faces.flatMap((face) => face.ports).some((item) => item.port.name.startsWith("MEth")));
});

test("nothing leaves its face, and no port lies on another, at any size it is drawn in", () => {
  const core = buildPanel({ interfaces: { totals: null, sample: recorded("huawei_s12700e/display_interface_brief.txt") }, environment: null, stack: null }, new Map());
  for (const panel of [access, core]) {
    for (const [width, height] of [[360, 290], [464, 300], [571, 330], [836, 400]]) {
      const layout = layOut(frontOf(panel), width, height, 14, 26);
      if (!layout) continue;
      assert.ok(layout.x >= 0 && layout.x + layout.w <= width && layout.y - layout.lid >= 13 && layout.y + layout.h <= height, `${width}`);
      for (const face of layout.faces) {
        const right = face.bay ?? layout.x + layout.w;
        const seen = new Set();
        for (const { x, y, w, h } of face.ports) {
          assert.ok(x >= layout.x && x + w <= right && y >= face.y && y + h <= face.y + face.h, `port inside at ${width}`);
          seen.add(`${Math.round(x * 10)} ${Math.round(y * 10)}`);
        }
        assert.equal(seen.size, face.ports.length);
        for (const { x, y, size } of face.fans) assert.ok(x - size >= face.bay && y - size >= face.y && y + size <= face.y + face.h);
      }
    }
  }
});

test("no drawing instead of specks, and none without ports", () => {
  assert.equal(layOut(frontOf(access), 200, 120, 14, 26), null);
  const bare = buildPanel({ interfaces: null, environment: { fans: { items: [part(0, "FAN1", "Normal")] } }, stack: null }, new Map());
  assert.deepEqual(frontOf(bare), []);
});

test("a risk points at its own port, its own fan, the chip, or the lamp", () => {
  const layout = layOut(frontOf(access), 571, 330, 70, 72);
  const port = layout.faces[1].ports.find((item) => item.port.name === "GigabitEthernet1/0/9");
  const [x, y] = placeOf(line("alarm_port_down", { ports: ["GE1/0/9"] }), layout);
  assert.ok(x > port.x && x < port.x + port.w && y >= port.y && y <= port.y + port.h, "also when the log shortens the name");
  assert.equal(placeOf(line("env_fan_fault"), layout)[0], layout.faces[1].fans[0].x, "the faulty one, on the second member");
  assert.deepEqual(placeOf(line("cpu_high"), layout), chipOf(layout));
  const lamp = placeOf(line("ntp_unsync"), layout);
  assert.deepEqual(placeOf(line("alarm_port_down", { ports: ["GE7/0/9"] }), layout), lamp, "a port that is not drawn is not guessed");
});

test("notes stay inside and off the device", () => {
  for (const width of [360, 571, 836]) {
    const layout = layOut(frontOf(access), width, 330, 70, 72);
    for (const above of [true, false]) {
      for (const place of layout.faces.flatMap((face) => face.ports.map(({ x, y }) => [x, y]))) {
        const note = noteAt(place, above, layout, width);
        assert.ok(note.left >= 12 && note.left + note.width <= width - 11);
        assert.ok(above ? note.edge < layout.y - layout.lid : note.edge > layout.y + layout.h);
        assert.ok(note.wire[2][0] >= note.left && note.wire[2][0] <= note.left + note.width);
      }
    }
  }
});
