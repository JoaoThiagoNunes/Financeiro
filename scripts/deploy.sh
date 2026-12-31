#!/usr/bin/env bash
set -euo pipefail

# Atualiza o Financeiro na VM: busca o commit novo, preserva dados e reconstrói o Docker.
# Uso: sudo financeiro-deploy
#      sudo /opt/financeiro/scripts/deploy.sh
#      sudo /opt/financeiro/scripts/deploy.sh --force

APP_DIR="${APP_DIR:-/opt/financeiro}"
GIT_BRANCH="${GIT_BRANCH:-main}"
LOG_FILE="${LOG_FILE:-/var/log/financeiro-deploy.log}"
LOCK_FILE="${LOCK_FILE:-/var/lock/financeiro-deploy.lock}"
FORCE=0
HEALTH_URL=""

if [[ "${1:-}" == "--force" ]]; then
  FORCE=1
fi

if [[ -f /etc/financeiro-deploy.env ]]; then
  # shellcheck disable=SC1091
  source /etc/financeiro-deploy.env
fi

APP_DIR="${APP_DIR:-/opt/financeiro}"
GIT_BRANCH="${GIT_BRANCH:-main}"

mkdir -p "$(dirname "${LOG_FILE}")" "$(dirname "${LOCK_FILE}")"

log() {
  local line
  line="$(date '+%Y-%m-%d %H:%M:%S') $*"
  echo "${line}" | tee -a "${LOG_FILE}"
}

if [[ "${EUID}" -ne 0 ]]; then
  echo "Execute como root: sudo financeiro-deploy"
  exit 1
fi

exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  log "Outro deploy já está em andamento. Saindo."
  exit 0
fi

if [[ ! -d "${APP_DIR}/.git" ]]; then
  log "Repositório não encontrado em ${APP_DIR}."
  exit 1
fi

cd "${APP_DIR}"

if [[ -f .env ]]; then
  APP_PORT="$(grep -E '^APP_PORT=' .env | tail -n1 | cut -d= -f2- || true)"
fi
APP_PORT="${APP_PORT:-8080}"
HEALTH_URL="http://127.0.0.1:${APP_PORT}/api/health"

setup_git_ssh() {
  local key="/root/.ssh/financeiro_deploy"
  if [[ -f "${key}" ]]; then
    export GIT_SSH_COMMAND="ssh -i ${key} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
  fi
}

setup_git_ssh

log "Buscando ${GIT_BRANCH} em ${APP_DIR}..."
git fetch --prune origin "${GIT_BRANCH}"

LOCAL_SHA="$(git rev-parse HEAD)"
REMOTE_SHA="$(git rev-parse "origin/${GIT_BRANCH}")"

if [[ "${FORCE}" -eq 0 && "${LOCAL_SHA}" == "${REMOTE_SHA}" ]]; then
  log "Já está atualizado em ${LOCAL_SHA}."
  exit 0
fi

log "Atualizando ${LOCAL_SHA} -> ${REMOTE_SHA}"

# data/ e .env estão no .gitignore; o reset não mexe neles.
git checkout -B "${GIT_BRANCH}" "origin/${GIT_BRANCH}"
git reset --hard "origin/${GIT_BRANCH}"

mkdir -p "${APP_DIR}/data"

if [[ ! -f "${APP_DIR}/.env" ]]; then
  log "Arquivo .env ausente. Rode o instalador novamente para recriá-lo."
  exit 1
fi

log "Reconstruindo o container..."
docker compose --env-file .env up -d --build --remove-orphans

log "Aguardando health check em ${HEALTH_URL}..."
ok=0
for _ in $(seq 1 30); do
  if curl -fsS "${HEALTH_URL}" >/dev/null 2>&1; then
    ok=1
    break
  fi
  sleep 2
done

if [[ "${ok}" -ne 1 ]]; then
  log "Health check falhou. Veja: docker compose logs --tail=80"
  docker compose logs --tail=80 | tee -a "${LOG_FILE}" || true
  exit 1
fi

log "Deploy concluído em $(git rev-parse --short HEAD)."

# Recarrega o watcher se o unit file tiver mudado.
if [[ -f /etc/systemd/system/financeiro-watch.service ]]; then
  if ! cmp -s "${APP_DIR}/deploy/financeiro-watch.service" /etc/systemd/system/financeiro-watch.service; then
    cp "${APP_DIR}/deploy/financeiro-watch.service" /etc/systemd/system/financeiro-watch.service
    systemctl daemon-reload
    systemctl restart financeiro-watch.service || true
    log "Serviço financeiro-watch atualizado."
  fi
fi

if [[ ! -x /usr/local/bin/financeiro-deploy ]]; then
  cat > /usr/local/bin/financeiro-deploy <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
exec /bin/bash /opt/financeiro/scripts/deploy.sh --force "$@"
EOF
  chmod 0755 /usr/local/bin/financeiro-deploy
fi
