# Run the same checks as the CI pipeline on a developer machine.
#
#   make check      everything that only needs Python
#   make docker-checks   everything that needs Docker
#
# Tool versions are pinned here; keep them in step with the Jenkinsfile.

PYTHON          ?= python3
VENV            ?= .venv
SEMGREP_VENV    ?= .venv-semgrep
BIN             := $(VENV)/bin
IMAGE           ?= notes-api:local
PORT            ?= 8000

SEMGREP_VERSION := 1.188.0
GITLEAKS_IMAGE  := zricethezav/gitleaks:v8.30.1
HADOLINT_IMAGE  := hadolint/hadolint:v2.15.1
TRIVY_IMAGE     := aquasec/trivy:0.70.0
ZAP_IMAGE       := zaproxy/zap-stable:2.17.1

.DEFAULT_GOAL := help
.PHONY: help install test sast semgrep audit lint-yaml check run \
        secrets hadolint build image-scan iac-scan dast docker-checks clean

help: ## List the available targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

$(BIN)/pytest: requirements.txt requirements-dev.txt
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --quiet --requirement requirements.txt --requirement requirements-dev.txt

install: $(BIN)/pytest ## Create the virtualenv and install dependencies

test: install ## Unit tests (pytest)
	$(BIN)/python -m pytest

sast: install ## Static analysis with bandit
	$(BIN)/bandit --quiet --recursive app wsgi.py

$(SEMGREP_VENV)/bin/semgrep:
	$(PYTHON) -m venv $(SEMGREP_VENV)
	$(SEMGREP_VENV)/bin/pip install --quiet semgrep==$(SEMGREP_VERSION)

semgrep: $(SEMGREP_VENV)/bin/semgrep ## Static analysis with semgrep (downloads rules)
	PATH="$(abspath $(SEMGREP_VENV))/bin:$$PATH" semgrep scan \
		--config p/python --config p/flask --config p/jwt \
		--error --metrics=off app wsgi.py

audit: install ## Known vulnerabilities in dependencies (pip-audit)
	$(BIN)/pip-audit --requirement requirements.txt --strict

lint-yaml: install ## Lint the workflow and the Kubernetes manifests
	$(BIN)/yamllint -c .yamllint .github k8s

check: test sast audit lint-yaml ## All checks that only need Python

run: install ## Run the API locally on $(PORT) with a throw-away key
	SECRET_KEY="$$(openssl rand -hex 32)" DATABASE_PATH=notes.db \
		$(BIN)/gunicorn --bind 127.0.0.1:$(PORT) --no-control-socket wsgi:app

# ---- Targets below need Docker --------------------------------------------

secrets: ## Scan the git history for secrets (gitleaks)
	docker run --rm -v "$(CURDIR):/repo:ro" $(GITLEAKS_IMAGE) git --redact --verbose /repo

hadolint: ## Lint the Dockerfile
	docker run --rm -i $(HADOLINT_IMAGE) hadolint --failure-threshold warning - < Dockerfile

build: ## Build the container image
	docker build --tag $(IMAGE) .

image-scan: build ## Scan the image for HIGH/CRITICAL vulnerabilities (Trivy)
	docker run --rm -v /var/run/docker.sock:/var/run/docker.sock $(TRIVY_IMAGE) \
		image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 $(IMAGE)

iac-scan: ## Scan the Dockerfile and the Kubernetes manifests (Trivy config)
	docker run --rm \
		-v "$(CURDIR)/Dockerfile:/src/Dockerfile:ro" -v "$(CURDIR)/k8s:/src/k8s:ro" \
		$(TRIVY_IMAGE) config --severity HIGH,CRITICAL --exit-code 1 /src

dast: build ## Start the container and run the OWASP ZAP baseline scan against it
	docker network create notes-dast
	docker run --detach --name notes-dast-api --network notes-dast \
		--read-only --tmpfs /data:uid=10001,gid=10001 \
		--cap-drop ALL --security-opt no-new-privileges \
		--env SECRET_KEY="$$(openssl rand -hex 32)" $(IMAGE)
	docker run --rm --network notes-dast $(ZAP_IMAGE) \
		zap-baseline.py -t http://notes-dast-api:8000 -I; \
		status=$$?; \
		docker rm --force notes-dast-api; \
		docker network rm notes-dast; \
		exit $$status

docker-checks: secrets hadolint image-scan iac-scan dast ## All checks that need Docker

clean: ## Remove virtualenvs, caches and local data
	rm -rf $(VENV) $(SEMGREP_VENV) .pytest_cache reports notes.db
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
