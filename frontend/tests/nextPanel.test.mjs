// LAN-245: the device panel from interface names.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { buildPanel, comparePorts, ETHERNET_PORT, partState, portKey } from "../src/next/lib/panel.ts";

const root = new URL("../../", import.meta.url);
const read = (path) => readFileSync(new URL(path, root), "utf8");
/** First column of a recorded interface table, with the states given by turns. */
const table = (path) =>
  read(path)
    .split(/\r?\n/)
    .map((line) => line.trim().split(/\s+/))
    .filter(([name, state]) => /\d(?:\([^)]*\))?$/.test(name ?? "") && /^\*?(?:up|down)/i.test(state ?? ""))
    .map(([name, state]) => ({ name, state: state.startsWith("*") ? "admin_down" : state.toLowerCase(), line: name }));
const ports = (names, state = "up") => names.map((name) => ({ name, state, line: name }));
const range = (prefix, from, to) => Array.from({ length: to - from + 1 }, (_, i) => `${prefix}${from + i}`);
const device = (sample, more = {}) => ({ interfaces: { totals: null, sample }, environment: null, stack: null, ...more });
const members = (type, ...ids) => ({ stack_type: type, members: ids.map((chassis_id) => ({ chassis_id })) });
const part = (chassis, id, state, online = "Present") => ({ chassis, id, state, online });
/** 「unit: slot: label[count]」, one per slot. */
const shape = (panel) =>
  panel.units.flatMap((unit) => unit.slots.map((slot) => [unit.label, slot.label, slot.groups.map((g) => `${g.label}[${g.ports.length}]`).join(" | ")]));

test("a physical port is what the parser counts as one", () => {
  const source = read("src/aion/parsers/_ports.py");
  const parts = [...source.slice(source.indexOf("_ETHERNET_PORT_RE")).matchAll(/r"([^"]+)"/g)];
  assert.equal(ETHERNET_PORT, parts[0][1]);
});

test("Huawei chassis pair: a block per chassis, a line per slot", () => {
  const panel = buildPanel(device(table("tests/fixtures/huawei_s12700e/display_interface_brief.txt")), new Map());
  assert.deepEqual(shape(panel), [
    ["1 号框", "6 槽", "40GE1/6/0/0 至 11[12]"],
    ["1 号框", "7 槽", "XGE1/7/0/0 至 47[48]"],
    ["1 号框", "8 槽", "XGE1/8/0/0 至 47[48]"],
    ["2 号框", "6 槽", "40GE2/6/0/0 至 11[12]"],
    ["2 号框", "7 槽", "XGE2/7/0/0 至 47[48]"],
    ["2 号框", "8 槽", "XGE2/8/0/0 至 47[48]"],
    ["", "管理口", "Ethernet0/0/0/0[1]"],
  ]);
  assert.equal(panel.up + panel.down + panel.off + panel.other, 217); // physical_total of the parser
  // Without its ports it is still a pair of chassis.
  const parts = { power: { items: [part(1, "PWR1", "Supply"), part(2, "PWR1", "Supply")] } };
  assert.deepEqual(buildPanel(device([], { stack: members("css", 1, 2), environment: parts }), new Map()).units.map((unit) => unit.label), ["1 号框", "2 号框"]);
});

test("Huawei firewall: slots with their cards, speed notes left out of the label", () => {
  const panel = buildPanel(device(table("tests/fixtures/huawei_usg9560/display_interface_brief.txt")), new Map());
  assert.deepEqual(shape(panel), [
    ["", "0 槽", "GE0/0/0[1]"],
    ["", "1 槽", "40GE1/0/0 至 2[3] | 40GE1/1/0 至 2[3]"],
    ["", "4 槽", "GE4/0/0 至 11[12] | GE4/1/0 至 11[12]"],
  ]);
});

test("DPtech stack: a block per member, ports spelled as the device spells them", () => {
  const sample = ports(["bond1", ...range("tengige0_0_", 0, 23), "hundredgige0_0_24", "hundredgige0_0_25", ...range("tengige1_0_", 0, 23)]);
  assert.deepEqual(shape(buildPanel(device(sample, { stack: members("vsm", 0, 1) }), new Map())), [
    ["0 号机", "", "tengige0_0_0 至 23[24] | hundredgige0_0_24、25[2]"],
    ["1 号机", "", "tengige1_0_0 至 23[24]"],
  ]);
});

test("DPtech load balancer: two numbers, one line, the management port apart", () => {
  const sample = ports(["bond0", "vlan-if1", ...range("tengige0_", 2, 11), ...range("gige0_", 12, 19), "meth0_20", "ppp1"]);
  assert.deepEqual(shape(buildPanel(device(sample), new Map())), [
    ["", "", "tengige0_2 至 11[10] | gige0_12 至 19[8]"],
    ["", "管理口", "meth0_20[1]"],
  ]);
});

