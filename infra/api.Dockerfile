FROM python:3.13.14-slim-bookworm@sha256:67a1e1f215ccda113cfc024e8639049257e88f273898f595b61476d128d387e8
WORKDIR /app
COPY requirements.lock ./requirements.lock
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY apps/api ./apps/api
COPY scripts ./scripts
COPY fixtures ./fixtures
ENV PYTHONPATH=/app/apps/api PYTHONUNBUFFERED=1
RUN groupadd --gid 10001 procureplan && useradd --uid 10001 --gid 10001 --create-home procureplan && mkdir -p /private/evidence && chown -R procureplan:procureplan /private /app
USER procureplan
EXPOSE 8000
