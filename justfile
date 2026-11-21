default:
    @just --list

# One cycle that only logs planned writes and doesn't ping healthchecks.io (options: --config, --key-file)
dry-run *options:
    uv run python -m ics_gcal_mirror.runner --once --dry-run {{options}}
