# Upstream RFC & PR Pack — `BerriAI/litellm` (`presented_candidates` Optional Logging)

- **Target Repository**: `BerriAI/litellm`
- **Recommended Submission Window**: **2027-01-05 (Tue) – 2027-01-06 (Wed)** (after Western holiday backlog clears)
- **Strategic Role (Verovo 90-Day GTM)**: Replaces legacy token-bug PRs with additive, opt-in candidate-presentation sockets so every LiteLLM deployment can emit zero-PII candidate slot logs consumable by `verovo economics` and `verovo route-bench`.
- **Verified Upstream Files (checked 2026-12-24 via GitHub API)**:
  - `litellm/types/utils.py` (`sha: a1fbe134`, `StandardLoggingPayload` lines 4083–4128, `StandardLoggingMetadata`)
  - `litellm/integrations/custom_logger.py` (`sha: 8689b237`, `CustomLogger.log_success_event` / `async_log_success_event`)
- **Existing Verovo Reference Adapter**: [`../verovo_litellm_adapter.py`](../verovo_litellm_adapter.py)

---

## 1. Ready-to-Post GitHub Issue / RFC Title & Body

**Title**:
`[Feature/RFC]: Optional candidate-presentation metadata in StandardLoggingPayload for tool-search & multi-provider routing audits`

**Body**:
```markdown
### Motivation

When teams use LiteLLM with OpenAI `tool_search`, Anthropic `tool_search_tool`, or multi-provider search/scrape tool routing, `StandardLoggingPayload` currently records **which call succeeded** and **how much it cost**, plus `autorouter_savings` for model routing — but cannot optionally record **which tool/provider candidates were presented to the model and in what slot order**.

Without optional candidate-presentation metadata, downstream FinOps / evaluation loggers (OpenTelemetry, Langfuse, custom audit pipelines) cannot separate:
1. **Tool/provider absence** (never retrieved into the tool list),
2. **Slot-1 position bias** (selected because it sat at position 1 in `tools`), and
3. **Downstream merge truncation** (returned valid context, later dropped before final output).

### Proposed Minimal Additive Change (Opt-In Only)

1. In `litellm/types/utils.py`, add an optional `TypedDict` and field on `StandardLoggingPayload` following the exact `NotRequired[ReadOnly[...]]` pattern already used by `autorouter_savings` and `zero_cost_diagnostic`:

```python
class StandardLoggingCandidatePresentation(TypedDict, total=False):
    retrieved_candidate_ids: ReadOnly[list[str] | None]
    presented_candidate_ids: ReadOnly[list[str] | None]
    presentation_order: ReadOnly[dict[str, int] | None]  # 1-based slot index
    selection_source: ReadOnly[str | None]               # "agent" | "router" | "forced" | "user"
    selected_candidate_id: ReadOnly[str | None]
```

And on `StandardLoggingPayload`:
```python
    candidate_presentation: NotRequired[ReadOnly[StandardLoggingCandidatePresentation | None]]
```

2. Extract `candidate_presentation` **only when explicitly supplied** via request `metadata["candidate_presentation"]` (or an opt-in flag such as `litellm.log_tool_presentation_order = True` that derives tool names + 1-based positions from `optional_params["tools"]` without ever storing tool schemas, arguments, prompts, or outputs).

### Strict Safety & Non-Goals

- **100% opt-in**: zero runtime overhead and zero payload change when not enabled / not present in `metadata`.
- **No prompt/PII/payload leakage**: records candidate identifier strings and 1-based integer slot positions only — never prompts, tool descriptions, tool arguments, or provider responses.
- **No silent coercion**: omitted keys stay `None` / absent (never coerced to `False` or `0`), preserving `UNOBSERVABLE` semantics for downstream auditors.
- **No routing behavior change**: purely observational; never reorders `tools` or modifies fallback logic.

### Reference & Verification Plan

We maintain a zero-dependency reference adapter and offline replay test suite (Verovo v2.0.0) that consumes these exact fields via `CustomLogger`. Happy to open a small, clean PR with unit tests covering:
- default disabled behavior (unchanged `StandardLoggingPayload`),
- opt-in extraction of 1-based `presentation_order` from `optional_params["tools"]`,
- redaction guarantee (zero prompt/tool-argument content enters `candidate_presentation`).

Would maintainers prefer:
(A) explicit passthrough via `metadata["candidate_presentation"]` only, or
(B) passthrough + an opt-in boolean `log_tool_presentation_order` deriving names/slots from `optional_params["tools"]`?
```

---

## 2. Minimal Upstream Patch Sketch (for PR after RFC sign-off)

1. `litellm/types/utils.py`:
   - Define `StandardLoggingCandidatePresentation(TypedDict, total=False)` right above `StandardLoggingPayload` (around line 4080).
   - Add `candidate_presentation: NotRequired[ReadOnly[StandardLoggingCandidatePresentation | None]]` to `StandardLoggingPayload`.
2. `litellm/litellm_core_utils/litellm_logging.py`:
   - Add a 15-line pure helper `_extract_candidate_presentation(metadata, optional_params)` that validates string IDs & positive integer 1-based positions, strips unknown nested objects, and returns `None` when absent.
   - Attach to `StandardLoggingPayload` only when non-`None`.
3. `tests/litellm/litellm_core_utils/test_candidate_presentation_logging.py`:
   - Test default off (`candidate_presentation` absent/None).
   - Test explicit `metadata["candidate_presentation"]` passthrough & validation.
   - Test that tool arguments / messages / secrets never leak into `candidate_presentation`.

---

## 3. Pre-Submission Checklist (2027-01-05)

- [ ] Re-check `git log -n 5` on `BerriAI/litellm` `main` to confirm line numbers in `litellm/types/utils.py`.
- [ ] Post RFC Issue first (do not cold-drop a large unasked PR); once a maintainer picks option (A) or (B), open a focused <150-line PR.
- [ ] Run local Verovo replay verification:
  ```bash
  python3 Verovo/代码仓库/examples/tool-search-routing/run_local.py
  ```
