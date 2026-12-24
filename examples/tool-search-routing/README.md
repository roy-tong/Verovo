# Offline Tool Search routing replay

This example loads a `verovo.routing-profile/1`, returns the three certified cross-source candidates for OpenAI, Anthropic and LiteLLM Tool Search, records their actual 1-based presentation slots, and replays those observations through `verovo economics`. It makes no network calls and does not modify a host or production router.

```bash
python3 healthcheck/verovo route-compile \
  --case route-bench.json --policy routing-policy.json \
  --out routing-profile.json
python3 examples/tool-search-routing/run_local.py \
  --profile routing-profile.json --out tool-search-replay
```

Outputs: `openai-tools.json`, `anthropic-tool-search.json`, `litellm-tools.json`, `presentation.jsonl`, and `economics.json`. The Python and TypeScript adapters in `extensions/tool_search_adapter/` are zero-dependency reference implementations of at most 50 lines each; see [`UPSTREAM_PR_PACK.md`](../../extensions/tool_search_adapter/UPSTREAM_PR_PACK.md) for the upstream integration proposal.
