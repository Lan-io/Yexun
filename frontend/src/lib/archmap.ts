/**
 * System map for the architecture module (LAN-160, laid out again in LAN-211).
 *
 * Every node is a real component of this repository (AGENTS.md "Architecture",
 * src/aion/*, scripts/*, deploy/*); every edge is a real data or control path.
 *
 * Nodes name a stage column and a row. `layoutMap(width)` turns them into coordinates for a
 * canvas of that width: the six stages spread out to fill the deck while text and row heights
 * stay the same size. The nightly chain reads left to right; the local AI band (LAN-201,
 * LAN-209) and the cloud demo band sit under it and only touch it through the file store,
 * the read-only API and the cockpit. `tests/archmap.test.mjs` guards overlaps and crossings.
 */

export const VIEW_H = 708;
/** Narrowest canvas on which every label still fits its box. */
export const MIN_W = 1560;
export const NODE_H = 62;

const PAD_L = 32;
const PAD_R = 52;
const ROWS = [60, 148, 236, 324];
/** Horizontal channel between the nightly grid and the AI band. */
const CHANNEL = 402;
export const AI_BAND = { y: 416, h: 172 };
export const DEMO_BAND = { y: 602, h: 94 };
export const GRID_BOTTOM = ROWS[3] + NODE_H;

export type PhaseKey = "collect" | "report" | "registry" | "serve" | "assist" | "demo";

export interface Phase {
  key: PhaseKey;
  at: string;
  en: string;
  name: string;
}

/** The nightly chain (sequential since LAN-196: only the first stage has a fixed time), then on-demand reads, the model side-commentary (one pass after the nightly batch since LAN-228), then the manual demo publish. */
export const PHASES: Phase[] = [
  { key: "collect", at: "02:30", en: "BASIC", name: "基础巡检" },
  { key: "collect", at: "随后", en: "STANDARD", name: "标准巡检" },
  { key: "report", at: "随后", en: "REPORT", name: "拂晓简报" },
  { key: "registry", at: "随后", en: "REGISTRY", name: "登记表 · 索引" },
  { key: "serve", at: "随时", en: "SERVE", name: "驾驶舱 · 问答" },
  { key: "assist", at: "13:00", en: "ASSIST", name: "模型旁路解读" },
  { key: "demo", at: "手动", en: "DEMO", name: "脱敏发布" },
];

/** Stage columns, left to right in the order the data moves. */
export const STAGES = [
  { en: "FIELD", name: "现场" },
  { en: "SCHEDULE", name: "调度" },
  { en: "COLLECT", name: "采集" },
  { en: "PARSE · STORE", name: "解析落盘" },
  { en: "ANALYZE", name: "研判" },
  { en: "SERVE", name: "呈现" },
];

type Row = number | "ai" | "aiTop" | "aiBottom" | "demo";

export interface ArchNode {
  id: string;
  no: string;
  /** Stage column, 0–5. */
  c: number;
  /** Grid row, or a slot in one of the two bands. */
  r: Row;
  /** Number of grid rows the box covers. */
  span?: number;
  title: string;
  sub: string;
  /** Contents listed inside a tall box: [name, note]. */
  lines?: [string, string][];
  /** Source location in the repository. */
  src: string;
  /** One sentence: what it does and what it never does. */
  role: string;
  phases: PhaseKey[];
}

export type Layer = "main" | "ai" | "demo";

/** Local AI nodes (LAN-201) and cloud demo nodes live in their own bands, outside the nightly chain. */
export function layerOf(n: ArchNode): Layer {
  return typeof n.r === "number" ? "main" : n.r === "demo" ? "demo" : "ai";
}

