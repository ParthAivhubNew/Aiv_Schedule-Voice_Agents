import React, { useEffect, useState } from "react";
import { Cpu } from "lucide-react";
import { currentAiModels, loadAiModels, modelGroups, shownModel, watchAiModels } from "../api/aiModelList";
import { getAiModelPick, onAiModelPick, setAiModelPick } from "../api/aiModelPick";
import { C, FONT_BODY } from "../tokens";
import { MyAiModelsDialog } from "./AiModels";

const MANAGE = "__manage";

// A small "which AI model" choice for any AI screen: the built-in model, the company's models and the person's own, in one list. The pick is
// this person's own, kept in this browser, and applies to every AI screen. The last entry opens the person's own models screen.
// `compact`: for inside a message box, where it is only a small icon and the name of the model in use.
export function AiModelPicker({ style, compact = false }) {
  const [list, setList] = useState(currentAiModels);
  const [pick, setPick] = useState(getAiModelPick);
  const [managing, setManaging] = useState(false);
  useEffect(() => {
    const offList = watchAiModels(setList);
    const offPick = onAiModelPick(setPick);
    loadAiModels().then(setList);
    return () => {
      offList();
      offPick();
    };
  }, []);
  if (!list) return null;
  const change = (e) => (e.target.value === MANAGE ? setManaging(true) : setAiModelPick(e.target.value));
  return (
    <>
      <label title="The AI model that answers you here and on the other AI screens. You can add models of your own with your own key"
        style={{ display: "inline-flex", alignItems: "center", gap: 6, maxWidth: "100%", padding: compact ? "2px 2px 2px 6px" : "2px 4px 2px 10px", border: compact ? "1px solid transparent" : `1px solid ${C.border}`, borderRadius: 999, background: compact ? "transparent" : C.surface, color: C.slate, fontFamily: FONT_BODY, fontSize: 12.5, minWidth: 0, ...style }}>
        <Cpu size={13} aria-hidden="true" style={{ flex: "none" }} />
        {compact ? null : <span style={{ flex: "none" }}>Model</span>}
        <select aria-label="AI model" value={shownModel(list, pick)} onChange={change}
          style={{ minWidth: 0, maxWidth: compact ? 170 : 200, height: 24, border: 0, background: "transparent", color: compact ? C.slate : C.textInk, fontFamily: FONT_BODY, fontSize: 12.5, fontWeight: compact ? 500 : 600, cursor: "pointer", textOverflow: "ellipsis" }}>
          {modelGroups(list).map((g) => (
            <optgroup key={g.title} label={g.title}>
              {g.choices.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
            </optgroup>
          ))}
          <option value={MANAGE}>Add or manage my own models…</option>
        </select>
      </label>
      {managing ? <MyAiModelsDialog onClose={() => setManaging(false)} /> : null}
    </>
  );
}
