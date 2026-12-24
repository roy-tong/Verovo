import { readFileSync } from "node:fs";

export function candidates(profilePath: string, configurationId: string, taskType: string, topK = 3) {
  const profile = JSON.parse(readFileSync(profilePath, "utf8"));
  const config = profile.configurations.find((row: any) => row.configuration_id === configurationId);
  if (!config) throw new Error("unknown routing configuration");
  if (!config.task_categories.includes(taskType)) throw new Error("task type is outside Z_safe");
  return config.candidates.filter((row: any) => row.certified === true).slice(0, Math.min(topK, config.top_k));
}

export function openAIToolSearch(profilePath: string, configurationId: string, taskType: string, topK = 3) {
  return candidates(profilePath, configurationId, taskType, topK).map((row: any) => ({
    type: "function",
    name: row.candidate_id.replaceAll(":", "__"),
    description: `Verovo certified ${row.provider} / ${row.tier}`,
  }));
}

export function anthropicToolSearch(profilePath: string, configurationId: string, taskType: string, topK = 3) {
  return { type: "tool_search_tool", tools: candidates(profilePath, configurationId, taskType, topK).map((row: any) => ({
    name: row.candidate_id, provider: row.provider, tier: row.tier,
  })) };
}

export function presentationObservation(rows: any[], taskId: string, decisionId: string) {
  const ids = rows.map((row) => row.candidate_id);
  return {
    task_id: taskId, decision_id: decisionId,
    retrieved_candidate_ids: ids, presented_candidate_ids: ids,
    presentation_order: Object.fromEntries(ids.map((id, index) => [id, index + 1])),
    selection_source: null, selected_candidate_id: null,
    merged_context_retained: null, cited_in_output: null,
  };
}
