import React, { useState } from "react";
import { createPortal } from "react-dom";
import { AssistantButton, AssistantPanel, usePanelOpen } from "../plugins/leadgen/AssistantPanel";
import { useLeadAccounts } from "../plugins/leadgen/AccountsViews";
import { useLeadLists } from "../plugins/leadgen/Lists";
import { useConnections } from "../hooks/useConnections";
import { navigateHash } from "../utils/route";
import { setPendingDraft } from "../utils/draftHandoff";
import { pendingList } from "../plugins/leadgen/openList";

// The assistant outside Leads: a button in the header of Voice and Social that opens the same chat, with the same conversation, as a
// panel over the page. Anything the chat finds or prepares opens in Leads, where it belongs. Shown only to companies that have Leads.

// Where this button is used the Workflows page is open over the home screen, so that is the screen the chat is told about.
const screen = () => ({ screen: "Workflows" });

function Dock({ open, onClose, plugin }) {
  if (plugin !== "leads") {
    return (
      <div style={{ position: "fixed", top: 0, right: 0, zIndex: 130 }}>
        <AssistantPanel plugin={plugin} workspace={screen} open={open} onClose={onClose} />
      </div>
    );
  }
  return <LeadsDock open={open} onClose={onClose} />;
}

function LeadsDock({ open, onClose }) {
  const toast = () => {};
  const listsStore = useLeadLists(toast);
  const store = useLeadAccounts(toast, listsStore.reload);
  const go = (view) => { onClose(); navigateHash(`#/leadgen/${view}`); };
  return (
    <div style={{ position: "fixed", top: 0, right: 0, zIndex: 130 }}>
      <AssistantPanel workspace={screen} open={open} onClose={onClose} store={store}
        lists={listsStore.lists.map((l) => ({ id: l.id, name: l.name, count: (l.ids || []).length }))}
        onGo={(view) => go(view === "outreach" ? "outreach" : view || "find_leads")} onImport={() => go("find_leads")}
        onOpenList={(id) => { pendingList.id = id ? String(id) : ""; go("lists"); }} onCampaign={() => go("outreach")} onShowResults={(filters, meta) => { setPendingDraft({ filters, meta }); go("find_leads"); }} />
    </div>
  );
}

// plugin: which assistant the header button opens ("leads", "voice" or "social"): the one for the screen you are on.
export function GlobalAssistant({ plugin = "leads" }) {
  const { plugins } = useConnections();
  const [open, setOpen] = usePanelOpen(`global_${plugin}`);
  const [used, setUsed] = useState(open); // the panel's data loads only once it has been opened
  if (plugin === "leads" && !plugins.leads) return null;
  return (
    <>
      <AssistantButton label={plugin === "voice" ? "Voice assistant" : plugin === "social" ? "Social assistant" : "AI Assistant"} open={open} onClick={() => { setUsed(true); setOpen((v) => !v); }} />
      {used ? createPortal(<Dock plugin={plugin} open={open} onClose={() => setOpen(false)} />, document.body) : null}
    </>
  );
}
