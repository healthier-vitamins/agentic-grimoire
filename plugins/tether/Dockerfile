FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=0
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
# the versions in uv.lock, so a build today and next month run the same code
RUN uv sync --locked --no-dev --no-editable --no-cache && mkdir /data && chown 1000:1000 /data
ENV PATH="/app/.venv/bin:$PATH"
USER 1000:1000
CMD ["tether", "hub"]
