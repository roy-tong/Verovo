import json
from pathlib import Path

from verovo_tool_search import candidates, presentation_observation


def litellm_tool_search(profile_path, configuration_id, task_type, top_k=3):
    """Return LiteLLM-compatible tool definitions and budget guard metadata."""
    profile = json.loads(Path(profile_path).read_text(encoding="utf-8"))
    config = next(row for row in profile["configurations"]
                  if row["configuration_id"] == configuration_id)
    rows = candidates(profile_path, configuration_id, task_type, top_k)
    tools = [
        {
            "type": "function",
            "function": {
                "name": row["candidate_id"].replace(":", "__"),
                "description": "Verovo certified %s / %s" % (row["provider"], row["tier"]),
                "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            },
        }
        for row in rows
    ]
    return {
        "tools": tools,
        "metadata": {
            "verovo_routing_profile_id": profile["profile_id"],
            "verovo_configuration_id": configuration_id,
            "max_cost_per_task_minor": config["max_cost_per_task_minor"],
            "max_retries": config["max_retries"],
            "max_latency_ms": config["max_latency_ms"],
            "fallback_configuration_id": config["fallback_configuration_id"],
        },
    }


def litellm_observation_hook(profile_path, configuration_id, task_type, task_id, decision_id, top_k=3):
    """Build an offline presentation log matching LiteLLM custom-logger metadata."""
    rows = candidates(profile_path, configuration_id, task_type, top_k)
    obs = presentation_observation(rows, task_id, decision_id)
    obs["surface"] = "litellm"
    return obs