export const NODES: ArchNode[] = [
  { id: "devices", no: "N01", c: 0, r: 0, title: "网络设备", sub: "HUAWEI · H3C · DPTECH", src: "现场交换机 / 防火墙 / 负载均衡", role: "只读账号登录，只执行查看命令；从不下发配置、从不 save。", phases: ["collect"] },
  { id: "inventory", no: "N02", c: 0, r: 3, title: "设备清单", sub: "device-inventory.json", src: "config/device-inventory.json（只在本机，不入库）", role: "唯一的设备来源；采集不按主机名 / IP 猜测或硬编码。", phases: ["collect"] },
  { id: "scheduler", no: "N03", c: 1, r: 1, title: "任务计划程序", sub: "AI-OM-nightly · 02:30", src: "Windows Task Scheduler · scripts/run_nightly.ps1", role: "一个入口按序跑 basic → standard → 简报 → 登记表；纯 Python 脚本执行，运行时不调用模型。", phases: ["collect", "report", "registry"] },
  { id: "lock", no: "N04", c: 1, r: 2, title: "流水线锁", sub: "nightly · pipeline.lock", src: "scripts/run_nightly.ps1 · _pipeline_lock.ps1", role: "同一时刻只跑一段；单独运行某段时有界等锁，超时退出码 3 跳过，按手动恢复手册补。", phases: ["collect", "report", "registry"] },
  { id: "ssh", no: "N06", c: 2, r: 0, title: "SSH 会话层", sub: "PARAMIKO · HOST-KEY", src: "src/aion/ssh/client.py", role: "自研 Paramiko 客户端：主机密钥严格校验、分页处理、超时重试。", phases: ["collect"] },
  { id: "collect", no: "N07", c: 2, r: 1, title: "采集编排", sub: "aion.collect", src: "src/aion/collect.py · scripts/collect*.py", role: "逐台顺序采集；原始输出与结构化结果同时落盘。", phases: ["collect"] },
  { id: "vendors", no: "N08", c: 2, r: 2, title: "厂商插件", sub: "SUPPORTS · CMDS · PARSE", src: "src/aion/vendors/", role: "插件注册表：采集只查表，厂商差异不写死在流程里。", phases: ["collect"] },
  { id: "profiles", no: "N09", c: 2, r: 3, title: "采集 Profile", sub: "BASIC 冻结 · STANDARD", src: "src/aion/profiles/", role: "命令表定义；basic 已冻结，standard 先实机点名验证再落地。", phases: ["collect"] },
  { id: "parsers", no: "N10", c: 3, r: 1, title: "厂商解析器", sub: "6 PARSERS · 自研", src: "src/aion/parsers/", role: "三厂商 × basic / standard 输出解析，不依赖 ntc-templates。", phases: ["collect"] },
  { id: "storage", no: "N11", c: 3, r: 2, span: 2, title: "文件真源", sub: "唯一真源 · 日期 / 设备",
    lines: [["raw/", "原始输出"], ["data/", "结构化 JSON"], ["backups/", "配置备份"], ["reports/", "简报 · 登记表"]], src: "src/aion/storage.py · paths.py", role: "日期优先 + 设备 id 的目录结构；原子写入，是全系统唯一真源。", phases: ["collect", "report", "registry"] },
  { id: "report", no: "N12", c: 4, r: 0, title: "拂晓简报", sub: "analysis.json · html", src: "src/aion/report/", role: "只分析已落盘数据，生成正式拂晓简报 analysis.json 与 HTML。", phases: ["report", "registry"] },
  { id: "analysis", no: "N13", c: 4, r: 1, title: "规则引擎", sub: "P0–P3 · HEALTHY RATE", src: "src/aion/analysis/ · health.py", role: "按 docs/reporting.md 定级、算健康设备率、给出处置建议。", phases: ["report"] },
  { id: "registration", no: "N14", c: 4, r: 2, title: "登记表", sub: "registration.xlsx", src: "src/aion/registration/", role: "每日设备登记表；与拂晓简报同样只读落盘数据。", phases: ["registry"] },
  { id: "index", no: "N15", c: 5, r: 0, title: "驾驶舱索引", sub: "cockpit.sqlite", src: "src/aion/cockpit/index.py · read_model.py", role: "把拂晓简报与结构化数据编入只读索引，供历史任意一天回溯。", phases: ["registry", "serve"] },
  { id: "api", no: "N16", c: 5, r: 1, title: "只读 API", sub: "STDLIB HTTP · :8766", src: "scripts/serve_cockpit_api.py", role: "只绑 127.0.0.1；不采集、不调用模型、只放行 GET。", phases: ["serve", "demo"] },
  { id: "spa", no: "N17", c: 5, r: 3, title: "驾驶舱前端", sub: "REACT · frontend/dist", src: "frontend/", role: "离线静态前端：无 Node 运行时、无外网依赖。", phases: ["serve"] },
  { id: "entry", no: "N05", c: 5, r: 2, title: "登录 + nginx", sub: "HTTPS 443 · 个人账号", src: "deploy/aiom/ · src/aion/auth/", role: "aiom 唯一对外入口。每个请求先问登录服务（:8770）：1 小时内连错 5 次锁 15 分钟；管理员登录最长 8 小时，2 小时没有操作就要重新登录；只读账号开着页面就不掉线。通过了才转给只读 API 或问答服务，这些服务都只绑 127.0.0.1。", phases: ["serve"] },
  { id: "demo", no: "N18", c: 3, r: "demo", title: "脱敏数据集", sub: "SANITIZE · LEAK SCAN", src: "scripts/build_demo_dataset.py · aion.demo.sanitize", role: "替换主机名、IP、MAC、序列号与账号；泄漏扫描干净才写清单。", phases: ["demo"] },
  { id: "gate", no: "N19", c: 4, r: "demo", title: "云端门禁", sub: "NGINX · TLS · 门禁码", src: "aion.demo.gate · deploy/cloud-demo/", role: "门禁码散列存储，错 2 次锁定地址；所有路径先过门禁。", phases: ["demo"] },
  { id: "cloud", no: "N20", c: 5, r: "demo", title: "云端演示", sub: "SAME API · SAME UI", src: "deploy/cloud-demo/*.service", role: "同一套 API 与前端，数据根换成脱敏输出；不连现场、不采集。", phases: ["demo"] },
  { id: "llm", no: "N21", c: 2, r: "ai", title: "本地模型", sub: "开发 MAC · LM STUDIO", src: "docs/assist.md 「模型机」", role: "OpenAI 兼容接口，令牌认证，只对 aiom 开放；只收摘要与日志级，个人设备不收配置。解读与问答共用，一次只处理一个请求。", phases: ["assist", "serve"] },
  { id: "assist", no: "N22", c: 1, r: "ai", title: "AI-OM-assist", sub: "每天 13:00 · 一轮", src: "scripts/run_assist.py · aion.assist", role: "只读已落盘的数据，化名后发给模型；回答过程序检查才落盘。不进日批：每天 13:00 跑一轮（管理员也可手动立即执行），其余时间不调用模型。", phases: ["assist"] },
  { id: "queue", no: "N23", c: 0, r: "ai", title: "离线队列", sub: "queue/ · status.json", src: "src/aion/assist/queue.py", role: "模型机不在线时排队等；同一输入只解读一次，每条最多 3 次，7 天过期。", phases: ["assist"] },
  { id: "qa", no: "N26", c: 4, r: "ai", title: "问答服务", sub: "STDLIB HTTP · :8769", src: "scripts/serve_qa.py · aion.assist.qa", role: "先按规则和本机的嵌入服务（:8768，一个小模型）判断问题范围，查到平台资料才请本地模型写回答，查不到就回「无数据」。谁能用由管理员按账号开通。问题排在旁路解读前面。", phases: ["serve"] },
  { id: "briefing", no: "N24", c: 5, r: "aiBottom", title: "简报解读", sub: "AI 解读 · 仅供参考", src: "aion.assist.briefing · logs", role: "把拂晓简报讲成人话、归类未识别日志；从不改风险等级、健康设备率与日报。", phases: ["assist", "serve"] },
  { id: "faultcard", no: "N25", c: 5, r: "aiTop", title: "故障指导卡片", sub: "风险台账 · 每条风险", src: "aion.assist.fault_guide", role: "每条风险给可能原因、排查步骤与只读命令；命令由人执行，平台不执行。", phases: ["assist", "serve"] },
];

