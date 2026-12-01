import React from "react";

// The Outreach by Aivhub logo: a disc with an arrow breaking out of it, up and to the right (outreach: from you, out to them).
// It is always Outreach's, for every company and brand (decided 2026-11-26, plan 13): a company's own name and logo appear only in the
// account badge at the bottom of an app's sidebar (SidebarAccountBadge). tone "dark" is the mint for dark backgrounds (the sidebar);
// the default is a deeper teal that reads on white. `outreach` and `accentTile` (old props callers still pass) make no difference.
export const LOGO_MINT = "#90E3CF";
export const LOGO_TEAL = "#0E9479";

export function BrandMark({ size = 36, tone = "light" }) {
  return (
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="2 2 38 38" width={size} height={size} role="img" aria-label="Outreach"
      style={{ display: "block", flexShrink: 0 }}>
      <g fill={tone === "dark" ? LOGO_MINT : LOGO_TEAL}>
        <path d="M5 23A14 14 0 0 1 23 5l-4.7 4.7A8 8 0 1 0 30.3 21.7l4.7-4.7A14 14 0 1 1 5 23Z" />
        <path d="M23 3h14v14l-5-5-10 10-4-4 10-10Z" />
      </g>
    </svg>
  );
}

// The logo with the name stacked beside it: "Outreach", and a small "BY AIVHUB" under it.
// `size` is the logo's; the name scales with it. `dark` is for dark backgrounds.
export function BrandLockup({ size = 34, dark = false }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 10 }}>
      <BrandMark size={size} tone={dark ? "dark" : "light"} />
      <span style={{ display: "flex", flexDirection: "column", lineHeight: 1.15, textAlign: "left" }}>
        <span style={{ fontFamily: "'Inter', sans-serif", fontWeight: 600, fontSize: Math.round(size * 0.53), letterSpacing: "-0.01em", color: dark ? "#FFFFFF" : "#111827" }}>
          Outreach
        </span>
        <span style={{ fontFamily: "'Inter', sans-serif", fontWeight: 500, fontSize: 10.5, letterSpacing: "0.12em", color: dark ? "#9BA3B4" : "#6B7280" }}>
          BY AIVHUB
        </span>
      </span>
    </span>
  );
}
