# Contrato de ejecución de la prueba (ver readme.md).
# Implementa cada objetivo como quieras (scripts, dbt, Snowflake CLI, docker...), pero respeta sus nombres,
# sus parámetros y su comportamiento: la evaluación los ejecuta tal cual.

SHELL := /bin/bash
-include .env
export

.PHONY: help install source deploy run-day backfill stream test api web dev mcp stop selfcheck load-test

# NUEVO: entorno virtual de Python, creado e instalado automáticamente la primera vez
PYTHON_BIN ?= $(shell command -v python3.12 2>/dev/null || command -v python3)
VENV_READY := .venv/.installed

help:
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

# NUEVO: la marca solo se crea al final; si cambian los requirements, se reinstala
$(VENV_READY): requirements.txt requirements-dev.txt
	@echo "Preparando el entorno de Python en .venv con $(PYTHON_BIN)..."
	@test -x .venv/bin/python || $(PYTHON_BIN) -m venv .venv
	.venv/bin/python -m pip install -q --upgrade pip
	.venv/bin/python -m pip install -q -r requirements-dev.txt
	@touch $(VENV_READY)

install: $(VENV_READY) ## Crea el entorno de Python e instala las dependencias (automático en los demás comandos)

source: ## Levanta el sistema origen (localhost:3001) y Kafka (localhost:19092)
	docker compose up -d --build redpanda source-system

deploy: $(VENV_READY) ## Crea o actualiza tus objetos en Snowflake (idempotente)
	.venv/bin/python -m retail.pipeline deploy

run-day: $(VENV_READY) ## make run-day DATE=YYYY-MM-DD -> integra lo publicado hasta DATE (incluido)
	@test -n "$(DATE)" || (echo "Uso: make run-day DATE=YYYY-MM-DD"; exit 2)
	.venv/bin/python -m retail.pipeline run-day --date $(DATE)

backfill: $(VENV_READY) ## make backfill FROM=YYYY-MM-DD TO=YYYY-MM-DD
	@test -n "$(FROM)" -a -n "$(TO)" || (echo "Uso: make backfill FROM=YYYY-MM-DD TO=YYYY-MM-DD"; exit 2)
	.venv/bin/python -m retail.pipeline backfill --from $(FROM) --to $(TO)

stream: $(VENV_READY) ## Arranca tu procesamiento de eventos en segundo plano y devuelve el control
	@mkdir -p .run
	@if [ -f .run/stream.pid ] && kill -0 $$(cat .run/stream.pid) 2>/dev/null; then \
		echo "El stream ya está arrancado (PID $$(cat .run/stream.pid))"; \
	else \
		nohup .venv/bin/python -m retail.stream > .run/stream.log 2>&1 & echo $$! > .run/stream.pid; \
		echo "Stream arrancado (PID $$(cat .run/stream.pid)) - logs en .run/stream.log"; \
	fi

test: $(VENV_READY) ## Tus tests (unitarios, de datos, de la API...)
	.venv/bin/python -m pytest

api: $(VENV_READY) ## Levanta tu API en :5000 en segundo plano y devuelve el control
	@mkdir -p .run
	@if [ -f .run/api.pid ] && kill -0 $$(cat .run/api.pid) 2>/dev/null; then \
		echo "La API ya está arrancada (PID $$(cat .run/api.pid))"; \
	else \
		nohup .venv/bin/uvicorn retail.api:app --host 0.0.0.0 --port 5000 > .run/api.log 2>&1 & echo $$! > .run/api.pid; \
		echo "API arrancada en http://localhost:5000 (PID $$(cat .run/api.pid)) - logs en .run/api.log"; \
	fi

web: ## Levanta tu dashboard en :8080 en segundo plano y devuelve el control
	@docker rm -f retail-web >/dev/null 2>&1 || true
	docker build -t retail-web ./web
	docker run -d --name retail-web -p 8080:80 $(if $(filter Linux,$(shell uname -s)),--add-host=host.docker.internal:host-gateway,) retail-web
	@echo "Dashboard en http://localhost:8080"

dev: ## Dashboard en modo desarrollo (Vite, :5173) en segundo plano, con recarga al guardar
	@mkdir -p .run
	@if [ -f .run/dev.pid ] && kill -0 $$(cat .run/dev.pid) 2>/dev/null; then \
		echo "Vite ya está arrancado (PID $$(cat .run/dev.pid))"; \
	else \
		nohup ./web/node_modules/.bin/vite web --port 5173 > .run/dev.log 2>&1 & echo $$! > .run/dev.pid; \
		echo "Dashboard (desarrollo) en http://localhost:5173 (PID $$(cat .run/dev.pid)) - logs en .run/dev.log"; \
	fi

mcp: $(VENV_READY) ## (Opcional) Arranca tu servidor MCP en :7000 en segundo plano
	@mkdir -p .run
	@if [ -f .run/mcp.pid ] && kill -0 $$(cat .run/mcp.pid) 2>/dev/null; then \
		echo "El MCP ya está arrancado (PID $$(cat .run/mcp.pid))"; \
	else \
		nohup .venv/bin/python -m retail.mcp_server > .run/mcp.log 2>&1 & echo $$! > .run/mcp.pid; \
		echo "MCP arrancado en http://localhost:7000/mcp (PID $$(cat .run/mcp.pid)) - logs en .run/mcp.log"; \
	fi

stop: ## Para la API, el dashboard, el procesamiento de eventos y el MCP
	@for f in .run/*.pid; do \
		[ -f "$$f" ] || continue; \
		pid=$$(cat "$$f"); \
		if kill $$pid 2>/dev/null; then echo "Parado $$(basename $$f .pid) (PID $$pid)"; \
		else echo "$$(basename $$f .pid) no estaba en marcha"; fi; \
		rm -f "$$f"; \
	done
	@docker rm -f retail-web >/dev/null 2>&1 && echo "Parado web (contenedor retail-web)" || true
	@echo "make stop terminado"

selfcheck: ## Comprueba que podemos leer tu vista, tu topic y tu API (API=... KAFKA=...)
	python -m pip install -q -r selfcheck/requirements.txt
	python selfcheck/selfcheck.py $(if $(API),--api $(API),) $(if $(KAFKA),--kafka $(KAFKA),)

load-test: ## Lanza el test de carga k6 contra tu API (TARGET_URL=http://host.docker.internal:5000)
	docker compose --profile test run --rm load-test