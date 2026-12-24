/**
 * LAN-263: can this computer draw the architecture in space? Asked before the 3D part is loaded. Without a graphics
 * card the processor computes every picture, a second or more for each, and the page hangs; then the still picture
 * stands there from the start. In doubt the answer is yes: a real card must never be taken for none.
 */

/** Names of drawing in software: Chrome, Linux, Windows without a driver or over remote desktop, macOS. */
const SOFTWARE = /swiftshader|llvmpipe|lavapipe|softpipe|swrast|\bwarp\b|basic (render|display)|gdi generic|software/i;

export const drawnInSoftware = (renderer: string): boolean => SOFTWARE.test(renderer);

export function canSpace(newCanvas: () => HTMLCanvasElement = () => document.createElement("canvas")): boolean {
  // The browser's own word first; Safari does not know this wish, and some versions of Chrome pass over it. Firefox
  // also says no when only its own pages are put together without the card, so a no is asked again without the wish,
  // on a new canvas: only the second no, or a name of drawing in software, means no card.
  const gl = newCanvas().getContext("webgl2", { failIfMajorPerformanceCaveat: true }) ?? newCanvas().getContext("webgl2");
  if (!gl) return false;
  // Firefox tells the card at once and complains about the extension; Chrome and Safari tell it only there.
  const plain = String(gl.getParameter(gl.RENDERER) ?? "");
  const more = /^(webkit webgl|)$/i.test(plain) ? gl.getExtension("WEBGL_debug_renderer_info") : null;
  const renderer = more ? String(gl.getParameter(more.UNMASKED_RENDERER_WEBGL) ?? "") : plain;
  // A browser keeps only a few of these at a time: give it back.
  gl.getExtension("WEBGL_lose_context")?.loseContext();
  return !drawnInSoftware(renderer);
}
