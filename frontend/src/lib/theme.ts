/** Light, dark, or whatever the system says. Kept per browser. */

export type Theme = "system" | "light" | "dark";

const KEY = "yexun-theme";

export const THEMES: { key: Theme; label: string }[] = [
  { key: "system", label: "跟随系统" },
  { key: "light", label: "亮" },
  { key: "dark", label: "暗" },
];

export function asTheme(value: string | null | undefined): Theme {
  return value === "light" || value === "dark" ? value : "system";
}

export function readTheme(): Theme {
  try {
    return asTheme(window.localStorage.getItem(KEY));
  } catch {
    return "system";
  }
}

/** Without the attribute the stylesheet follows prefers-color-scheme. */
export function applyTheme(theme: Theme): void {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}

export function saveTheme(theme: Theme): void {
  applyTheme(theme);
  try {
    if (theme === "system") window.localStorage.removeItem(KEY);
    else window.localStorage.setItem(KEY, theme);
  } catch {
    // Storage may be off in a restricted browser: the choice then lasts until the reload.
  }
}
