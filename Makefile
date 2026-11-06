# Armstat publications pipeline. Run `make all` for a full rebuild.
ARMSTAT = uv run armstat

.PHONY: install catalog download unpack extract build series stats docs all test lint export

install:
	uv sync --extra dev

catalog:      ## crawl publication metadata and file links
	$(ARMSTAT) catalog

download:     ## download referenced files (resumable)
	$(ARMSTAT) download

unpack:       ## unpack archives, classify files
	$(ARMSTAT) unpack

extract:      ## extract text/tables to data/staging (incremental)
	$(ARMSTAT) extract

build:        ## build the registry data/registry.duckdb
	$(ARMSTAT) build

series:       ## build series databases data/series/<code>.duckdb
	$(ARMSTAT) series

docs:         ## regenerate generated documentation (en/ru/hy)
	$(ARMSTAT) docs

stats:
	$(ARMSTAT) stats

all: catalog download unpack extract build series docs stats

export:       ## export registry and series databases to Parquet (data/export)
	uv run python scripts/export_parquet.py

test:
	uv run pytest -q

lint:
	uv run ruff check src tests
