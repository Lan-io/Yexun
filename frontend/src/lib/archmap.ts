/**
 * System map for the architecture module (LAN-160).
 *
 * Every node is a real component of this repository (AGENTS.md "Architecture",
 * src/aion/*, scripts/*, deploy/cloud-demo/*); every edge is a real data or control
 * path. Coordinates live in a 1440 × 848 viewBox. LAN-201: the daytime model
 * side-commentary band (AI-OM-assist) sits between the nightly grid and the cloud demo band.
 * LAN-209: the Q&A service shares that band and the model host.
 */

export const VIEW_W = 1440;
export const VIEW_H = 848;
export const NODE_W = 176;
export const NODE_H = 62;

export const COLS = [32, 262, 492, 742, 992, 1232];
const ROWS = [92, 196, 300, 404];
const AI_BAND = 572;
const BAND = 740;

export type PhaseKey = "collect" | "report" | "registry" | "serve" | "assist" | "demo";

export interface Phase {
  key: PhaseKey;
  at: string;
  en: string;
  name: string;
}

/** The nightly chain, then on-demand reads, the daytime model side-commentary, then the manual demo publish. */
export const PHASES: Phase[] = [
  { key: "collect", at: "02:30", en: "BASIC", name: "基础巡检" },
  { key: "collect", at: "03:30", en: "STANDARD", name: "标准巡检" },
  { key: "report", at: "04:00", en: "REPORT", name: "拂晓简报研判" },
  { key: "registry", at: "04:15", en: "REGISTRY", name: "登记表 · 索引" },
  { key: "serve", at: "ON CALL", en: "SERVE", name: "驾驶舱查询" },
  { key: "assist", at: "08–22", en: "ASSIST", name: "模型旁路解读" },
  { key: "demo", at: "MANUAL", en: "DEMO", name: "脱敏发布" },
];

export const COLUMN_HEADS = [
  { en: "FIELD", name: "现场" },
  { en: "SCHEDULE", name: "调度" },
  { en: "COLLECT", name: "采集" },
  { en: "PARSE · STORE", name: "解析落盘" },
  { en: "ANALYZE", name: "研判" },
  { en: "SERVE", name: "呈现" },
];

export interface ArchNode {
  id: string;
  no: string;
  x: number;
  y: number;
  title: string;
  sub: string;
  /** Source location in the repository. */
  src: string;
  /** One sentence: what it does and what it never does. */
  role: string;
  phases: PhaseKey[];
  band?: boolean;
  /** LAN-201: daytime model side-commentary, outside the nightly chain. */
  ai?: boolean;
}

const at = (col: number, row: number) => ({ x: COLS[col], y: ROWS[row] });
const band = (col: number) => ({ x: COLS[col], y: BAND, band: true });
const aiBand = (col: number) => ({ x: COLS[col], y: AI_BAND, ai: true });

