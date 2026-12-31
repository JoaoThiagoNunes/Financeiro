#!/usr/bin/env bash
set -euo pipefail

KEY="/root/.ssh/financeiro_deploy.pub"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Execute como root: sudo bash scripts/show-deploy-key.sh"
  exit 1
fi

if [[ ! -f "${KEY}" ]]; then
  echo "Chave ainda não foi gerada. Rode o instalador primeiro."
  exit 1
fi

echo "Adicione esta chave em GitHub > repositório > Settings > Deploy keys > Add deploy key"
echo "Marque a chave como somente leitura."
echo
cat "${KEY}"
