## Agent skills

### Issue tracker

Issues are tracked in this repo's GitHub Issues (via the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage labels are used as-is (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Config options

Each option's comment in `config.example.yaml` and `.env.example` states what changing it does to already mirrored events.

### Checks

`uv run ruff check && uv run ruff format --check && uv run pyright && uv run pytest`, the same as CI. There is no docker in the devcontainer; CI builds the image.