export const NODES: ArchNode[] = [
  { id: "devices", no: "N01", ...at(0, 0), title: "网络设备", sub: "HUAWEI · H3C · DPTECH", src: "现场交换机 / 防火墙 / 负载均衡", role: "只读账号登录，只执行查看命令；从不下发配置、从不 save。", phases: ["collect"] },
  { id: "inventory", no: "N02", ...at(0, 2), title: "设备清单", sub: "device-inventory.json", src: "docs/device-inventory.json", role: "唯一的设备来源；采集不按主机名 / IP 猜测或硬编码。", phases: ["collect"] },
  { id: "scheduler", no: "N03", ...at(1, 0), title: "任务计划程序", sub: "AI-OM-NIGHTLY · 02:30 顺序四段", src: "Windows Task Scheduler · scripts/run_nightly.ps1", role: "一个入口按序跑 basic → standard → 简报 → 登记表；纯 Python 脚本执行，运行时不调用模型。", phases: ["collect", "report", "registry"] },
  { id: "lock", no: "N04", ...at(1, 1), title: "流水线锁", sub: "nightly.lock · pipeline.lock", src: "scripts/run_nightly.ps1 · _pipeline_lock.ps1", role: "同一时刻只跑一段；单独运行某段时有界等锁，超时退出码 3 跳过，按手动恢复手册补。", phases: ["collect", "report", "registry"] },
  { id: "ssh", no: "N06", ...at(2, 0), title: "SSH 会话层", sub: "PARAMIKO · HOST-KEY", src: "src/aion/ssh/client.py", role: "自研 Paramiko 客户端：主机密钥严格校验、分页处理、超时重试。", phases: ["collect"] },
  { id: "collect", no: "N07", ...at(2, 1), title: "采集编排", sub: "aion.collect", src: "src/aion/collect.py · scripts/collect*.py", role: "逐台顺序采集；原始输出与结构化结果同时落盘。", phases: ["collect"] },
  { id: "vendors", no: "N08", ...at(2, 2), title: "厂商插件", sub: "SUPPORTS · CMDS · PARSE", src: "src/aion/vendors/", role: "插件注册表：采集只查表，厂商差异不写死在流程里。", phases: ["collect"] },
  { id: "profiles", no: "N09", ...at(2, 3), title: "采集 Profile", sub: "BASIC 冻结 · STANDARD", src: "src/aion/profiles/", role: "命令表定义；basic 已冻结，standard 先实机点名验证再落地。", phases: ["collect"] },
  { id: "parsers", no: "N10", ...at(3, 1), title: "厂商解析器", sub: "6 PARSERS · 自研", src: "src/aion/parsers/", role: "三厂商 × basic / standard 输出解析，不依赖 ntc-templates。", phases: ["collect"] },
  { id: "storage", no: "N11", ...at(3, 2), title: "文件真源", sub: "raw/ · data/ · backups/", src: "src/aion/storage.py · paths.py", role: "日期优先 + 设备 id 的目录结构；原子写入，是全系统唯一真源。", phases: ["collect", "report", "registry"] },
  { id: "report", no: "N12", ...at(4, 0), title: "拂晓简报", sub: "analysis.json · html", src: "src/aion/report/", role: "只分析已落盘数据，生成正式拂晓简报 analysis.json 与 HTML。", phases: ["report", "registry"] },
  { id: "analysis", no: "N13", ...at(4, 1), title: "规则引擎", sub: "P0–P3 · HEALTHY RATE", src: "src/aion/analysis/ · health.py", role: "按 docs/reporting.md 定级、算健康设备率、给出处置建议。", phases: ["report"] },
  { id: "registration", no: "N14", ...at(4, 2), title: "登记表", sub: "registration.xlsx", src: "src/aion/registration/", role: "每日设备登记表；与拂晓简报同样只读落盘数据。", phases: ["registry"] },
  { id: "index", no: "N15", ...at(5, 1), title: "驾驶舱索引", sub: "cockpit.sqlite", src: "src/aion/cockpit/index.py · read_model.py", role: "把拂晓简报与结构化数据编入只读索引，供历史任意一天回溯。", phases: ["registry", "serve"] },
  { id: "api", no: "N16", ...at(5, 2), title: "只读 API", sub: "STDLIB HTTP · :8766", src: "scripts/serve_cockpit_api.py", role: "只绑 127.0.0.1；不采集、不调用模型、只放行 GET。", phases: ["serve", "demo"] },
  { id: "spa", no: "N17", ...at(5, 3), title: "驾驶舱前端", sub: "REACT · frontend/dist", src: "frontend/", role: "离线静态前端：无 Node 运行时、无外网依赖。", phases: ["serve"] },
  { id: "demo", no: "N18", ...band(3), title: "脱敏数据集", sub: "SANITIZE · LEAK SCAN", src: "scripts/build_demo_dataset.py · aion.demo.sanitize", role: "替换主机名、IP、MAC、序列号与账号；泄漏扫描干净才写清单。", phases: ["demo"] },
  { id: "gate", no: "N19", ...band(4), title: "门禁 + nginx", sub: "TLS · AUTH · :8767", src: "aion.demo.gate · deploy/cloud-demo/", role: "门禁码散列存储，错 2 次锁定地址；所有路径先过门禁。", phases: ["demo"] },
  { id: "cloud", no: "N20", ...band(5), title: "云端演示", sub: "SAME API · SAME UI", src: "deploy/cloud-demo/*.service", role: "同一套 API 与前端，数据根换成脱敏输出；不连现场、不采集。", phases: ["demo"] },
  { id: "llm", no: "N21", ...aiBand(0), title: "本地模型", sub: "开发 MAC · LM STUDIO", src: "docs/assist.md 「模型机」", role: "OpenAI 兼容接口，令牌认证，只对 aiom 开放；只收摘要与日志级，个人设备不收配置。解读与问答共用，一次只处理一个请求。", phases: ["assist", "serve"] },
  { id: "assist", no: "N22", ...aiBand(1), title: "AI-OM-assist", sub: "白天任务 · 每 30 分钟", src: "scripts/run_assist.py · aion.assist", role: "只读已落盘的数据，化名后发给模型；回答过程序检查才落盘。不进日批，日批锁被占时不动。", phases: ["assist"] },
  { id: "queue", no: "N23", ...aiBand(2), title: "离线队列", sub: "assist/queue · status.json", src: "src/aion/assist/queue.py", role: "模型机不在线时排队等；同一输入只解读一次，每条最多 3 次，7 天过期。", phases: ["assist"] },
  { id: "qa", no: "N26", ...aiBand(3), title: "问答服务", sub: "STDLIB HTTP · :8769", src: "scripts/serve_qa.py · aion.assist.qa", role: "门禁之外另有口令；先按规则和本机嵌入小模型判范围，查到平台资料才请本地模型写回答，查不到就回「无数据」。问题排在白天解读前面。", phases: ["serve"] },
  { id: "briefing", no: "N24", ...aiBand(4), title: "简报解读", sub: "AI 解读 · 仅供参考", src: "aion.assist.briefing · logs", role: "把拂晓简报讲成人话、归类未识别日志；从不改风险等级、健康设备率与日报。", phases: ["assist", "serve"] },
  { id: "faultcard", no: "N25", ...aiBand(5), title: "故障指导卡片", sub: "风险台账 · 每条风险", src: "aion.assist.fault_guide", role: "每条风险给可能原因、排查步骤与只读命令；命令由人执行，平台不执行。", phases: ["assist", "serve"] },
];

