# T2531: the converter of large STEP files, compose profile `cad`. An image of its own,
# because it is as big as the whole panel and most installations do not need it.
#
#   docker build -f selfhosted/cad/Dockerfile -t edablo:local-cad .     (from the repository's root)
#
# The tag is the panel's tag plus "-cad"; both come from the same commit, because the queue
# between them (backend/cad_derivative.py) has one format.

FROM node:20.20.1-bookworm-slim AS node
WORKDIR /opt/cad/node
COPY selfhosted/cad/package.json selfhosted/cad/package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM python:3.13.18-slim-trixie AS wheels
COPY selfhosted/cad/requirements.lock /tmp/requirements.lock
RUN pip install --no-cache-dir --no-deps --require-hashes --only-binary=:all: --target /opt/cad/py -r /tmp/requirements.lock

FROM python:3.13.18-slim-trixie
LABEL org.opencontainers.image.title="edablo-cad" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.source="https://github.com/edablo/edablo"
# Libraries OpenCascade and VTK are linked against; nothing is drawn.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libx11-6 libxext6 libxrender1 libfontconfig1 libstdc++6 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 1000 --create-home edablo \
 && install -d -o edablo -g edablo /cad /cad/cache /cad/queue /cad/work
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/LICENSE /usr/share/doc/node/LICENSE
COPY --from=node /opt/cad/node /opt/cad/node
COPY --from=wheels /opt/cad/py /opt/cad/py
WORKDIR /app
COPY LICENSE NOTICE TRADEMARKS.md THIRD_PARTY_NOTICES.md ./
COPY licenses ./licenses
COPY backend/cad_convert_worker.py backend/cad_derivative.py backend/atomic_json.py backend/compose_profiles.py ./backend/
COPY backend/scripts/cad_step_to_glb.py ./backend/scripts/
# The build stops here when a library is missing.
RUN PYTHONPATH=/opt/cad/py python -c "from OCP.RWGltf import RWGltf_CafWriter; from OCP.STEPCAFControl import STEPCAFControl_Reader" \
 && node /opt/cad/node/node_modules/gltfpack/cli.js -v
ENV EDABLO_CAD_DIR=/cad \
    EDABLO_CAD_TOOLS=/opt/cad \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER edablo
VOLUME /cad
HEALTHCHECK --interval=30s --timeout=10s --retries=3 --start-period=30s \
  CMD ["python3", "backend/cad_convert_worker.py", "--healthy"]
CMD ["python3", "backend/cad_convert_worker.py", "--watch"]
