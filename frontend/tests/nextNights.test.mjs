import assert from "node:assert/strict";
import test from "node:test";
import { bandsOf, bandText, deviceNights, nightText, nightTitle } from "../src/next/lib/nights.ts";
import { dayTitle, monthDay } from "../src/next/lib/dates.ts";

const DAYS = ["2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23"];
const night = (date, has_analysis = true, data_present = true) => ({ date, has_analysis, data_present });
const cell = (date, status, risk_level, parse_warning = false) => ({ date, status, parse_warning, ...(risk_level ? { risk_level } : {}) });
/** One device over one night. */
const one = (status, risk_level, hasReport = true, parse_warning = false) =>
  deviceNights([cell(DAYS[3], status, risk_level, parse_warning)], [night(DAYS[3], hasReport)], DAYS[0])[0];

test("a collected night without a report is never normal, whatever the API calls it", () => {
  for (const status of ["healthy", "info", "warning", "critical", "parse_warning"]) {
    assert.equal(one(status, undefined, false), "no-report", status);
  }
  assert.equal(one("warning", "P1", false), "no-report", "a level without a report is not a judgement");
});

test("a failed collection shows with or without a report; P0 only once a report says so", () => {
  assert.equal(one("collect_failed", "P1"), "failed");
  assert.equal(one("collect_failed", "P0"), "failed-p0");
  assert.equal(one("collect_failed", "P0", false), "failed");
});

test("the level of the night wins, and only-P3 is P3", () => {
  assert.equal(one("critical", "P0"), "p0");
  assert.equal(one("warning", "P1"), "p1");
  assert.equal(one("warning", "P2"), "p2");
  assert.equal(one("info", "P3"), "p3");
  assert.equal(one("critical"), "p0");
  assert.equal(one("info"), "p3");
});

test("only a plain healthy night is normal; anything unclear is unrated", () => {
  assert.equal(one("healthy"), "ok");
  assert.equal(one("healthy", undefined, true, true), "unrated");
  assert.equal(one("parse_warning"), "unrated");
  assert.equal(one("warning"), "unrated", "P1 or P2 is unknown, so no level is made up");
  assert.equal(one("something_new"), "unrated");
});

test("nights before a device was managed stay blank, later gaps do not", () => {
  const cells = [cell(DAYS[0], "not_run"), cell(DAYS[1], "healthy"), cell(DAYS[2], "not_run"), cell(DAYS[3], "healthy")];
  assert.deepEqual(deviceNights(cells, DAYS.map((d) => night(d)), DAYS[0]), ["absent", "ok", "unrated", "ok"]);
});

test("a device missing from last night's report is unrated, even when it was never seen before", () => {
  const cells = DAYS.map((d) => cell(d, "not_run"));
  assert.deepEqual(deviceNights(cells, DAYS.map((d) => night(d)), DAYS[0]), ["absent", "absent", "absent", "unrated"]);
});

test("a night on which nothing ran has no report; before the first day there is nothing to miss", () => {
  const cells = [cell(DAYS[0], "no_data"), cell(DAYS[1], "no_data"), cell(DAYS[2], "healthy"), cell(DAYS[3], "no_data")];
  const series = [night(DAYS[0], false, false), night(DAYS[1], false, false), night(DAYS[2]), night(DAYS[3], false, false)];
  assert.deepEqual(deviceNights(cells, series, DAYS[1]), ["absent", "no-report", "ok", "no-report"]);
  assert.deepEqual(deviceNights(cells, series, null), ["absent", "absent", "ok", "absent"]);
});

test("cells are matched by date, not by position", () => {
  const cells = [cell(DAYS[3], "warning", "P2"), cell(DAYS[2], "healthy")];
  assert.deepEqual(deviceNights(cells, [night(DAYS[2]), night(DAYS[3])], DAYS[0]), ["ok", "p2"]);
});

test("bandsOf keeps the device order and falls back to the id for a name", () => {
  const timeline = {
    end: DAYS[3],
    series: [night(DAYS[3])],
    matrix: {
      end: DAYS[3],
      days: [DAYS[3]],
      devices: [
        { device_id: "dev-02", cells: [cell(DAYS[3], "healthy")] },
        { device_id: "dev-01", hostname: "SITE-A", cells: [cell(DAYS[3], "info", "P3")] },
      ],
    },
  };
  assert.deepEqual(bandsOf(timeline, DAYS[0]), [
    { device_id: "dev-02", hostname: "dev-02", nights: ["ok"] },
    { device_id: "dev-01", hostname: "SITE-A", nights: ["p3"] },
  ]);
});

test("a quiet night of one risk says that the risk was not there, not that the device was fine", () => {
  assert.equal(nightText("ok", true), "没有这条风险");
  assert.equal(nightText("ok"), "正常");
  assert.equal(bandText(["p1", "ok"], "昨夜", false, true), "近 2 夜，昨夜没有这条风险");
  for (const night of ["p1", "failed", "unrated", "no-report", "absent"]) assert.equal(nightText(night, true), nightText(night), night);
});

test("the text alternative names the newest night", () => {
  assert.equal(bandText(["ok", "p1"], "昨夜"), "近 2 夜，昨夜P1");
  assert.equal(bandText(["p1", "no-report"], "12月16日"), "近 2 夜，12月16日没有简报");
  assert.equal(bandText(["p1"], "昨夜", true), "近 1 夜，昨夜P1，已挂起");
  assert.equal(bandText([], "昨夜"), "没有数据");
});

test("nightTitle and monthDay never emit literal undefined for missing dates", () => {
  assert.equal(monthDay(undefined), "");
  assert.equal(monthDay(null), "");
  assert.equal(monthDay(""), "");
  assert.equal(monthDay("2027-01-01"), "1月1日");
  assert.equal(nightTitle("2027-01-01", "p1"), "1月1日 P1");
  assert.equal(nightTitle(undefined, "p1"), "P1");
  assert.equal(nightTitle(null, "ok", true), "没有这条风险");
  assert.equal(nightTitle("", "p2"), "P2");
});

test("monthDay, dayTitle, and nightTitle degrade invalid non-empty dates to empty", () => {
  const nonStrings = [undefined, null, 20270101, {}, [], true];
  const invalidDates = [
    "",
    "   ",
    "2027-1-1",
    "2027/01/01",
    "2027-01-01T00:00:00Z",
    " 2027-01-01 ",
    "2027-02-29",
    "2027-02-30",
    "2027-04-31",
    "2027-13-01",
    "2027-00-10",
    "2027-01-00",
    "0099-01-01",
    "not-a-date",
  ];
  for (const input of [...nonStrings, ...invalidDates]) {
    assert.equal(monthDay(input), "", String(input));
    assert.equal(dayTitle(input), "", String(input));
    assert.equal(nightTitle(input, "p1"), "P1", String(input));
    assert.equal(nightTitle(input, "ok", true), "没有这条风险", String(input));
  }
  assert.equal(monthDay("2024-02-29"), "2月29日");
  assert.equal(monthDay("2026-12-31"), "12月31日");
  assert.equal(dayTitle("2026-12-23"), "12月23日 周三");
  assert.equal(nightTitle("2024-02-29", "p1"), "2月29日 P1");
});
