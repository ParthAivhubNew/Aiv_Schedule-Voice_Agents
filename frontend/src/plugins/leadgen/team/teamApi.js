// Team activity's calls (plan 17, D3), kept apart from apiClient.js's own list.
import { apiRequest } from "../../../api/apiClient";
import { queryString } from "./teamLogic";

export const teamApi = {
  activity: (q) => apiRequest(`/team/activity?${queryString(q)}`),
  stageChanges: (q, stage) => apiRequest(`/team/stage-changes?${queryString(q)}${stage ? `&stage=${encodeURIComponent(stage)}` : ""}`),
  items: (q, card) => apiRequest(`/team/activity/items?${queryString(q)}&card=${encodeURIComponent(card)}`),
  activityCsv: (q) => apiRequest(`/team/activity.csv?${queryString(q)}`, { asBlob: true, timeoutMs: 120000 }),
};
