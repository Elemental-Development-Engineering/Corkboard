SHELL := /bin/bash
.PHONY: check ui inventory
ui:
	sha256sum -c joinery.sha256
	node_modules/.bin/esbuild ui.jsx --bundle --minify --outfile=corkboard/static/app.js

inventory:
	mkdir -p dist
	uv export --locked --no-dev --format cyclonedx1.5 > dist/runtime.cdx.json
	npm sbom --sbom-format cyclonedx > dist/ui.cdx.json
	.venv/bin/python tests/licenses.py > dist/licenses.json

check: ui inventory
	uv export --locked --no-dev --no-emit-project --no-emit-package elemental-joinery --no-header | diff -u <(tail -n +3 requirements.txt) -
	.venv/bin/ruff format --check corkboard tests verify.py
	.venv/bin/ruff check --select E9,F corkboard tests
	node_modules/.bin/prettier --check ui.jsx corkboard/static/style.css
	PATH="$(CURDIR)/.venv/bin:$$PATH" .venv/bin/pytest -q
