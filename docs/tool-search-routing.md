# Tool Search adapter contract

`extensions/tool_search_adapter/verovo_tool_search.py` and `.ts` read only `verovo.routing-profile/1`. They reject task types outside the selected configuration, discard uncertified candidates, and cap the menu at the configuration's `top_k`.

- OpenAI receives function-tool dictionaries with API-safe names.
- Anthropic receives a `tool_search_tool` object with provider and tier metadata.
- Both return the same ordered candidates; neither calls an API or activates routing.

The host must log the menu it actually presented: `retrieved_candidate_ids`, `presented_candidate_ids`, `presentation_order`, `selection_source`, `selected_candidate_id`, `merged_context_retained`, and `cited_in_output`. Missing observations stay `UNOBSERVABLE`. Run `examples/tool-search-routing/run_local.py` for the local top-3 and economics replay.
