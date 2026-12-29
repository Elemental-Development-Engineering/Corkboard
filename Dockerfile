FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS ui
WORKDIR /src
COPY vendor/ vendor/
COPY joinery.sha256 package*.json ./
RUN --mount=type=secret,id=ca sha256sum -c joinery.sha256 && NODE_EXTRA_CA_CERTS=/run/secrets/ca npm ci --ignore-scripts --no-audit
COPY ui.jsx .
RUN node_modules/.bin/esbuild ui.jsx --bundle --minify --outfile=app.js

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS build
ENV SOURCE_DATE_EPOCH=1704067200
WORKDIR /src
COPY build.txt requirements.txt ./
RUN --mount=type=secret,id=ca if test -f /run/secrets/ca; then export PIP_CERT=/run/secrets/ca; fi; pip download --only-binary=:all: --require-hashes -r requirements.txt -r build.txt -d /deps && pip install --no-index --find-links=/deps --require-hashes -r build.txt
COPY --from=ui /src/vendor vendor
COPY pyproject.toml LICENSE ./
COPY corkboard/ corkboard/
COPY --from=ui /src/app.js corkboard/static/
RUN pip wheel --no-build-isolation --no-deps --no-index . -w /app && python -m venv /venv && /venv/bin/pip install --no-index --find-links=/deps --require-hashes -r requirements.txt && /venv/bin/pip install --no-index --no-deps vendor/*.whl /app/*.whl && /venv/bin/pip check && sha256sum vendor/* /app/*.whl corkboard/static/app.js >/venv/checksums

COPY verify.py .
RUN /venv/bin/python verify.py

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
COPY --from=build /venv /venv
COPY LICENSE vendor/Joinery-MIT.txt /licenses/
RUN install -d -m 0700 -o 10001 -g 10001 /data
ENV PATH=/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
ENTRYPOINT ["corkboard"]
CMD ["serve","--bind","0.0.0.0"]
COPY --from=ui /src/node_modules/react/LICENSE /licenses/React-MIT
COPY --from=ui /src/node_modules/react-dom/LICENSE /licenses/ReactDOM-MIT
COPY --from=ui /src/node_modules/scheduler/LICENSE /licenses/Scheduler-MIT
