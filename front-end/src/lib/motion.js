/** True when the visitor's system asks for less motion. */
export function prefersReducedMotion() {
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch {
    return true; // can't tell, so don't animate
  }
}
