FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app
# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev

# uid 1000 so a key file owned by the usual first user on the host is readable.
RUN useradd --uid 1000 --create-home app
USER app
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1

CMD ["python", "-m", "ics_gcal_mirror.runner", "--config", "/config/config.yaml", \
     "--key-file", "/run/secrets/google-service-account.json"]
