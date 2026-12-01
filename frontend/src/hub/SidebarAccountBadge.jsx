import React from "react";
import { ArrowUpRight } from "lucide-react";
import { C, FONT_BODY } from "../tokens";
import { AdminCrown } from "../components/AdminCrown";
import { useBrand } from "../brand/BrandContext";

// The brand's own mark: its logo when it has one, else its short name on a tile in the brand's colour.
export function BrandMark({ brand, size = 32 }) {
  if (brand.logoUrl) return <img src={brand.logoUrl} alt="" width={size} height={size} style={{ flexShrink: 0, borderRadius: 6, objectFit: "contain" }} />;
  const text = String(brand.shortName || brand.name || "").slice(0, 4).toLowerCase();
  return (
    <svg width={size} height={size} viewBox="0 0 36 36" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label={`${brand.name} logo`}
      style={{ flexShrink: 0, borderRadius: 9 }}>
      <rect width="36" height="36" rx="9" style={{ fill: `color-mix(in srgb, ${brand.accent || "#006972"} 22%, #fff)` }} />
      <text x="18" y="22" style={{ fill: `color-mix(in srgb, ${brand.accent || "#006972"} 75%, #000)` }} fontFamily="system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif" fontSize={text.length > 3 ? 11 : 14}
        fontWeight="800" letterSpacing="-0.5px" textAnchor="middle">{text}</text>
    </svg>
  );
}

// Under the credits in the sidebar, for an account whose brand has its own account link (a brand setting: theme.accountLink), e.g.
// FSB members' link to their FSB account. Nothing for anyone else. Which accounts see it is the brand's choice, never a list of usernames.
export function SidebarAccountBadge({ operator, collapsed = false, brand: given = null }) {
  const fromContext = useBrand();
  const brand = given || fromContext;
  const link = brand && brand.active ? brand.accountLink : null;
  if (!link) return null;
  const label = link.label || brand.name;
  const common = { href: link.url, target: "_blank", rel: "noopener noreferrer", "aria-label": `${label} website (opens in new tab)` };

  if (collapsed) {
    return (
      <a {...common} className="sb-fsb-badge sb-fsb-badge--collapsed" title={`${label} (opens in new tab)`}
        style={{ display: "flex", justifyContent: "center", alignItems: "center", padding: "8px 0", textDecoration: "none" }}>
        <BrandMark brand={brand} size={28} />
      </a>
    );
  }
  return (
    <a {...common} className="sb-fsb-badge" title={`Open ${label} (opens in new tab)`}
      style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 10px", marginTop: 2, fontFamily: FONT_BODY, textDecoration: "none", cursor: "pointer" }}>
      <BrandMark brand={brand} size={34} />
      <div style={{ display: "flex", flexDirection: "column", minWidth: 0, overflow: "hidden", flex: 1 }}>
        <span style={{ fontSize: 13, fontWeight: 600, color: "var(--ui-side-strong, #F0F4F8)", lineHeight: 1.25, whiteSpace: "nowrap", overflow: "hidden",
          textOverflow: "ellipsis", letterSpacing: "-0.01em" }}>{label}</span>
        <span style={{ fontSize: 11, fontWeight: 500, color: "var(--ui-side-muted, #9BA3B4)", lineHeight: 1.35, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          {brand.shortName ? `${brand.shortName} account` : "Your account"}<AdminCrown operator={operator} size={11} />
        </span>
      </div>
      <ArrowUpRight size={15} strokeWidth={1.75} aria-hidden="true" style={{ flexShrink: 0, color: "var(--ui-side-muted, #9BA3B4)" }} />
    </a>
  );
}