export type EdgeKind = "data" | "control" | "lookup" | "mirror";

export interface ArchEdge {
  id: string;
  from: string;
  to: string;
  kind: EdgeKind;
  phases: PhaseKey[];
  label?: string;
  /** Data moves both ways (request and answer). */
  both?: boolean;
  /** Part of the main line from the devices to the cockpit; drawn heavier. */
  main?: boolean;
}

export const EDGES: ArchEdge[] = [
  { id: "e-ssh-devices", from: "ssh", to: "devices", kind: "data", phases: ["collect"], both: true, main: true, label: "只读 SSH" },
  { id: "e-sched-lock", from: "scheduler", to: "lock", kind: "control", phases: ["collect", "report", "registry"] },
  { id: "e-lock-collect", from: "lock", to: "collect", kind: "control", phases: ["collect"] },
  { id: "e-inv-collect", from: "inventory", to: "collect", kind: "data", phases: ["collect"] },
  { id: "e-collect-ssh", from: "collect", to: "ssh", kind: "data", phases: ["collect"], both: true, main: true },
  { id: "e-collect-vendors", from: "collect", to: "vendors", kind: "lookup", phases: ["collect"] },
  { id: "e-vendors-profiles", from: "vendors", to: "profiles", kind: "lookup", phases: ["collect"] },
  { id: "e-collect-parsers", from: "collect", to: "parsers", kind: "data", phases: ["collect"], main: true },
  { id: "e-collect-raw", from: "collect", to: "storage", kind: "data", phases: ["collect"], label: "raw/" },
  { id: "e-parsers-storage", from: "parsers", to: "storage", kind: "data", phases: ["collect"], main: true, label: "data/" },
  { id: "e-storage-analysis", from: "storage", to: "analysis", kind: "data", phases: ["report"], main: true },
  { id: "e-analysis-report", from: "analysis", to: "report", kind: "data", phases: ["report"], main: true },
  { id: "e-storage-reg", from: "storage", to: "registration", kind: "data", phases: ["registry"] },
  { id: "e-report-index", from: "report", to: "index", kind: "data", phases: ["registry"], main: true },
  { id: "e-storage-index", from: "storage", to: "index", kind: "data", phases: ["registry"] },
  { id: "e-index-api", from: "index", to: "api", kind: "data", phases: ["serve"], main: true },
  { id: "e-api-entry", from: "api", to: "entry", kind: "data", phases: ["serve"], main: true, label: "GET /api" },
  { id: "e-entry-spa", from: "entry", to: "spa", kind: "data", phases: ["serve"], main: true },
  // LAN-201: model side-commentary (one pass after the nightly batch since LAN-228).
  { id: "e-storage-assist", from: "storage", to: "assist", kind: "data", phases: ["assist"], label: "只读" },
  { id: "e-assist-queue", from: "assist", to: "queue", kind: "data", phases: ["assist"], both: true },
  { id: "e-assist-llm", from: "assist", to: "llm", kind: "data", phases: ["assist"], both: true },
  { id: "e-assist-fault", from: "assist", to: "faultcard", kind: "data", phases: ["assist"] },
  { id: "e-assist-briefing", from: "assist", to: "briefing", kind: "data", phases: ["assist"], label: "检查通过的结果文件" },
  { id: "e-fault-api", from: "faultcard", to: "api", kind: "data", phases: ["assist", "serve"] },
  { id: "e-briefing-api", from: "briefing", to: "api", kind: "data", phases: ["assist", "serve"] },
  // LAN-209: cockpit Q&A.
  { id: "e-spa-qa", from: "spa", to: "qa", kind: "data", phases: ["serve"], both: true, label: "/api/qa" },
  { id: "e-storage-qa", from: "storage", to: "qa", kind: "data", phases: ["serve"] },
  { id: "e-qa-llm", from: "qa", to: "llm", kind: "data", phases: ["serve"], both: true, label: "一次一个请求" },
  // Cloud demo.
  { id: "e-storage-demo", from: "storage", to: "demo", kind: "data", phases: ["demo"] },
  { id: "e-demo-gate", from: "demo", to: "gate", kind: "data", phases: ["demo"] },
  { id: "e-gate-cloud", from: "gate", to: "cloud", kind: "data", phases: ["demo"] },
  { id: "e-api-cloud", from: "api", to: "cloud", kind: "mirror", phases: ["demo"] },
];