export type EdgeKind = "data" | "control" | "lookup" | "mirror";

export interface ArchEdge {
  id: string;
  from: string;
  to: string;
  kind: EdgeKind;
  phases: PhaseKey[];
  /** Orthogonal polyline in viewBox units. */
  pts: [number, number][];
  label?: string;
  both?: boolean;
}

const mid = (col: number) => COLS[col] + NODE_W / 2;
const right = (col: number) => COLS[col] + NODE_W;
const cy = (row: number) => ROWS[row] + NODE_H / 2;
const acy = AI_BAND + NODE_H / 2;

export const EDGES: ArchEdge[] = [
  { id: "e-sched-lock", from: "scheduler", to: "lock", kind: "control", phases: ["collect", "report", "registry"], pts: [[mid(1), ROWS[0] + NODE_H], [mid(1), ROWS[1]]] },
  { id: "e-lock-collect", from: "lock", to: "collect", kind: "control", phases: ["collect"], pts: [[right(1), cy(1)], [COLS[2], cy(1)]] },
  {
    id: "e-inv-collect",
    from: "inventory",
    to: "collect",
    kind: "data",
    phases: ["collect"],
    pts: [[right(0), cy(2)], [COLS[2] - 26, cy(2)], [COLS[2] - 26, cy(1) + 16], [COLS[2], cy(1) + 16]],
  },
  { id: "e-collect-ssh", from: "collect", to: "ssh", kind: "control", phases: ["collect"], pts: [[mid(2), ROWS[1]], [mid(2), ROWS[0] + NODE_H]] },
  {
    id: "e-ssh-devices",
    from: "ssh",
    to: "devices",
    kind: "data",
    phases: ["collect"],
    both: true,
    label: "READ-ONLY SSH",
    pts: [[mid(2), ROWS[0]], [mid(2), 66], [mid(0), 66], [mid(0), ROWS[0]]],
  },
  { id: "e-collect-vendors", from: "collect", to: "vendors", kind: "lookup", phases: ["collect"], pts: [[mid(2), ROWS[1] + NODE_H], [mid(2), ROWS[2]]] },
  { id: "e-vendors-profiles", from: "vendors", to: "profiles", kind: "lookup", phases: ["collect"], pts: [[mid(2), ROWS[2] + NODE_H], [mid(2), ROWS[3]]] },
  { id: "e-collect-parsers", from: "collect", to: "parsers", kind: "data", phases: ["collect"], pts: [[right(2), cy(1) - 8], [COLS[3], cy(1) - 8]] },
  {
    id: "e-collect-raw",
    from: "collect",
    to: "storage",
    kind: "data",
    phases: ["collect"],
    label: "raw/",
    pts: [[right(2), cy(1) + 12], [COLS[3] - 30, cy(1) + 12], [COLS[3] - 30, cy(2)], [COLS[3], cy(2)]],
  },
  { id: "e-parsers-storage", from: "parsers", to: "storage", kind: "data", phases: ["collect"], label: "data/", pts: [[mid(3), ROWS[1] + NODE_H], [mid(3), ROWS[2]]] },
  {
    id: "e-storage-analysis",
    from: "storage",
    to: "analysis",
    kind: "data",
    phases: ["report"],
    pts: [[right(3), cy(2) - 14], [COLS[4] - 32, cy(2) - 14], [COLS[4] - 32, cy(1)], [COLS[4], cy(1)]],
  },
  { id: "e-analysis-report", from: "analysis", to: "report", kind: "data", phases: ["report"], pts: [[mid(4), ROWS[1]], [mid(4), ROWS[0] + NODE_H]] },
  { id: "e-storage-reg", from: "storage", to: "registration", kind: "data", phases: ["registry"], pts: [[right(3), cy(2) + 8], [COLS[4], cy(2) + 8]] },
  {
    id: "e-report-index",
    from: "report",
    to: "index",
    kind: "data",
    phases: ["registry"],
    pts: [[right(4), cy(0)], [COLS[5] - 32, cy(0)], [COLS[5] - 32, cy(1) - 10], [COLS[5], cy(1) - 10]],
  },
  {
    id: "e-storage-index",
    from: "storage",
    to: "index",
    kind: "data",
    phases: ["registry"],
    pts: [[mid(3) + 30, ROWS[2] + NODE_H], [mid(3) + 30, ROWS[3] - 18], [COLS[5] - 18, ROWS[3] - 18], [COLS[5] - 18, cy(1) + 12], [COLS[5], cy(1) + 12]],
  },
  { id: "e-index-api", from: "index", to: "api", kind: "data", phases: ["serve"], pts: [[mid(5), ROWS[1] + NODE_H], [mid(5), ROWS[2]]] },
  { id: "e-api-spa", from: "api", to: "spa", kind: "data", phases: ["serve"], label: "GET /api", pts: [[mid(5), ROWS[2] + NODE_H], [mid(5), ROWS[3]]] },
  {
    id: "e-storage-demo",
    from: "storage",
    to: "demo",
    kind: "data",
    phases: ["demo"],
    pts: [
      [COLS[3] + 44, ROWS[2] + NODE_H],
      [COLS[3] + 44, AI_BAND - 66],
      [COLS[3] - 20, AI_BAND - 66],
      [COLS[3] - 20, BAND + NODE_H / 2],
      [COLS[3], BAND + NODE_H / 2],
    ],
  },
  { id: "e-demo-gate", from: "demo", to: "gate", kind: "data", phases: ["demo"], pts: [[right(3), BAND + NODE_H / 2], [COLS[4], BAND + NODE_H / 2]] },
  { id: "e-gate-cloud", from: "gate", to: "cloud", kind: "data", phases: ["demo"], pts: [[right(4), BAND + NODE_H / 2], [COLS[5], BAND + NODE_H / 2]] },
  {
    id: "e-api-cloud",
    from: "api",
    to: "cloud",
    kind: "mirror",
    phases: ["demo"],
    pts: [[right(5), cy(2)], [right(5) + 16, cy(2)], [right(5) + 16, BAND + NODE_H / 2], [right(5), BAND + NODE_H / 2]],
  },
  // LAN-201: daytime model side-commentary (outside the nightly chain).
  {
    id: "e-storage-assist",
    from: "storage",
    to: "assist",
    kind: "data",
    phases: ["assist"],
    label: "只读",
    pts: [[COLS[3] + 16, ROWS[2] + NODE_H], [COLS[3] + 16, AI_BAND - 14], [mid(1), AI_BAND - 14], [mid(1), AI_BAND]],
  },
  { id: "e-assist-llm", from: "assist", to: "llm", kind: "data", phases: ["assist"], both: true, label: "令牌 · 化名", pts: [[COLS[1], acy], [right(0), acy]] },
  { id: "e-assist-queue", from: "assist", to: "queue", kind: "data", phases: ["assist"], both: true, pts: [[right(1), acy], [COLS[2], acy]] },
  { id: "e-queue-briefing", from: "queue", to: "briefing", kind: "data", phases: ["assist"], label: "结果文件", pts: [[mid(2), AI_BAND + NODE_H], [mid(2), AI_BAND + NODE_H + 14], [mid(4), AI_BAND + NODE_H + 14], [mid(4), AI_BAND + NODE_H]] },
  {
    id: "e-queue-fault",
    from: "queue",
    to: "faultcard",
    kind: "data",
    phases: ["assist"],
    pts: [[mid(2), AI_BAND + NODE_H], [mid(2), AI_BAND + NODE_H + 14], [mid(5), AI_BAND + NODE_H + 14], [mid(5), AI_BAND + NODE_H]],
  },
  {
    id: "e-briefing-api",
    from: "briefing",
    to: "api",
    kind: "data",
    phases: ["assist", "serve"],
    pts: [[mid(4), AI_BAND], [mid(4), ROWS[3] + NODE_H / 2], [COLS[5] - 36, ROWS[3] + NODE_H / 2], [COLS[5] - 36, cy(2) + 6], [COLS[5], cy(2) + 6]],
  },
  {
    id: "e-fault-api",
    from: "faultcard",
    to: "api",
    kind: "data",
    phases: ["assist", "serve"],
    pts: [[COLS[5], acy - 10], [COLS[5] - 8, acy - 10], [COLS[5] - 8, cy(2) + 22], [COLS[5], cy(2) + 22]],
  },
  // LAN-209: cockpit Q&A.
  {
    id: "e-spa-qa",
    from: "spa",
    to: "qa",
    kind: "data",
    phases: ["serve"],
    both: true,
    label: "/api/qa",
    pts: [[mid(5), ROWS[3] + NODE_H], [mid(5), AI_BAND - 28], [COLS[3] + 130, AI_BAND - 28], [COLS[3] + 130, AI_BAND]],
  },
  { id: "e-storage-qa", from: "storage", to: "qa", kind: "data", phases: ["serve"], pts: [[COLS[3] + 72, ROWS[2] + NODE_H], [COLS[3] + 72, AI_BAND]] },
  {
    id: "e-qa-llm",
    from: "qa",
    to: "llm",
    kind: "data",
    phases: ["serve"],
    both: true,
    pts: [[COLS[3] + 30, AI_BAND + NODE_H], [COLS[3] + 30, AI_BAND + NODE_H + 28], [mid(0), AI_BAND + NODE_H + 28], [mid(0), AI_BAND + NODE_H]],
  },
];

export const BAND_Y = BAND;
export const AI_BAND_Y = AI_BAND;

/** Point at fraction t (0..1) along an orthogonal polyline. */
export function pointAt(pts: [number, number][], lens: number[], total: number, t: number): [number, number] {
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

export function segLengths(pts: [number, number][]): { lens: number[]; total: number } {
  const lens: number[] = [];
  for (let i = 0; i < pts.length - 1; i++) lens.push(Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]));
  return { lens, total: lens.reduce((a, b) => a + b, 0) };
}

export function pathD(pts: [number, number][]): string {
  return pts.map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join(" ");
}
