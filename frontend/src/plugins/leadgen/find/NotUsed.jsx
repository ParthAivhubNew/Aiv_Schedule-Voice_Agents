import React from "react";
import { C } from "../../../tokens";
import { muted } from "./findParts";

export default function NotUsed({ parts = [] }) {
  if (!parts.length) return null;
  return (
    <div role="status" style={muted}>
      <b style={{ color: C.ink }}>I could not use: {parts.join(", ")}.</b> The list is not narrowed by {parts.length === 1 ? "it" : "them"}.
    </div>
  );
}
