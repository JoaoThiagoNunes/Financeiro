# Financeiro

Sistema local para organizar despesas pessoais. Roda em uma VM Ubuntu Server no Proxmox, com dashboard, lançamento rápido e categorização automática.

## O que ele faz

- Lança despesas com valor, data, forma de pagamento, parcelas e observações
- Sugere a categoria sozinho a partir da descrição (`iFood` → Alimentação, `Uber` → Transporte, `Netflix` → Assinaturas)
- Aprende quando você corrige a categoria
- Mostra dashboard com totais, comparação com o mês anterior, média diária, gráficos e alertas de orçamento
- Mantém histórico com busca, filtros, edição, exclusão e exportação CSV
- Controla orçamentos por categoria e contas recorrentes (aluguel, internet, assinaturas)
- Separa os dados por perfil, com as abas **Pessoal** e **Empresa**, e permite criar outros perfis

Menu: **Dashboard**, **Lançar despesa**, **Histórico**, **Categorias**, **Orçamentos**, **Recorrentes** e **Configurações**. As abas no topo alternam o perfil ativo.

## Requisitos da VM

- Ubuntu Server 22.04 ou 24.04
- 1 vCPU e 1 GB de RAM já bastam
- Porta `8080` liberada na rede local
- Acesso de saída à internet para o GitHub e o Docker
- Docker (o instalador coloca, se ainda não existir)

## 1. Publicar o código no GitHub

No computador, com este projeto já versionado:

```bash
git remote add origin git@github.com:SEU_USUARIO/financeiro.git
git push -u origin main
```

O repositório pode ser privado. Não envie `.env`, `.venv` nem `data/financeiro.db`.

## 2. Primeira instalação na VM

Copie só o instalador ou clone o repositório na VM. Depois rode:

```bash
sudo GIT_REPO_URL=https://github.com/SEU_USUARIO/financeiro.git bash scripts/install-ubuntu.sh
```

Se o repositório for privado, use a URL SSH e autorize a chave da VM:

```bash
sudo GIT_REPO_URL=git@github.com:SEU_USUARIO/financeiro.git bash scripts/install-ubuntu.sh
```

Na primeira execução o instalador mostra uma chave pública. Cole essa chave em:

`GitHub > repositório > Settings > Deploy keys > Add deploy key`

Deixe a chave **somente leitura** e rode o mesmo comando de novo.

O instalador clona o código em `/opt/financeiro`, sobe o Docker e ativa o watcher. Abra:

```text
http://IP-DA-VM:8080
```

Na primeira visita, defina a senha de acesso. Os lançamentos ficam em `/opt/financeiro/data/financeiro.db`.

## Atualização automática

No computador:

```bash
git add .
git commit -m "ajuste no dashboard"
git push
```

A VM consulta a branch `main` a cada 30 segundos. Quando encontra um commit novo, preserva `data/` e `.env`, reconstrói o container e só considera o deploy ok se `/api/health` responder.

Para forçar na hora, na VM:

```bash
sudo financeiro-deploy
```

Logs:

```bash
sudo tail -f /var/log/financeiro-deploy.log
sudo systemctl status financeiro-watch
```

## Backup

O banco é um único arquivo SQLite:

```bash
cp /opt/financeiro/data/financeiro.db /algum/lugar/financeiro-$(date +%F).db
```

Também dá para baixar o banco e o CSV pela tela de Configurações.

Para restaurar:

```bash
cd /opt/financeiro
docker compose down
cp /backup/financeiro.db data/financeiro.db
docker compose up -d
```

## Sem o instalador, só com Docker

```bash
cp .env.example .env
# edite SECRET_KEY
docker compose up -d --build
```

## Sem Docker, só com Python

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DATA_DIR="$PWD/data"
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

## Desenvolvimento

```bash
bash scripts/run-dev.sh
```

A API de saúde fica em `/api/health`.
