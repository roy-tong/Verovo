# Tool Search & LiteLLM adapter contract

The adapters in `extensions/tool_search_adapter/` are zero-dependency reference implementations that read only `verovo.routing-profile/1` (each Python/TS module stays at most 50 lines). They reject task types outside the selected configuration, discard uncertified candidates, and cap the menu at the configuration's `top_k`.

## Adapters

- **OpenAI (`verovo_tool_search.py` / `.ts`)**: returns function-tool dictionaries with API-safe names (`:` replaced with `__`).
- **Anthropic (`verovo_tool_search.py` / `.ts`)**: returns a `tool_search_tool` object carrying `provider` and `tier` metadata.
- **LiteLLM (`verovo_litellm_adapter.py`)**: returns OpenAI-compatible `tools` definitions plus `metadata` carrying `max_cost_per_task_minor`, `max_retries`, `max_latency_ms` and `fallback_configuration_id`, and an observation hook builder tagged with `surface: "litellm"`.

All three adapters emit the same ordered candidates and never make network calls, overwrite host configuration, or activate routing.

## Required presentation observation fields

To separate absence, slot-1 bias, provider failure, and merge truncation, the host should log the menu it actually presented:

- `retrieved_candidate_ids`
- `presented_candidate_ids`
- `presentation_order` (1-based candidate-to-slot map)
- `selection_source` (`agent | router | forced | user`)
- `selected_candidate_id`
- `merged_context_retained` (boolean, `[0,1]` fraction, or candidate map)
- `cited_in_output`

Missing observations stay `null` / `UNOBSERVABLE` and are never inferred from calls.

## Local replay & upstream PR pack

- Run `examples/tool-search-routing/run_local.py` for the offline top-3 replay across OpenAI, Anthropic, LiteLLM, presentation JSONL, and `verovo economics`.
- Use [`extensions/tool_search_adapter/UPSTREAM_PR_PACK.md`](../extensions/tool_search_adapter/UPSTREAM_PR_PACK.md) when proposing optional candidate-presentation logging upstream to OpenAI, Anthropic, or LiteLLM hosts.
- Live host smoke tests remain gated on explicit API authorization and a bounded task budget.
