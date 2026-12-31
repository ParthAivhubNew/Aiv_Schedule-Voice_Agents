import React, { useEffect, useState } from "react";
import { api } from "../api/apiClient";
import { navigateHash } from "../utils/route";
import { nextFirstStep } from "./homeNext";

// The next unfinished first step, always in the menu, so a new user never has to look for where to begin. The steps, and whether each is
// done, come from the server (GET /auth/onboarding, as in OnboardingChecklist); it is for admins, who are the ones who can do them, and
// it goes away by itself once every step is done.
export function SidebarStart({ operator, refreshKey }) {
  const [data, setData] = useState(null);
  const admin = Boolean(operator?.is_admin);
  useEffect(() => {
    if (!admin) return undefined;
    let live = true;
    api.getOnboarding().then((d) => { if (live) setData(d); }).catch(() => {});
    return () => { live = false; };
  }, [admin, refreshKey]);
  return admin ? <StartCard data={data} onOpen={() => navigateHash("#/settings/getting-started")} /> : null;
}

export function StartCard({ data, onOpen }) {
  const steps = data?.steps || [];
  const next = nextFirstStep(steps); // the same one Home shows
  if (!next) return null;
  const done = steps.filter((s) => s.done).length;
  return (
    <button type="button" className="sb-start" onClick={onOpen} title="See every first step">
      Getting started
      <span className="sb-start-bar" role="img" aria-label={`${done} of ${steps.length} steps done`}><span style={{ width: `${Math.round((done / steps.length) * 100)}%` }} /></span>
      <small>Next: {next.label}</small>
    </button>
  );
}
