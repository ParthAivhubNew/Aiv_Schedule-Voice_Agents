import React from "react";
import { Eye, Image as ImageIcon } from "lucide-react";
import { Spinner } from "../../app/Loader";
import { C, FONT_BODY } from "../../tokens";

// Under the assistant's "Write these posts" card once it was pressed: each post it started, with what the AI wrote for it (the caption
// and the prompt its picture is drawn from) as that arrives, and a Preview button that opens the post itself, where the picture is
// shown and the words or the picture can be changed.

const text = { fontFamily: FONT_BODY, fontSize: 12.5, color: C.textInk, lineHeight: 1.45 };
const muted = { ...text, color: C.slate };
const cap = (v) => { const t = String(v || ""); return t ? t[0].toUpperCase() + t.slice(1) : ""; };

// Where one post stands: still being written, ready, or no longer on the calendar.
export function postState(post) {
  if (!post) return "gone";
  if (post.enriching || (!post.caption && !post.lastError)) return "writing";
  return post.lastError && !post.caption ? "failed" : "ready";
}

export function WrittenPosts({ ids, postOf, onOpen }) {
  const rows = (ids || []).slice(0, 8);
  if (!rows.length || !postOf) return null;
  return (
    <div style={{ display: "grid", gap: 8, margin: "0 0 8px" }}>
      {rows.map((id) => {
        const p = postOf(id);
        const state = postState(p);
        if (state === "gone") return <div key={id} style={muted}>A post from this outline is no longer on the calendar.</div>;
        return (
          <div key={id} style={{ display: "flex", gap: 10, alignItems: "flex-start", border: `1px solid ${C.borderLight}`, borderRadius: 10, padding: 8, minWidth: 0 }}>
            <span aria-hidden="true" style={{ width: 52, height: 52, flex: "none", borderRadius: 8, overflow: "hidden", background: C.paperSoft, display: "inline-flex", alignItems: "center", justifyContent: "center", color: C.slate }}>
              {p.imageUrl ? <img src={p.imageUrl} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : state === "writing" ? <Spinner size={14} /> : <ImageIcon size={16} />}
            </span>
            <div style={{ flex: 1, minWidth: 0, display: "grid", gap: 3 }}>
              <div style={{ ...text, fontWeight: 600, overflowWrap: "anywhere" }}>{p.headline || "Post"}<span style={{ ...muted, fontWeight: 400 }}>{[p.date, p.time, cap(p.channel)].filter(Boolean).length ? ` · ${[p.date, p.time, cap(p.channel)].filter(Boolean).join(" · ")}` : ""}</span></div>
              {state === "writing" ? <div role="status" style={muted}>Work in progress: the caption and picture are being written.</div>
                : state === "failed" ? <div role="alert" style={{ ...muted, color: C.red }}>This post could not be written. Open it to try again.</div>
                : (
                  <details>
                    <summary style={{ ...muted, cursor: "pointer" }}>See the caption and the picture prompt</summary>
                    <div style={{ ...text, marginTop: 6, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}><b style={{ fontWeight: 600 }}>Caption</b>{"\n"}{p.caption}</div>
                    <div style={{ ...text, marginTop: 6, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}><b style={{ fontWeight: 600 }}>Picture prompt</b>{"\n"}{p.imagePrompt || (p.imageUrl ? "This picture has no prompt: it was added, not drawn." : "No picture is planned for this post.")}</div>
                  </details>
                )}
              {onOpen ? <div><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => onOpen(id)} title="Open this post: see its picture, and change the words or the picture"><Eye size={13} aria-hidden="true" /> Preview and change</button></div> : null}
            </div>
          </div>
        );
      })}
      {(ids || []).length > rows.length ? <div style={muted}>and {(ids || []).length - rows.length} more on the calendar</div> : null}
    </div>
  );
}
