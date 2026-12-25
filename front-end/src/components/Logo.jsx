import React from "react";

// The wordmark is used as a mask, so it takes the text colour around it and
// stays visible on navy and on cream. Pass a label unless nearby text names it.
const RATIO = 1086 / 210;
const MASK = "url(/logo-wordmark.png) center / contain no-repeat";

export default function Logo({ height = 24, label, className = "" }) {
  return (
    <span
      {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}
      className={`inline-block shrink-0 ${className}`}
      style={{
        height, aspectRatio: String(RATIO), backgroundColor: "currentColor",
        WebkitMask: MASK, mask: MASK, forcedColorAdjust: "none",
      }}
    />
  );
}