test("H3C: slots of one chassis, members of a stack, and a stack of chassis", () => {
  const box = [...range("GE2/0/", 1, 48), ...range("XGE3/0/", 1, 4), "M-GE0/0/0"];
  assert.deepEqual(shape(buildPanel(device(ports(box), { stack: members("irf", 1) }), new Map())), [
    ["", "2 槽", "GE2/0/1 至 48[48]"],
    ["", "3 槽", "XGE3/0/1 至 4[4]"],
    ["", "管理口", "M-GE0/0/0[1]"],
  ]);
  const pair = [...range("GE1/0/", 1, 48), ...range("GE2/0/", 1, 48)];
  assert.deepEqual(
    shape(buildPanel(device(ports(pair), { stack: members("irf", 1, 2) }), new Map())).map((row) => row[0]),
    ["1 号机", "2 号机"],
  );
  const chassis = [...range("HGE1/2/0/", 1, 8), ...range("HGE2/2/0/", 1, 8)];
  const panel = buildPanel(device(ports(chassis)), new Map());
  assert.deepEqual(shape(panel), [
    ["1 号框", "", "HGE1/2/0/1 至 8[8]"],
    ["2 号框", "", "HGE2/2/0/1 至 8[8]"],
  ]);
  assert.equal(panel.units[0].slots[0].groups[0].wide, true);
});

test("split ports stay with their slot, and gaps do not read as one range", () => {
  assert.deepEqual(shape(buildPanel(device(ports([...range("XGE1/0/1:", 1, 4), ...range("XGE1/0/", 2, 3), "XGE1/0/9"])), new Map())), [
    ["", "", "XGE1/0/1:1 至 4[4] | XGE1/0/2、3[2] | XGE1/0/9[1]"],
  ]);
  const odd = ports([1, 3, 5, 7, 9, 11].map((n) => `GE1/0/${n}`));
  assert.deepEqual(shape(buildPanel(device(odd), new Map())), [["", "", "GE1/0/1 至 11，共 6 个[6]"]]);
});

test("a fault lights the port it names and no other", () => {
  const sample = [...ports(["GE1/0/1", "XGE1/0/49"]), ...ports(["GE1/0/2"], "down"), ...ports(["GE1/0/3"], "admin_down"), ...ports(["GE1/0/4"], "other")];
  const lit = (panel) => panel.units.flatMap((u) => u.slots.flatMap((s) => s.groups.flatMap((g) => g.ports.filter((p) => p.fault).map((p) => p.name))));
  const panel = buildPanel(device(sample), new Map([["Ten-GigabitEthernet1/0/49", "收光偏低"], ["GigabitEthernet1/0/2", "端口 Down"], ["GE1/0/99", "端口 Down"]]));
  assert.deepEqual(lit(panel).sort(), ["GE1/0/2", "XGE1/0/49"]);
  assert.deepEqual([panel.up, panel.down, panel.off, panel.other], [2, 1, 1, 1]);
  assert.deepEqual(lit(buildPanel(device(sample), new Map())), []);
});

test("one port has one key in every spelling, and different speeds do not share one", () => {
  assert.equal(portKey("GigabitEthernet4/0/0(10G)"), portKey("GE4/0/0"));
  assert.equal(portKey("XGigabitEthernet1/7/0/41"), portKey("XGE1/7/0/41"));
  assert.notEqual(portKey("GE1/0/1"), portKey("XGE1/0/1"));
  assert.equal(portKey("Vlanif10"), "vlanif10");
});

test("power and fans go to their member; empty slots are named, not drawn", () => {
  const environment = {
    power: { items: [part(1, "PWR1", "Supply"), part(1, "PWR3", "NotSupply"), part(1, "PWR5", "-", "Absent"), part(2, "PWR1", "Supply")] },
    fans: { items: [part(1, "FAN1", null), part(2, "FAN1", "Fault"), part(null, "FAN9", "Normal")] },
  };
  const panel = buildPanel(device(ports(["XGE1/7/0/0", "XGE2/7/0/0"]), { environment }), new Map());
  const parts = panel.units.map((unit) => [unit.label, unit.parts.map((p) => `${p.name} ${p.text} ${p.state}`).join(", "), unit.empty.join()]);
  assert.deepEqual(parts, [
    ["1 号框", "PWR1 供电 ok, PWR3 未供电 off, FAN1 在位 plain", "PWR5"],
    ["2 号框", "PWR1 供电 ok, FAN1 故障 bad", ""],
    ["未标明成员", "FAN9 正常 ok", ""],
  ]);
});

test("one device keeps every part, and tells apart what only its place tells apart", () => {
  const environment = { power: { items: [part(null, "16", "Normal", "Yes")] }, fans: { items: [part(18, "1", null, "Yes"), part(19, "1", null, "Yes")] } };
  const [unit] = buildPanel(device(ports(["GE4/0/0"]), { environment }), new Map()).units;
  assert.deepEqual(unit.parts.map((p) => p.name), ["电源 16", "风扇 18/1", "风扇 19/1"]);
  const single = { power: { items: [part(null, "PWRI", "Normal")] }, fans: { items: [part(0, "FAN0", "Normal")] } };
  assert.deepEqual(buildPanel(device([], { environment: single }), new Map()).units[0].parts.map((p) => p.name), ["PWRI", "FAN0"]);
});

test("a state nobody translated is shown as it came, never as normal", () => {
  assert.deepEqual(partState({ state: "Sleeping", online: "Present" }), { text: "Sleeping", state: "plain" });
  assert.equal(partState({ state: "FanFail" }).state, "bad");
});

test("the list is in the order of the panel, logical interfaces last", () => {
  const names = ["Vlanif10", "XGE1/0/2", "Vlanif2", "GE1/0/10", "GE1/0/9", "hundredgige0_0_24", "tengige0_0_3"];
  assert.deepEqual(names.sort(comparePorts), ["tengige0_0_3", "hundredgige0_0_24", "XGE1/0/2", "GE1/0/9", "GE1/0/10", "Vlanif2", "Vlanif10"]);
});
