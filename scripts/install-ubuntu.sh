#!/usr/bin/env bash
set -euo pipefail

# Instala o Financeiro em Ubuntu Server (VM no Proxmox) e ativa o deploy automático.
# Uso:
#   sudo GIT_REPO_URL=git@github.com:SEU_USUARIO/financeiro.git bash scripts/install-ubuntu.sh

APP_DIR="${APP_DIR:-/opt/financeiro}"
APP_PORT="${APP_PORT:-8080}"
GIT_BRANCH="${GIT_BRANCH:-main}"
POLL_SECONDS="${POLL_SECONDS:-30}"
GIT_REPO_URL="${GIT_REPO_URL:-}"
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEPLOY_KEY="/root/.ssh/financeiro_deploy"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Execute como root: sudo GIT_REPO_URL=... bash scripts/install-ubuntu.sh"
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ca-certificates curl gnupg git openssh-client rsync python3 util-linux

if [[ -z "${GIT_REPO_URL}" && -d "${SOURCE_DIR}/.git" ]]; then
  GIT_REPO_URL="$(git -C "${SOURCE_DIR}" remote get-url origin 2>/dev/null || true)"
fi

if [[ -z "${GIT_REPO_URL}" ]]; then
  echo "Defina GIT_REPO_URL com o repositório do GitHub."
  echo "Exemplo: sudo GIT_REPO_URL=git@github.com:SEU_USUARIO/financeiro.git bash scripts/install-ubuntu.sh"
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
  systemctl enable --now docker
fi

mkdir -p /root/.ssh
chmod 700 /root/.ssh
if [[ ! -f "${DEPLOY_KEY}" ]]; then
  ssh-keygen -t ed25519 -f "${DEPLOY_KEY}" -N "" -C "financeiro-deploy@$(hostname)"
fi
chmod 600 "${DEPLOY_KEY}"
ssh-keyscan -t ed25519,rsa github.com >> /root/.ssh/known_hosts 2>/dev/null || true
sort -u /root/.ssh/known_hosts -o /root/.ssh/known_hosts

export GIT_SSH_COMMAND="ssh -i ${DEPLOY_KEY} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"

PRESERVE_DIR="$(mktemp -d)"
if [[ -d "${APP_DIR}/data" ]]; then
  mkdir -p "${PRESERVE_DIR}/data"
  cp -a "${APP_DIR}/data/." "${PRESERVE_DIR}/data/"
fi
if [[ -f "${APP_DIR}/.env" ]]; then
  cp -a "${APP_DIR}/.env" "${PRESERVE_DIR}/.env"
fi

echo
echo "Chave de leitura do GitHub (adicione em Settings > Deploy keys, somente leitura):"
echo
cat "${DEPLOY_KEY}.pub"
echo

if [[ -d "${APP_DIR}/.git" ]]; then
  git -C "${APP_DIR}" remote set-url origin "${GIT_REPO_URL}"
  if ! git -C "${APP_DIR}" fetch --prune origin "${GIT_BRANCH}"; then
    echo
    echo "Não foi possível acessar ${GIT_REPO_URL}."
    echo "Adicione a chave acima no GitHub e rode o instalador de novo."
    exit 1
  fi
  git -C "${APP_DIR}" checkout -B "${GIT_BRANCH}" "origin/${GIT_BRANCH}"
  git -C "${APP_DIR}" reset --hard "origin/${GIT_BRANCH}"
else
  rm -rf "${APP_DIR}.tmp"
  if ! git clone --branch "${GIT_BRANCH}" "${GIT_REPO_URL}" "${APP_DIR}.tmp"; then
    echo
    echo "Não foi possível clonar ${GIT_REPO_URL}."
    echo "Adicione a chave acima no GitHub e rode o instalador de novo."
    echo "Se o repositório for público, confirme a URL e a branch ${GIT_BRANCH}."
    rm -rf "${APP_DIR}.tmp"
    exit 1
  fi
  mkdir -p "${APP_DIR}"
  rsync -a --delete --exclude data --exclude .env "${APP_DIR}.tmp/" "${APP_DIR}/"
  rm -rf "${APP_DIR}.tmp"
fi

mkdir -p "${APP_DIR}/data"
if [[ -d "${PRESERVE_DIR}/data" ]]; then
  cp -a "${PRESERVE_DIR}/data/." "${APP_DIR}/data/"
fi
if [[ -f "${PRESERVE_DIR}/.env" ]]; then
  cp -a "${PRESERVE_DIR}/.env" "${APP_DIR}/.env"
fi
rm -rf "${PRESERVE_DIR}"

if [[ ! -f "${APP_DIR}/.env" ]]; then
  SECRET="$(python3 - <<'PY'
import secrets
print(secrets.token_urlsafe(48))
PY
)"
  cat > "${APP_DIR}/.env" <<EOF
APP_PORT=${APP_PORT}
SECRET_KEY=${SECRET}
DATA_DIR=/data
EOF
fi

cat > /etc/financeiro-deploy.env <<EOF
APP_DIR=${APP_DIR}
GIT_BRANCH=${GIT_BRANCH}
POLL_SECONDS=${POLL_SECONDS}
GIT_REPO_URL=${GIT_REPO_URL}
EOF

chmod +x "${APP_DIR}/scripts/"*.sh
cat > /usr/local/bin/financeiro-deploy <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
exec /bin/bash /opt/financeiro/scripts/deploy.sh --force "$@"
EOF
chmod 0755 /usr/local/bin/financeiro-deploy
cp "${APP_DIR}/deploy/financeiro-watch.service" /etc/systemd/system/financeiro-watch.service
touch /var/log/financeiro-deploy.log
chmod 644 /var/log/financeiro-deploy.log

systemctl daemon-reload
systemctl enable --now docker

cd "${APP_DIR}"
docker compose --env-file .env up -d --build

systemctl enable --now financeiro-watch.service

echo
echo "Financeiro no ar."
echo "Acesse: http://$(hostname -I | awk '{print $1}'):${APP_PORT}"
echo "Os dados ficam em ${APP_DIR}/data/financeiro.db"
echo "Depois de um git push na branch ${GIT_BRANCH}, a VM atualiza sozinha em até ${POLL_SECONDS}s."
echo "Para forçar: sudo financeiro-deploy"
echo "Para ver a chave de novo: sudo bash ${APP_DIR}/scripts/show-deploy-key.sh"
