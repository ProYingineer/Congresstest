# Common tasks. Windows users: run the same commands from PowerShell without `make`.
TERM_NO ?= 11
SESSIONS ?= 1-8

db:            ## start Postgres + pgvector
	docker compose up -d db

install:       ## install the pipelines package and web deps
	pip install -e "pipelines[dev]"
	cd web && npm install

migrate:
	tcm migrate

pipeline:      ## full ELT run: ingest → NLP → metrics → export
	tcm all --term $(TERM_NO) --sessions $(SESSIONS)

test:          ## unit tests (+ end-to-end if TCM_TEST_DATABASE_URL is set)
	cd pipelines && pytest -q

web:           ## build the static site into web/out
	cd web && npm run build

dev:
	cd web && npm run dev
