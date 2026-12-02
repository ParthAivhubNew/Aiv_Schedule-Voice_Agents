// Team activity's calls (plan 17, D3), kept apart from apiClient.js's own list.
import { apiRequest } from "../../../api/apiClient";
import { queryString } from "./teamLogic";

export const teamApi = {
  activity: (q) => apiRequest(`/team/activity?${queryString(q)}`),
  activityCsv: (q) => apiRequest(`/team/activity.csv?${queryString(q)}`, { asBlob: true, timeoutMs: 120000 }),
};
