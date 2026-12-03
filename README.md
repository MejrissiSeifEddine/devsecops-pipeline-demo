# devsecops-pipeline-demo

A small notes API and a CI pipeline that runs security checks on it at every
push. This is a personal learning project: the application is deliberately
tiny so that the interesting part, the pipeline, stays easy to read from end
to end.

It contains:

- a Flask REST API (register, login with JWT, per-user notes) with unit tests;
- a Dockerfile and Kubernetes manifests written with hardening in mind;
- a GitHub Actions workflow with one job per security check;
- the same pipeline as a Jenkinsfile, and a Makefile to run the checks locally;
- a short [threat model](docs/threat-model.md).

## Pipeline

```mermaid
flowchart LR
    push([push / pull request / weekly]) --> tests[Unit tests<br/>pytest]
    push --> secrets[Secret scan<br/>gitleaks]
    push --> bandit[SAST<br/>bandit]
    push --> semgrep[SAST<br/>semgrep]
    push --> audit[Dependency audit<br/>pip-audit]
    push --> hadolint[Dockerfile lint<br/>hadolint]
    push --> iac[Manifest scan<br/>Trivy config]
    tests --> image[Image build + scan<br/>Trivy]
    hadolint --> image
    image --> dast[DAST<br/>OWASP ZAP baseline]
```

Each box is a separate job in
[`.github/workflows/security.yml`](.github/workflows/security.yml). The image
is only built once the unit tests and the Dockerfile lint have passed, and the
dynamic scan only runs once the image scan has passed. Reports are uploaded
as build artifacts. The workflow token is read-only (`contents: read`).

### What each stage catches

| Stage | Tool | Fails the build? | Example of what it catches |
|---|---|---|---|
| Unit tests | pytest | yes | A refactor removes `AND owner_id = ?` from a query: the test where Bob requests Alice's note gets `200` instead of `404`. |
| Secret scan | gitleaks | yes | An AWS access key or a private key pasted into a file and committed. |
| SAST | bandit | yes | `app.run(debug=True)` (B201), or a SQL query built by string concatenation (B608). |
| SAST | semgrep | yes | `jwt.decode(..., options={"verify_signature": False})`, or request data flowing into a SQL string in a Flask view. |
| Dependency audit | pip-audit | yes | A pinned version of Flask, Werkzeug or PyJWT that has a published vulnerability. |
| Dockerfile lint | hadolint | yes (warning and above) | An unpinned base image (`FROM python:latest`, DL3007) or `pip install` without pinned versions (DL3013). |
| Image scan | Trivy | yes (HIGH/CRITICAL with a fix) | A vulnerable OpenSSL or glibc package inherited from the base image. |
| Manifest scan | Trivy config | yes (HIGH/CRITICAL) | A container allowed to run as root or with a writable root filesystem. |
| DAST | OWASP ZAP baseline | no (report only) | A missing security header on a response actually served by the running container. |

The bandit and semgrep examples were checked against a deliberately bad
throw-away file; the others are taken from each tool's documented rules.

### GitHub Actions and Jenkins

The GitHub Actions workflow is the pipeline that runs on this repository.
The [`Jenkinsfile`](Jenkinsfile) describes the same stages for Jenkins and is
provided as an equivalent; it is not run by this repository's CI. It expects
an agent with Docker and the Docker Pipeline plugin.

## The application

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/healthz` | no | Liveness check |
| POST | `/auth/register` | no | Create an account (`username`, `password`) |
| POST | `/auth/login` | no | Exchange credentials for a JWT valid 15 minutes |
| GET | `/notes` | Bearer | List the caller's notes |
| POST | `/notes` | Bearer | Create a note (`title`, `body`) |
| GET, PUT, DELETE | `/notes/<id>` | Bearer | Read, replace or delete one of the caller's notes |

Security-relevant choices, all visible in `app/`:

- **Ownership checks.** The user id comes only from the verified token. Every
  query on notes filters on it. A note owned by someone else returns `404`,
  the same answer as a note that does not exist.
- **Parameterised SQL.** All queries use `?` placeholders (`sqlite3`).
- **Passwords.** Stored as salted scrypt hashes (`werkzeug.security`), 12
  characters minimum.
- **JWT.** HS256 with the algorithm list pinned on verification; `exp`, `iat`
  and `sub` are required.
- **Input validation.** Type and length checks on every field; request bodies
  over 64 KiB are rejected.
- **Configuration.** Read from environment variables. There is no default
  `SECRET_KEY`: the application refuses to start without one of at least 32
  characters. Debug mode is off.
- **Headers.** `Content-Security-Policy`, `X-Content-Type-Options`,
  `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store` and
  `Strict-Transport-Security` on every response.

Environment variables:

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `SECRET_KEY` | yes | none | JWT signing key, at least 32 characters |
| `DATABASE_PATH` | no | `notes.db` | SQLite file |
| `TOKEN_TTL_SECONDS` | no | `900` | Token lifetime (60 to 86400) |

## Running it locally

Requirements: Python 3.11 or newer and `make`. Docker is only needed for the
container targets.

```sh
make check        # unit tests, bandit, pip-audit, yamllint
make semgrep      # semgrep, in its own virtualenv (downloads the rule packs)
make run          # start the API on http://127.0.0.1:8000 with a random key
```

In a second terminal:

```sh
API=http://127.0.0.1:8000
PW_A="$(openssl rand -hex 12)"; PW_B="$(openssl rand -hex 12)"
json='Content-Type: application/json'

