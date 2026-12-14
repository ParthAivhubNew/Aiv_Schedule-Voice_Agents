import React from "react";
import { Copy } from "lucide-react";
import { copyText } from "./territoryLogic";

export function CopyName({ name, toast, label = false }) {
  const go = async (e) => {
    e.stopPropagation();
    toast?.((await copyText(name)) ? `Copied "${name}".` : "Couldn't copy. Select the name and copy it instead.");
  };
  return (
    <button type="button" className={label ? "ui-btn ui-btn--secondary ui-btn--sm" : "ui-btn ui-btn--ghost ui-btn--sm tr-copy"} onClick={go}
      aria-label={`Copy the name ${name}`} title="Copy the name">
      <Copy size={14} aria-hidden="true" />{label ? " Copy name" : null}
    </button>
  );
}
