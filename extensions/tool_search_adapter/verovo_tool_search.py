import json
from pathlib import Path


def candidates(profile_path, configuration_id, task_type, top_k=3):
    profile = json.loads(Path(profile_path).read_text(encoding="utf-8"))
    config = next(row for row in profile["configurations"]
                  if row["configuration_id"] == configuration_id)
    if task_type not in config["task_categories"]:
        raise ValueError("task type is outside the pre-authorized configuration")
    certified = [row for row in config["candidates"] if row["certified"] is True]
    return certified[:min(top_k, config["top_k"])]


def openai_tool_search(profile_path, configuration_id, task_type, top_k=3):
    rows = candidates(profile_path, configuration_id, task_type, top_k)
    return [{"type": "function", "name": row["candidate_id"].replace(":", "__"),
             "description": "Verovo certified %s / %s" % (row["provider"], row["tier"])}
            for row in rows]


def anthropic_tool_search(profile_path, configuration_id, task_type, top_k=3):
    rows = candidates(profile_path, configuration_id, task_type, top_k)
    return {"type": "tool_search_tool", "tools": [
        {"name": row["candidate_id"], "provider": row["provider"], "tier": row["tier"]}
        for row in rows]}


def presentation_observation(rows, task_id, decision_id):
    ids = [row["candidate_id"] for row in rows]
    return {"task_id": task_id, "decision_id": decision_id,
            "retrieved_candidate_ids": ids, "presented_candidate_ids": ids,
            "presentation_order": {candidate: index + 1 for index, candidate in enumerate(ids)},
            "selection_source": None, "selected_candidate_id": None,
            "merged_context_retained": None, "cited_in_output": None}
