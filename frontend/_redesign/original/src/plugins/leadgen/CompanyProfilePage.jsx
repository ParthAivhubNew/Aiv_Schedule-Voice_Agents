import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api/apiClient";
import { ProfileTabs } from "../../components/ProfileTabs";
import { ProfileBox } from "./EmailWriter";
import { IcpEditor } from "./IcpEditor";
import { LiaCard } from "./LiaCard";
import { SECTIONS, sectionStates } from "./companyProfileLogic";

// Company profile: four sections as tabs (About you, Ideal customer, Email footer, Why you may email), each with a status, and a count of
// how many are done. The forms inside are the ones the page always had; this only arranges them and keeps the statuses current. The layout is
// shared with Voice and Social (components/ProfileTabs).
export function CompanyProfilePage() {
  const [tab, setTab] = useState("about");
  const [data, setData] = useState({ writing: null, icp: null, lia: null });
  const alive = useRef(true);

  const refresh = useCallback(() => {
    // Each answer arrives on its own, so one that fails to load leaves only its own status blank.
    api.emailGetWritingProfile().then((writing) => alive.current && setData((d) => ({ ...d, writing }))).catch(() => {});
    api.getIcp().then((icp) => alive.current && setData((d) => ({ ...d, icp }))).catch(() => {});
    api.getLia().then((lia) => alive.current && setData((d) => ({ ...d, lia }))).catch(() => {});
  }, []);
  useEffect(() => { alive.current = true; refresh(); return () => { alive.current = false; }; }, [refresh]);

  const states = sectionStates(data);
  return (
    <ProfileTabs intro="Set this up once. The AI uses it in every email, fit scores use it to rank companies, and it keeps your emails legal."
      sections={SECTIONS.map((s) => ({ ...s, state: states[s.id] }))} active={tab} onChange={setTab}>
      {tab === "about" ? <ProfileBox page section="about" onChanged={refresh} /> : null}
      {tab === "ideal" ? <IcpEditor onChanged={refresh} /> : null}
      {tab === "footer" ? <ProfileBox page section="footer" onChanged={refresh} /> : null}
      {tab === "lia" ? <LiaCard onChanged={refresh} /> : null}
    </ProfileTabs>
  );
}
