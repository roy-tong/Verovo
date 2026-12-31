# Try Healthcheck on your own Codex or Claude Code logs

We are looking for the first five non-author testers to help verify installation
and whether the report is understandable. This is an engineering preview, not a
claim that five testers have already completed it. No account, star, issue, or
data upload is required to use it.

## Run

Install Verovo from PyPI with Python 3.9 or later. Healthcheck runs locally and
supports logs from Codex Desktop, Codex CLI, and Claude Code.

```bash
pipx install verovo
verovo --version
verovo demo
```

The demo uses a bundled synthetic session and writes `verovo-demo-report.html`.
Without pipx, run `python -m pip install verovo` in an active Python virtual
environment. See [the full guide](../healthcheck/README.md).

To try Healthcheck on your own logs, run:

```bash
verovo check --json report.json
```

Note separately how long installation and the first own-data report take.
An empty or unsupported directory is useful feedback, but is not a successful
own-data run. The demo is synthetic and never counts as an own-data run.

Try answering: **What did the report establish, and what would you do next?**
Finding no issue can be useful too, provided coverage supports that conclusion.
These are log checks, not a verdict on overall agent quality or task success.

## Optional feedback, with a preview

The HTML report, full `report.json`, and snapshots are personal artifacts. Do
not attach them to a public issue: they may contain local paths and identifiers.

```bash
verovo share report.json                  # preview; writes nothing
verovo share report.json --out summary.md # export aggregate summary
```

Open `summary.md` yourself before sharing. It contains aggregate counts, without
prompts, commands, paths, project names, or session IDs. You can also omit the
summary and describe only the installation problem or confusing result.

[**Open a first-run feedback issue**](https://github.com/roy-tong/Verovo/issues/new?template=6-healthcheck-first-run.yml)

Please include OS, Python and tool version, whether the data is your own or the
demo, and what was useful or blocked you. How you first found us and what made
you try it are optional, separate questions. Feedback is not an endorsement and
opening an issue does not automatically count as successful use.

## Come back after a change

```bash
verovo check --save-snapshot before.json
# Make an actual change and run your agent again.
verovo check --save-snapshot after.json
verovo compare before.json after.json
```

Describe the change and whether the comparison informed a decision. Different
windows or workloads limit comparisons; metric deltas alone do not prove the
change caused an improvement. Keep the snapshots local.
