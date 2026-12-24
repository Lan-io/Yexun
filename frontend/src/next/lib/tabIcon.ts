import dark from "../assets/tab-dark.svg";
import light from "../assets/tab-light.svg";

/**
 * The tab icon follows the colour of the tab strip, which is the system's, not the theme of the page. Two files,
 * because a style sheet inside one would be stopped by the security header of a cockpit started without nginx.
 */
export function followTabColour(): void {
  const link = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (!link) return;
  const query = window.matchMedia("(prefers-color-scheme: light)");
  const set = () => {
    link.href = query.matches ? light : dark;
  };
  set();
  query.addEventListener("change", set);
}
