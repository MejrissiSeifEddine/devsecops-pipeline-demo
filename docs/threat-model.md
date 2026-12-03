# Threat model

Scope: the notes API in `app/`, its container image, and the Kubernetes
manifests in `k8s/`. The method is STRIDE applied to a simple data flow:

```text
client --HTTPS--> [ingress / TLS termination] --HTTP--> notes-api pod --> SQLite file
                         (not in this repo)
```

Assets worth protecting: user passwords, the content of notes, the JWT
signing key, and the integrity of the image that gets deployed.

Trust boundaries: the network edge (anything a client sends is untrusted),
and the build pipeline (source code and dependencies become a running image).

## STRIDE table

| # | Category | Threat | Control in the code or manifests | Pipeline stage that checks it |
|---|---|---|---|---|
| S1 | Spoofing | Forged or tampered JWT (wrong key, `alg: none`, no expiry) | Signature verified with a pinned algorithm list; `exp`, `iat`, `sub` required (`app/auth.py`) | Unit tests (`tests/test_auth.py`), semgrep JWT rules |
| S2 | Spoofing | Weak or missing signing key | No default key; start-up fails under 32 characters (`app/config.py`) | Unit tests (`tests/test_config.py`) |
| S3 | Spoofing | Password guessing | scrypt hashing, 12-character minimum, identical answer for unknown user and wrong password | Unit tests. **Residual risk:** no rate limiting |
| T1 | Tampering | SQL injection | `?` placeholders in every query | bandit (B608), semgrep, unit tests with SQL metacharacters |
| T2 | Tampering | User modifies or deletes another user's note | `owner_id` taken from the token and present in every `WHERE` clause (`app/notes.py`) | Unit tests (`tests/test_notes.py`) |
| T3 | Tampering | Vulnerable or malicious dependency or base image | Exact version pins; pinned base image tag | pip-audit, Trivy image scan, weekly scheduled run |
| T4 | Tampering | Process modifies its own container | Read-only root filesystem, non-root user, pip removed from the image | hadolint, Trivy config |
| R1 | Repudiation | A user denies an action | gunicorn access log on stdout only. **Residual risk:** no per-user audit log | none |
| I1 | Information disclosure | Reading another user's note (IDOR) | Same ownership filter as T2; `404` for foreign and missing ids alike | Unit tests |
| I2 | Information disclosure | Secret committed to the repository | Key supplied at run time through a Kubernetes Secret reference; example manifest holds a placeholder | gitleaks |
| I3 | Information disclosure | Stack trace or debug console exposed | Debug off; JSON error handlers return a generic message | bandit (B201), semgrep, unit tests |
| I4 | Information disclosure | Token or note cached or framed by a browser | `Cache-Control: no-store`, CSP, `X-Frame-Options` | Unit tests, ZAP baseline |
| I5 | Information disclosure | Username enumeration | Login gives the same answer either way. **Residual risk:** registration returns `409` for a taken name | Unit tests (login only) |
| D1 | Denial of service | Oversized request body | 64 KiB request limit; field length limits | Unit tests |
| D2 | Denial of service | Container exhausts node resources | CPU and memory limits; `emptyDir` size limits; liveness and readiness probes | Trivy config |
| D3 | Denial of service | Request flooding | **Not addressed** in the application; expected from an ingress or API gateway | none |
| E1 | Elevation of privilege | Container escape or privilege gain after a compromise | `runAsNonRoot`, all capabilities dropped, `allowPrivilegeEscalation: false`, seccomp `RuntimeDefault`, namespace enforcing the restricted Pod Security Standard | Trivy config, hadolint |
| E2 | Elevation of privilege | Compromised pod reaches the Kubernetes API or other services | No service account token mounted; NetworkPolicy with no egress and a single ingress source | Trivy config (static check only) |
| E3 | Elevation of privilege | Client sets fields it should not control (for example `owner_id`) | Only `title` and `body` are read from the request | Unit tests |
| E4 | Elevation of privilege | Compromised pipeline step writes to the repository | Workflow token limited to `contents: read`; checkout does not persist credentials | Review of the workflow file. **Residual risk:** actions pinned by tag, not commit hash |

## Reading the table

Two things stand out.

First, the threats that matter most for this kind of API, T2 and I1, are
logic flaws. No scanner in the pipeline can detect a missing ownership check;
only the tests written for that purpose do. That is why the unit tests are
the first stage and gate the image build.

Second, several rows end with a residual risk. They are listed again in the
README under "Limitations" rather than hidden.
