# Upstream PR Pack — Candidate Slot & Presentation Logging

> Ready-to-adapt proposal for adding optional, privacy-preserving candidate-presentation logging to OpenAI `tool_search`, Anthropic `tool_search_tool`, or LiteLLM custom logger hooks. No default telemetry, no network calls, no hidden ranking bias.

## 1. Problem Statement

Current tool-search and LLM router logs record **which tool was called**, not **which candidates were retrieved, presented, in what slot order, or whether returned context survived merging**. Without those fields, downstream economics and audit tools cannot distinguish:

- tool quality failure vs. candidate absence,
- genuine selection preference vs. slot-1 position bias,
- provider failure vs. host-side merge truncation.

## 2. Minimal Contract (Additive, Optional)

Emit one JSONL object per decision opportunity (all fields optional; omitted fields remain `UNOBSERVABLE`, never inferred as `false`):

```json
{
  "task_id": "task-0",
  "decision_id": "decision-0",
  "retrieved_candidate_ids": ["tavily:basic", "exa:auto", "perplexity:standard"],
  "presented_candidate_ids": ["tavily:basic", "exa:auto", "perplexity:standard"],
  "presentation_order": {
    "tavily:basic": 1,
    "exa:auto": 2,
    "perplexity:standard": 3
  },
  "selection_source": "agent",
  "selected_candidate_id": "tavily:basic",
  "merged_context_retained": { "tavily:basic": true },
  "cited_in_output": { "tavily:basic": true }
}
```

## 3. Target Hook Points

| Ecosystem | Minimal hook location | Reference adapter in this repo |
| --- | --- | --- |
| OpenAI `tool_search` | Serialize returned function-tool definitions + 1-based order before model call | `verovo_tool_search.py` (`openai_tool_search`) / `.ts` (`openAIToolSearch`) |
| Anthropic `tool_search_tool` | Serialize `tools` array returned to the message request + 1-based order | `verovo_tool_search.py` (`anthropic_tool_search`) / `.ts` (`anthropicToolSearch`) |
| LiteLLM Router / CustomLogger | Attach `metadata` budget/retry bounds in request params and log `presentation_order` in `log_success_event` / `async_log_success_event` | `verovo_litellm_adapter.py` (`litellm_tool_search`, `litellm_observation_hook`) |

## 4. Suggested PR Description Template

```markdown
### Summary
Add optional candidate-presentation metadata logging (`retrieved_candidate_ids`,
`presented_candidate_ids`, `presentation_order`) so downstream cost and quality
audits can separate retrieval, slot order, and merge retention without reading
raw prompts or tool outputs.

### Non-goals & Safety
- Opt-in only; zero behavioral change when disabled.
- Logs candidate identifiers and integer slot positions only (no prompts,
  tool payloads, credentials, or PII).
- Does not change tool ranking, routing, or retry behavior.
- Missing fields stay absent/`null` (never coerced to `false`).

### Verification
- Replay JSONL output with `verovo economics` and confirm
  `candidate_funnel.slot_1_selection_rate` and `UNOBSERVABLE` handling for
  absent context-survival fields.
```

## 5. Repo-Specific RFC Packs (Target Submission: 2027-01-05 – 2027-01-06)

- **LiteLLM (`BerriAI/litellm`)**: [`upstream-prs/litellm-presented-candidates-rfc.md`](upstream-prs/litellm-presented-candidates-rfc.md) — verified against `litellm/types/utils.py` (`StandardLoggingPayload`) and `litellm/integrations/custom_logger.py`.
- **Langfuse (`langfuse/langfuse-python`)**: [`upstream-prs/langfuse-presented-candidates-rfc.md`](upstream-prs/langfuse-presented-candidates-rfc.md) — verified against `langfuse/_client/attributes.py` (right alongside `OBSERVATION_SKILLS_AVAILABLE`) and `langfuse/_client/span.py`.

## 6. Pre-Submission Checklist

- [ ] Confirm zero prompt/output/credential content enters the emitted JSONL.
- [ ] Confirm missing observations stay `null`/omitted (never `false` or `0`).
- [ ] Run local replay: `python3 examples/tool-search-routing/run_local.py --profile <profile.json> --out <dir>`.
- [ ] For live host smoke, record explicit API authorization, budget cap, and task list separately; do not bundle unverified live claims in the PR.
