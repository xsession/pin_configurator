# SPDX-License-Identifier: Apache-2.0
# Zephyr Pin Configurator: headless server (web UI + API).
#
#   docker build -t pin-configurator .
#   docker run -d -p 127.0.0.1:5100:5100 \
#     -e PIN_CONFIGURATOR_API_TOKEN=$(openssl rand -hex 24) \
#     -v pin-configurator-data:/data -v $HOME/zephyr-projects:/projects \
#     pin-configurator
#   then open http://localhost:5100 and enter the token.
#
# The server refuses to start without PIN_CONFIGURATOR_API_TOKEN: its API
# reads and writes files. Projects are opened by their path inside the
# container (e.g. /projects/app). Uploads, drafts and boards generated from
# datasheets are kept in /data.
#
# The image with the Zephyr SDK, Renode and build tools is Dockerfile.dev.

FROM python:3.12-slim-bookworm AS build
WORKDIR /app
COPY requirements.txt ./
# Only the runtime dependencies (requirements.txt also lists test tools).
RUN pip install --no-cache-dir --prefix=/install \
      "flask>=3.0.0" "werkzeug>=3.0.0" "waitress>=3.0.0" "pdfplumber>=0.10.0" \
      "requests>=2.31.0" "pyyaml>=6.0.2"

FROM python:3.12-slim-bookworm AS runtime
LABEL org.opencontainers.image.title="Zephyr Pin Configurator" \
      org.opencontainers.image.description="Pin, clock and peripheral configurator and code generator for Zephyr RTOS: headless web server" \
      org.opencontainers.image.source="https://github.com/xsession/pin_configurator" \
      org.opencontainers.image.licenses="Apache-2.0"
RUN apt-get update && apt-get install -y --no-install-recommends tini git ca-certificates \
  && rm -rf /var/lib/apt/lists/* \
  && useradd --create-home --uid 10001 app
COPY --from=build /install /usr/local
WORKDIR /app
COPY VERSION run.py server.py ./
COPY src ./src
COPY boards ./boards
COPY web ./web
COPY testbench ./testbench
COPY demo ./demo
COPY packaging/backend/backend_main.py ./packaging/backend/backend_main.py
RUN mkdir -p /data /projects && chown app:app /data /projects \
  && python -m compileall -q src boards server.py run.py
USER app
ENV PIN_CONFIGURATOR_HOST=0.0.0.0 \
    PIN_CONFIGURATOR_PORT=5100 \
    PIN_CONFIGURATOR_DATA_DIR=/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
EXPOSE 5100
VOLUME ["/data", "/projects"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:5100/api/health', timeout=4).status == 200 else 1)"
ENTRYPOINT ["/usr/bin/tini", "--"]
# backend_main keeps a writable copy of the board catalog in /data/boards.
CMD ["python", "packaging/backend/backend_main.py"]
