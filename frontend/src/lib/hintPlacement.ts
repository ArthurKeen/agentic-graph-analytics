const GAP = 8;
const EDGE = 8;

interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
  width: number;
}

/** Under the control, or above it when there is no room, and always on screen.
 * `beside` is for lists and menus, where under would cover the next choice. */
export function placeHint(
  target: Box,
  bubble: { width: number; height: number },
  viewport: { width: number; height: number },
  beside = false
): { left: number; top: number } {
  const right = target.right + GAP;
  if (beside && right + bubble.width + EDGE <= viewport.width) {
    return {
      left: right,
      top: Math.max(EDGE, Math.min(target.top, viewport.height - bubble.height - EDGE))
    };
  }
  const below = target.bottom + GAP;
  const fitsBelow = below + bubble.height + EDGE <= viewport.height;
  const above = target.top - GAP - bubble.height;
  const centered = target.left + target.width / 2 - bubble.width / 2;
  return {
    left: Math.max(EDGE, Math.min(centered, viewport.width - bubble.width - EDGE)),
    top: fitsBelow || above < EDGE ? below : above
  };
}
