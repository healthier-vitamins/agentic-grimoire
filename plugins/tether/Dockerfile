FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && mkdir /data && chown 1000:1000 /data
USER 1000:1000
CMD ["tether", "hub"]