export type Pt = [number, number];

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface MapLayout {
  w: number;
  nodeW: number;
  cols: number[];
  boxes: Record<string, Box>;
  /** Orthogonal polyline per edge id. */
  paths: Record<string, Pt[]>;
}

/** Coordinates for a canvas `width` units wide (never narrower than MIN_W). */
export function layoutMap(width: number): MapLayout {
  const w = Math.max(MIN_W, Math.round(width));
  const nodeW = Math.round(200 + Math.min(44, (w - MIN_W) * 0.1));
  const pitch = (w - PAD_L - PAD_R - nodeW) / 5;
  const cols = STAGES.map((_, i) => Math.round(PAD_L + i * pitch));
  const gap = pitch - nodeW;

  const boxes: Record<string, Box> = {};
  for (const n of NODES) {
    const slot = (): [number, number] => {
      if (typeof n.r === "number") return [ROWS[n.r], n.span ? ROWS[n.r + n.span - 1] + NODE_H - ROWS[n.r] : NODE_H];
      if (n.r === "ai") return [AI_BAND.y + 40, NODE_H];
      if (n.r === "aiTop") return [AI_BAND.y + 22, 54];
      if (n.r === "aiBottom") return [AI_BAND.y + 104, 54];
      return [DEMO_BAND.y + 16, NODE_H];
    };
    const [y, h] = slot();
    boxes[n.id] = { x: cols[n.c], y, w: nodeW, h };
  }

  const L = (id: string, dy = 0): Pt => [boxes[id].x, boxes[id].y + boxes[id].h / 2 + dy];
  const R = (id: string, dy = 0): Pt => [boxes[id].x + nodeW, boxes[id].y + boxes[id].h / 2 + dy];
  const T = (id: string, dx = 0): Pt => [boxes[id].x + nodeW / 2 + dx, boxes[id].y];
  const B = (id: string, dx = 0): Pt => [boxes[id].x + nodeW / 2 + dx, boxes[id].y + boxes[id].h];
  /** x inside the gutter right of column c, at fraction f of its width. */
  const gutter = (c: number, f: number) => Math.round(cols[c] + nodeW + gap * f);
  /** Leave sideways, turn once at x, arrive sideways. */
  const via = (a: Pt, x: number, b: Pt): Pt[] => [a, [x, a[1]], [x, b[1]], b];
  /** Leave vertically, run along y, arrive vertically. */
  const along = (a: Pt, y: number, b: Pt): Pt[] => [a, [a[0], y], [b[0], y], b];
  const off = nodeW / 2 - 26;
  // The store is two rows tall: its exits line up with the rows on their right.
  const store = boxes.storage;
  const storeAt = (side: "l" | "r", y: number): Pt => [side === "l" ? store.x : store.x + nodeW, y];
  const row = (r: number) => ROWS[r] + NODE_H / 2;
  const trunk = w - PAD_R + 13;

  const paths: Record<string, Pt[]> = {
    "e-ssh-devices": [L("ssh"), R("devices")],
    "e-sched-lock": [B("scheduler"), T("lock")],
    "e-lock-collect": via(R("lock"), gutter(1, 0.36), L("collect")),
    "e-inv-collect": via(R("inventory"), gutter(1, 0.68), L("collect", 17)),
    "e-collect-ssh": [T("collect"), B("ssh")],
    "e-collect-vendors": [B("collect"), T("vendors")],
    "e-vendors-profiles": [B("vendors"), T("profiles")],
    "e-collect-parsers": [R("collect"), L("parsers")],
    "e-collect-raw": via(R("collect", 17), gutter(2, 0.5), storeAt("l", row(2))),
    "e-parsers-storage": [B("parsers"), T("storage")],
    "e-storage-analysis": via(storeAt("r", row(2) - 14), gutter(3, 0.5), L("analysis")),
    "e-analysis-report": [T("analysis"), B("report")],
    "e-storage-reg": [storeAt("r", row(2) + 6), L("registration", 6)],
    "e-report-index": [R("report"), L("index")],
    "e-storage-index": via(storeAt("r", row(3)), gutter(4, 0.5), L("index", 17)),
    "e-index-api": [B("index"), T("api")],
    "e-api-entry": [B("api"), T("entry")],
    "e-entry-spa": [B("entry"), T("spa")],
    "e-storage-assist": along(B("storage", -off), CHANNEL, T("assist")),
    "e-assist-queue": [L("assist"), R("queue")],
    "e-assist-llm": [R("assist"), L("llm")],
    "e-assist-briefing": [B("assist"), [B("assist")[0], L("briefing")[1]], L("briefing")],
    "e-assist-fault": [B("assist"), [B("assist")[0], L("briefing")[1]], [gutter(4, 0.5), L("briefing")[1]], [gutter(4, 0.5), L("faultcard")[1]], L("faultcard")],
    "e-fault-api": via(R("faultcard"), trunk, R("api", 12)),
    "e-briefing-api": via(R("briefing"), trunk, R("api", 12)),
    "e-spa-qa": along(B("spa"), CHANNEL, T("qa", off)),
    "e-storage-qa": along(B("storage", off), CHANNEL, T("qa", -off)),
    "e-qa-llm": [L("qa"), R("llm")],
    "e-storage-demo": [B("storage"), T("demo")],
    "e-demo-gate": [R("demo"), L("gate")],
    "e-gate-cloud": [R("gate"), L("cloud")],
    "e-api-cloud": via(R("api", -12), trunk + 14, R("cloud")),
  };
  return { w, nodeW, cols, boxes, paths };
}

/** Point at fraction t (0..1) along an orthogonal polyline. */
export function pointAt(pts: Pt[], lens: number[], total: number, t: number): Pt {
  let d = t * total;
  for (let i = 0; i < lens.length; i++) {
    if (d <= lens[i] || i === lens.length - 1) {
      const k = lens[i] === 0 ? 0 : Math.min(1, d / lens[i]);
      const [x1, y1] = pts[i];
      const [x2, y2] = pts[i + 1];
      return [x1 + (x2 - x1) * k, y1 + (y2 - y1) * k];
    }
    d -= lens[i];
  }
  return pts[pts.length - 1];
}

export function segLengths(pts: Pt[]): { lens: number[]; total: number } {
  const lens: number[] = [];
  for (let i = 0; i < pts.length - 1; i++) lens.push(Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]));
  return { lens, total: lens.reduce((a, b) => a + b, 0) };
}

export function pathD(pts: Pt[]): string {
  return pts.map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join(" ");
}
