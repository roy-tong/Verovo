# Verovo Repository Governance (2026-12-31)

## Immutable release tags and branch safety

Server-side GitHub Rulesets are active on `roy-tong/Verovo` (no bypass actors, enforcement `active`):

| Ruleset | Target | Rules |
| --- | --- | --- |
| `immutable-version-tags` | `refs/tags/v*` | `deletion`, `update` — published `v*` tags cannot be deleted or re-pointed by anyone, including admins, without explicitly disabling the ruleset first |
| `release-branches-no-force-push` | `refs/heads/release/**` | `non_fast_forward` — release branches reject force pushes |
| Classic branch protection on `main` | `main` | required checks (8 contexts), `enforce_admins`, `allow_force_pushes: false`, `allow_deletions: false` |

Matching rulesets (`immutable-version-tags`) and `delete_branch_on_merge: true` are also enabled on `roy-tong/Vidovo` and `roy-tong/Adovo` (Verovo has `delete_branch_on_merge: true` as well).

## Stale workflows and branch hygiene

- Three orphaned Actions workflow records left over from November one-shot automation (`.github/workflows/one-shot-merge-docs-prs.yml`, `open-pr.yml`, `merge-pr.yml`, all absent from current `main` tree) were set to `disabled_manually` via the GitHub API. GitHub REST has no `DELETE /actions/workflows/{id}` endpoint (returns 404); disabled workflows no longer run or appear as active, and remain restorable via the `enable` endpoint if ever needed. Audit trail for any automation must live in reviewable PRs on `main`, not one-shot auto-merge workflows.
- Remote branch refs were reduced from 97 to 8 on 2026-12-31. Only refs whose tip commit was already preserved by `main`, an existing `v*` tag or GitHub's immutable `refs/pull/<N>/head` refs were removed; `main`, `gh-pages` and branches with unique unmerged commits were kept. `delete_branch_on_merge: true` prevents merged-PR branch re-accumulation. Every deleted branch's `{name, sha, preserved_by}` is recorded in an offline backup manifest and bundle outside the repo so any branch ref can be recreated by name with `POST /git/refs` pointing to that preserved SHA.
- Re-tagging history (`v1.14.1` style incidents) is now blocked at push time by the `immutable-version-tags` ruleset. `release.yml` `release-guard` additionally checks tag-to-main ancestry and exact `__version__` match, and PyPI publishing is idempotent.

## CI feedback and wheel verification

- `conformance.yml` cancels superseded runs on the same PR (`cancel-in-progress` only for `pull_request`; `main` pushes never auto-cancel). Measured main PR job execution is 5–65s per job (wall median ~60–80s; multi-wave queueing on re-runs caused longer observed spans in release PRs).
- All 7 platform wheels (`manylinux_2_28` x86_64/aarch64, `musllinux_1_2` x86_64/aarch64, macOS x86_64/arm64, `win_amd64`) are built from an unpacked sdist by `_platform-wheels.yml` and checked for wheel tag, native binary machine architecture and real binary execution, plus a no-Rust `py3-none-any` fallback build. `wheel-check.yml` runs this matrix on packaging PRs without publishing; `release.yml` publishes from the same matrix output.

## Links

- [Review method guide](review-method/README.md)
