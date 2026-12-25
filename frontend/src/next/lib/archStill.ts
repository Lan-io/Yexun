/**
 * LAN-263: where the components stand on the still pictures (assets/arch-wide.webp, arch-phone.webp), in per cent of
 * the picture: across and down on the wide one, across and down on the one for a phone. New pictures need new places.
 */
export const SPOTS: Record<string, readonly [number, number, number, number]> = {
  devices: [8.3, 20.1, 8.8, 18.8], // 网络设备
  inventory: [11.1, 51.6, 11.2, 51.7], // 设备清单
  scheduler: [22.1, 28.1, 23.6, 27.3], // 任务计划程序
  lock: [23.5, 37.9, 24.7, 38.6], // 流水线锁
  ssh: [33.6, 15.8, 36.5, 15.3], // SSH 会话层
  collect: [35.3, 25.3, 37.8, 25.8], // 采集编排
  vendors: [36.8, 34.2, 38.7, 36.2], // 厂商插件
  profiles: [38.4, 44.9, 40, 47.4], // 采集 Profile
  parsers: [47.9, 22, 51.4, 23.5], // 厂商解析器
  storage: [50.9, 34.8, 53.6, 39.7], // 文件真源
  report: [58, 11.1, 63.8, 11.6], // 拂晓简报
  analysis: [60.5, 19.1, 65.3, 21.9], // 规则引擎
  registration: [62.5, 28.9, 66.7, 32.8], // 登记表
  index: [70, 7.7, 77.3, 9.5], // 驾驶舱索引
  api: [72.4, 16.8, 79.2, 20.2], // 只读 API
  entry: [75.1, 24.9, 80.9, 29.9], // 登录 + nginx
  spa: [77.8, 34.6, 82.8, 41.3], // 驾驶舱前端
  queue: [12.8, 71.1, 12.5, 70.4], // 离线队列
  assist: [27.2, 67.5, 27.3, 68], // AI-OM-assist
  llm: [41.4, 63.3, 41.8, 66.1], // 本地模型
  qa: [68.8, 57.5, 70.9, 62], // 问答服务
  faultcard: [81.5, 51, 84.8, 56.9], // 故障指导卡片
  briefing: [84.5, 61.4, 86.5, 67.6], // 简报解读
  demo: [59.8, 84.1, 59.2, 87.1], // 脱敏数据集
  gate: [74.2, 79.9, 73.8, 84.7], // 云端门禁
  cloud: [88.3, 76.3, 88.8, 82.8], // 云端演示
};