curl -s -H "$json" -d "{\"username\":\"alice\",\"password\":\"$PW_A\"}" $API/auth/register
curl -s -H "$json" -d "{\"username\":\"bob\",\"password\":\"$PW_B\"}"   $API/auth/register

token() { curl -s -H "$json" -d "{\"username\":\"$1\",\"password\":\"$2\"}" $API/auth/login \
          | python3 -c 'import sys, json; print(json.load(sys.stdin)["access_token"])'; }
TOKEN_A="$(token alice "$PW_A")"; TOKEN_B="$(token bob "$PW_B")"

# Alice creates a note and can read it
curl -s -H "Authorization: Bearer $TOKEN_A" -H "$json" -d '{"title":"private","body":"for alice"}' $API/notes
curl -s -H "Authorization: Bearer $TOKEN_A" $API/notes/1

# Bob cannot: 404
curl -s -i -H "Authorization: Bearer $TOKEN_B" $API/notes/1 | head -n 1

# No token: 401
curl -s -i $API/notes | head -n 1
```

With Docker:

```sh
make docker-checks   # gitleaks, hadolint, image build + Trivy, Trivy config, ZAP
make build
docker run --rm -p 8000:8000 --read-only --tmpfs /data:uid=10001,gid=10001 \
  --cap-drop ALL --security-opt no-new-privileges \
  -e SECRET_KEY="$(openssl rand -hex 32)" notes-api:local
```

On a local Kubernetes cluster (for example kind):

```sh
docker build -t notes-api:0.1.0 .
kind load docker-image notes-api:0.1.0
kubectl apply -f k8s/namespace.yaml
kubectl -n notes-demo create secret generic notes-api \
  --from-literal=secret-key="$(openssl rand -hex 32)"
kubectl apply -f k8s/deployment.yaml -f k8s/service.yaml -f k8s/networkpolicy.yaml
kubectl -n notes-demo port-forward deploy/notes-api 8000:8000
```

`k8s/secret.example.yaml` only shows the shape of the Secret. Its value is a
placeholder that the application rejects as too short.

## Repository layout

```text
app/                  Flask application (config, db, auth, notes, validation, headers)
tests/                pytest suite, including ownership and token tests
wsgi.py               gunicorn entry point
Dockerfile            two-stage build, non-root user, healthcheck
k8s/                  Namespace, Deployment, Service, NetworkPolicy, example Secret
.github/workflows/    GitHub Actions pipeline
Jenkinsfile           the same pipeline for Jenkins
Makefile              the same checks, locally
docs/threat-model.md  STRIDE table
```

## Limitations and what is not covered

This is a demonstration, not a production service.

- **Storage.** SQLite in an `emptyDir` volume: one replica only, and the data
  is lost when the pod is replaced.
- **Authentication.** No rate limiting or account lockout, so online password
  guessing is only slowed by the cost of scrypt. Registration reveals whether
  a username is taken. Tokens cannot be revoked before they expire; there is
  no refresh token or logout. HS256 means every verifier holds the signing key.
- **Transport.** The application speaks plain HTTP and assumes TLS is
  terminated in front of it. No Ingress manifest is included.
- **Supply chain.** Actions are pinned to version tags, not commit hashes.
  Python dependencies are pinned by version without `--require-hashes`. The
  image is not signed, no SBOM is produced, and nothing is pushed to a
  registry.
- **Secret scan on rewritten history.** On a push, gitleaks scans the commits
  between the previous and the new head. After a force-push, or on the first
  push of a branch, the previous head does not exist and the job fails without
  scanning; the next normal push scans correctly.
- **No deployment stage.** The pipeline stops after scanning. The Kubernetes
  manifests are checked statically; the pipeline does not apply them to a
  cluster.
- **DAST depth.** The ZAP baseline scan is passive and unauthenticated, and
  its spider finds little on a JSON API. It is kept as a report-only step. An
  authenticated API scan driven by an OpenAPI description would go further.
- **Image scan policy.** Only HIGH and CRITICAL findings that have a fix
  available fail the build. There is no ignore file; if one becomes
  necessary, each entry should carry a reason and an expiry date.
- **Secret scan scope.** In CI, gitleaks scans the commits of the push or pull
  request. `make secrets` scans the whole history.
- **NetworkPolicy.** It only has an effect on a cluster whose network plugin
  enforces policies, and it assumes the ingress controller runs in a
  namespace named `ingress-nginx`.
- **Scanners find known patterns.** A green pipeline means these tools found
  nothing; it does not prove the absence of vulnerabilities. Logic flaws such
  as a missing ownership check are covered here by tests, not by scanners.

## Licence

MIT. See [LICENSE](LICENSE).
