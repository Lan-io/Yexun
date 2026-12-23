/** LAN-243: the device finder. Pure. Vendor and role match in Chinese and English. */
import type { DeviceCard } from "../../api/types";

const VENDOR: Record<string, string> = { huawei: "华为", h3c: "华三", dptech: "迪普" };
/** Other names people type for the same vendor. */
const VENDOR_ALSO: Record<string, string> = { h3c: "新华三" };

const KIND: Record<string, string> = {
  core: "核心",
  aggregation: "汇聚",
  access: "接入",
  border: "边界",
  management: "管理",
  firewall: "防火墙",
  loadbalancer: "负载均衡",
  adc: "负载均衡",
  wlc: "无线控制器",
  wlan: "无线控制器",
  switch: "交换机",
};

export function vendorName(vendor: string | null | undefined): string {
  if (!vendor) return "";
  return VENDOR[vendor.toLowerCase()] ?? vendor;
}

/** 「防火墙」 says more than 「边界」, so a device that is not a switch goes by its type. */
export function kindName(device: Pick<DeviceCard, "role" | "device_type">): string {
  const type = device.device_type ?? "";
  const key = type && type !== "switch" && KIND[type] ? type : (device.role ?? type);
  return KIND[key] ?? key;
}

export type FindRow = Pick<
  DeviceCard,
  "device_id" | "hostname" | "management_ip" | "vendor" | "model" | "model_full" | "role" | "device_type"
>;

function haystack(device: FindRow): string {
  const vendor = (device.vendor ?? "").toLowerCase();
  return [
    device.device_id,
    device.hostname,
    device.management_ip,
    device.vendor,
    vendorName(device.vendor),
    VENDOR_ALSO[vendor],
    device.model,
    device.model_full,
    device.role,
    KIND[device.role ?? ""],
    device.device_type,
    KIND[device.device_type ?? ""],
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
}

export const FIND_LIMIT = 8;

/** Every word must match. ``more`` counts the devices beyond the first ``FIND_LIMIT``. */
export function findDevices<T extends FindRow>(devices: readonly T[], query: string): { rows: T[]; more: number } {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return { rows: [], more: 0 };
  const hits = devices.filter((device) => {
    const text = haystack(device);
    return words.every((word) => text.includes(word));
  });
  return { rows: hits.slice(0, FIND_LIMIT), more: Math.max(0, hits.length - FIND_LIMIT) };
}
