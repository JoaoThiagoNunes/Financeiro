#!/usr/bin/env bash
set -euo pipefail

# Consulta o remoto e dispara o deploy quando a branch principal mudar.

APP_DIR="${APP_DIR:-/opt/financeiro}"
GIT_BRANCH="${GIT_BRANCH:-main}"
POLL_SECONDS="${POLL_SECONDS:-30}"
LOG_FILE="${LOG_FILE:-/var/log/financeiro-deploy.log}"

if [[ -f /etc/financeiro-deploy.env ]]; then
  # shellcheck disable=SC1091
  source /etc/financeiro-deploy.env
fi

APP_DIR="${APP_DIR:-/opt/financeiro}"
GIT_BRANCH="${GIT_BRANCH:-main}"
POLL_SECONDS="${POLL_SECONDS:-30}"

log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') [watch] $*" | tee -a "${LOG_FILE}"
}

setup_git_ssh() {
  local key="/root/.ssh/financeiro_deploy"
  if [[ -f "${key}" ]]; then
    export GIT_SSH_COMMAND="ssh -i ${key} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
  fi
}

log "Watcher iniciado. Intervalo: ${POLL_SECONDS}s. Branch: ${GIT_BRANCH}."

while true; do
  if [[ -d "${APP_DIR}/.git" ]]; then
    setup_git_ssh
    if git -C "${APP_DIR}" fetch --prune origin "${GIT_BRANCH}" >/dev/null 2>&1; then
      LOCAL_SHA="$(git -C "${APP_DIR}" rev-parse HEAD)"
      REMOTE_SHA="$(git -C "${APP_DIR}" rev-parse "origin/${GIT_BRANCH}" 2>/dev/null || true)"
      if [[ -n "${REMOTE_SHA}" && "${LOCAL_SHA}" != "${REMOTE_SHA}" ]]; then
        log "Novo commit detectado: ${LOCAL_SHA:0:7} -> ${REMOTE_SHA:0:7}"
        if ! /bin/bash "${APP_DIR}/scripts/deploy.sh"; then
          log "Deploy automático falhou. Nova tentativa no próximo ciclo."
        fi
      fi
    else
      log "Falha ao consultar o remoto. Nova tentativa em ${POLL_SECONDS}s."
    fi
  else
    log "Aguardando repositório em ${APP_DIR}."
  fi
  sleep "${POLL_SECONDS}"
done
