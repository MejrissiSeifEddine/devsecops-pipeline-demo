// Declarative pipeline with the same stages as .github/workflows/security.yml.
//
// Status: provided as the Jenkins equivalent of the GitHub Actions workflow.
// The GitHub Actions workflow is the one that runs on this repository.
//
// What the Jenkins agent needs:
//   - the Docker CLI and access to a Docker daemon
//   - the "Docker Pipeline" plugin (for the per-stage `agent { docker ... }`)
// No credentials are needed: nothing is pushed or deployed.

// Tool images, pinned to exact versions (keep in step with the Makefile).
def PYTHON   = 'python:3.13.18-slim-trixie'
def GITLEAKS = 'zricethezav/gitleaks:v8.30.1'
def HADOLINT = 'hadolint/hadolint:v2.15.1-debian'
def TRIVY    = 'aquasec/trivy:0.70.0'
def ZAP      = 'zaproxy/zap-stable:2.17.1'

pipeline {
    agent any

    options {
        timestamps()
        timeout(time: 30, unit: 'MINUTES')
        disableConcurrentBuilds()
    }

    environment {
        IMAGE           = "notes-api:${env.BUILD_NUMBER}"
        SEMGREP_VERSION = '1.188.0'
        TRIVY_IMAGE     = "${TRIVY}"
        ZAP_IMAGE       = "${ZAP}"
    }

    stages {
        stage('Unit tests') {
            agent {
                docker {
                    image PYTHON
                    reuseNode true
                }
            }
            // The container runs as the Jenkins user, which has no home
            // directory inside the image; tools need one for their caches.
            environment {
                HOME = "${env.WORKSPACE_TMP}"
            }
            steps {
                sh '''
                    python -m venv "$WORKSPACE_TMP/venv"
                    "$WORKSPACE_TMP/venv/bin/pip" install --quiet \
                        --requirement requirements.txt --requirement requirements-dev.txt
                    mkdir -p reports
                    "$WORKSPACE_TMP/venv/bin/python" -m pytest --junitxml=reports/pytest.xml
                '''
            }
        }

        stage('Secret scan (gitleaks)') {
            agent {
                docker {
                    image GITLEAKS
                    args '--entrypoint='
                    reuseNode true
                }
            }
            steps {
                sh '''
                    mkdir -p reports
                    gitleaks git --redact --report-format sarif \
                        --report-path reports/gitleaks.sarif .
                '''
            }
        }

        stage('SAST (bandit)') {
            agent {
                docker {
                    image PYTHON
                    reuseNode true
                }
            }
            environment {
                HOME = "${env.WORKSPACE_TMP}"
            }
            steps {
                sh '''
                    "$WORKSPACE_TMP/venv/bin/bandit" --recursive app wsgi.py \
                        --format txt --output reports/bandit.txt
                '''
            }
        }

        stage('SAST (semgrep)') {
            agent {
                docker {
                    image PYTHON
                    reuseNode true
                }
            }
            environment {
                HOME = "${env.WORKSPACE_TMP}"
            }
            steps {
                sh '''
                    python -m venv "$WORKSPACE_TMP/venv-semgrep"
                    "$WORKSPACE_TMP/venv-semgrep/bin/pip" install --quiet "semgrep==$SEMGREP_VERSION"
                    PATH="$WORKSPACE_TMP/venv-semgrep/bin:$PATH" semgrep scan \
                        --config p/python --config p/flask --config p/jwt \
                        --error --metrics=off --sarif-output=reports/semgrep.sarif \
                        app wsgi.py
                '''
            }
        }

        stage('Dependency audit (pip-audit)') {
            agent {
                docker {
                    image PYTHON
                    reuseNode true
                }
            }
            environment {
                HOME = "${env.WORKSPACE_TMP}"
            }
            steps {
                sh '''
                    "$WORKSPACE_TMP/venv/bin/pip-audit" --requirement requirements.txt --strict \
                        --format json --output reports/pip-audit.json
                '''
            }
        }

        stage('Dockerfile lint (hadolint)') {
            agent {
                docker {
                    image HADOLINT
                    reuseNode true
                }
            }
            steps {
                sh 'hadolint --failure-threshold warning Dockerfile'
            }
        }

        stage('Image build') {
            steps {
                sh 'docker build --tag "$IMAGE" .'
            }
        }

        stage('Image scan (Trivy)') {
            steps {
                sh '''
                    docker run --rm -v /var/run/docker.sock:/var/run/docker.sock "$TRIVY_IMAGE" \
                        image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 "$IMAGE"
                '''
            }
        }

        stage('Manifest scan (Trivy config)') {
            agent {
                docker {
                    image TRIVY
                    args '--entrypoint='
                    reuseNode true
                }
            }
            environment {
                TRIVY_CACHE_DIR = "${env.WORKSPACE_TMP}/trivy-cache"
            }
            steps {
                sh '''
                    trivy config --severity HIGH,CRITICAL --exit-code 1 Dockerfile
                    trivy config --severity HIGH,CRITICAL --exit-code 1 k8s
                '''
            }
        }

        stage('DAST (OWASP ZAP baseline)') {
            // Informational, as in the GitHub workflow: "-I" makes ZAP return
            // success when it only has warnings to report.
            steps {
                sh '''
                    docker network create "notes-dast-$BUILD_NUMBER"
                    docker run --detach --name "notes-dast-api-$BUILD_NUMBER" \
                        --network "notes-dast-$BUILD_NUMBER" \
                        --read-only --tmpfs /data:uid=10001,gid=10001 \
                        --cap-drop ALL --security-opt no-new-privileges \
                        --env SECRET_KEY="$(openssl rand -hex 32)" "$IMAGE"
                    docker run --rm --network "notes-dast-$BUILD_NUMBER" "$ZAP_IMAGE" \
                        zap-baseline.py -t "http://notes-dast-api-$BUILD_NUMBER:8000" -I
                '''
            }
            post {
                always {
                    sh '''
                        docker rm --force "notes-dast-api-$BUILD_NUMBER" || true
                        docker network rm "notes-dast-$BUILD_NUMBER" || true
                    '''
                }
            }
        }
    }

    post {
        always {
            junit allowEmptyResults: true, testResults: 'reports/pytest.xml'
            archiveArtifacts artifacts: 'reports/**', allowEmptyArchive: true
            sh 'docker image rm "$IMAGE" || true'
        }
    }
}
