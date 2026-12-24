# Upstream RFC & PR Pack — `langfuse/langfuse-python` (`presented_candidates` OTel Span Attribute)

- **Target Repository**: `langfuse/langfuse-python` (and companion discussion on `langfuse/langfuse`)
- **Recommended Submission Window**: **2027-01-05 (Tue) – 2027-01-06 (Wed)** (after Western holiday backlog clears)
- **Strategic Role (Verovo 90-Day GTM)**: Aligns directly with Langfuse's existing `OBSERVATION_SKILLS_AVAILABLE` attribute (`langfuse.observation.skills_available`) so agent spans can record ordered candidate menus without storing raw prompts or payloads.
- **Verified Upstream Files (checked 2026-12-24 via GitHub API)**:
  - `langfuse/_client/attributes.py` (`sha: 0a65649f`, `LangfuseOtelSpanAttributes.OBSERVATION_SKILLS_AVAILABLE = "langfuse.observation.skills_available"` at line 44!)
  - `langfuse/_client/span.py` (`sha: 8ec77133`)
- **Prior Credibility in Repo**: Verovo previously contributed confirmed cost-accounting findings (`langfuse/langfuse#17117`).

---

## 1. Ready-to-Post GitHub Discussion / Issue Title & Body

**Title**:
`[RFC]: Optional OTel span attributes for ordered presented tool/source candidates (complementing langfuse.observation.skills_available)`

**Body**:
```markdown
### Context

`langfuse-python` already defines `LangfuseOtelSpanAttributes.OBSERVATION_SKILLS_AVAILABLE = "langfuse.observation.skills_available"` (`langfuse/_client/attributes.py#L44`) to record which capabilities were available to an agent observation.

When evaluating tool-search and multi-provider retrieval agents (e.g., OpenAI `tool_search`, Anthropic `tool_search_tool`, or multi-engine web search routers), knowing **which candidates were presented and in what 1-based slot order** is essential for distinguishing:
- genuine tool quality differences vs. **slot-1 position bias** (in our reproducible 144-task BEIR FiQA multi-step retrieval trace, slot-1 selection reached `141/144`), and
- provider retrieval failure vs. **host-side context-merge truncation**.

### Proposal (Minimal, Additive, Optional)

Right next to `OBSERVATION_SKILLS_AVAILABLE` in `langfuse/_client/attributes.py`, add optional structured span attribute constants (or standardize their keys under `langfuse.observation.metadata.*` if maintainers prefer keeping top-level OTel attributes minimal):

```python
# In LangfuseOtelSpanAttributes (langfuse/_client/attributes.py):
OBSERVATION_PRESENTED_CANDIDATES = "langfuse.observation.presented_candidates"
OBSERVATION_CANDIDATE_ORDER = "langfuse.observation.candidate_order"
```

Where:
- `presented_candidates`: optional `list[str]` of candidate identifiers shown to the model (e.g., `["tavily:basic", "exa:auto", "perplexity:standard"]`), preserving exact presentation order.
- `candidate_order`: optional `dict[str, int]` mapping candidate ID to 1-based slot position (only needed if non-contiguous / multi-group slots are used; otherwise derivable from list order).

### Safety & Backwards Compatibility

- **100% opt-in**: omitted when not passed (`{k: v for k, v in attributes.items() if v is not None}` in `create_span_attributes` / `create_generation_attributes`).
- **Zero PII / prompt leakage**: stores opaque string identifiers and integer slot indices only — never prompts, tool schemas, or fetched page text.
- **No false negatives**: when absent, downstream evaluators treat candidate exposure as `UNOBSERVABLE` rather than `false`.
- **Clean OTel serialization**: uses the existing `_serialize` / `_flatten_and_serialize_metadata` helpers in `langfuse/_client/attributes.py`.

### Question for Maintainers

Would you prefer:
1. Top-level OTel attributes alongside `OBSERVATION_SKILLS_AVAILABLE` (`langfuse.observation.presented_candidates`), or
2. A documented convention inside `langfuse.observation.metadata` (so zero ingestion-pipeline schema changes are needed in `langfuse/langfuse` server)?

Happy to submit a small, well-tested PR for `langfuse-python` once the attribute naming convention is confirmed!
```

---

## 2. Minimal Upstream Patch Sketch (Option 1 — Top-Level Attribute)

1. `langfuse/_client/attributes.py`:
   - Add `OBSERVATION_PRESENTED_CANDIDATES = "langfuse.observation.presented_candidates"` right below line 44 (`OBSERVATION_SKILLS_AVAILABLE`).
   - Accept optional `presented_candidates: Optional[list[str]] = None` in `create_span_attributes()` and `create_generation_attributes()`, serializing via `_serialize(presented_candidates)` only when not `None`.
2. `langfuse/_client/span.py`:
   - Thread optional `presented_candidates` through span/generation update helpers without breaking any existing positional/keyword signatures.
3. `tests/test_attributes.py`:
   - Verify omitted `presented_candidates` emits zero extra attributes.
   - Verify `presented_candidates=["tavily:basic", "exa:auto"]` preserves exact order and rejects non-string/oversized payloads cleanly.

---

## 3. Pre-Submission Checklist (2027-01-05)

- [ ] Re-verify `langfuse/_client/attributes.py` line 44 on `langfuse/langfuse-python` `main`.
- [ ] Post RFC Issue/Discussion first so server-side OTel ingestion maintainers confirm Option 1 vs Option 2.
- [ ] Confirm Verovo's `telemetry_adapter.py` reads both `langfuse.observation.presented_candidates` and `metadata.presented_candidate_ids` seamlessly.
