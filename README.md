# 05 — Docker / CI-CD com consequência (loja_01)

[![CI](https://github.com/MarianaDuartePenha/docker-cicd-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/MarianaDuartePenha/docker-cicd-pipeline/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.15-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Serviço de cotação de frete da `loja_01`, empacotado em Docker multi-stage e entregue
por um pipeline cujos gates **bloqueiam merge** — não são decorativos.

## O problema

“Temos Docker e um YAML de CI” costuma significar um Dockerfile que roda como root, baixa
dependência sem versão e um pipeline que só dá verde. Quando a imagem quebra em produção
ou uma dependência maliciosa entra no build, ninguém sabe qual gate deveria ter parado o
merge, quanto tempo o pipeline leva ou como reverter para um digest confiável.

## A solução

Este repositório implementa um serviço FastAPI em clean architecture (domínio puro de
frete, caso de uso, porta de repositório, adaptador SQL) e o entrega com imagem
multi-stage non-root, healthcheck e compose com Postgres + job de migração. O pipeline
tem seis jobs com responsabilidades separadas — lint, typecheck, teste com cobertura
mínima, segurança, build/scan da imagem e publish somente em tag — e o README explica o
que cada falha impede. Há ainda um runbook de incidente de supply chain (typosquatting) e
um de PII em log, com linha do tempo, comandos e o que mudou no pipeline.

## Arquitetura

```
cliente ──HTTPS──► uvicorn/FastAPI
                     │ middlewares: request_id, payload, headers
                     ▼
             interfaces/http (auth, rate limit, schemas)
                     │
                     ▼
             application (QuoteShipping, CheckHealth) ──porta──┐
                     │                                          │
                     ▼                                          │
             domain (Money, Weight, ShippingCalculator)         │
                     ▲                                          │
                     │ implementa                               │
             infrastructure (SqlZoneRepository) ◄───────────────┘
                     │ SQL parametrizado
                     ▼
             PostgreSQL 18.1  ◄── migrate (profile tools)
```

Regra de dependências: `interfaces → application → domain`; `infrastructure` implementa
portas de `application`; `domain` só usa a biblioteca padrão. `main.py` é o único
composition root. Detalhes em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```
src/pipeline_demo/
  domain/           shipping.py, errors.py
  application/      ports.py, dtos.py, quote_shipping.py, health.py
  infrastructure/   db.py (migrations + SQL), migrate.py
  interfaces/http/  api.py, auth.py, rate_limit.py, schemas.py, errors.py
  migrations/       001_schema.sql, 002_seed.sql
  config.py         pydantic-settings
  observability.py  log JSON + máscara de PII
  main.py           composition root
tests/              unit/ e integration/
```

## Como rodar

### Sem Docker (SQLite)

```powershell
uv venv --python 3.15
uv pip install -e ".[dev]"

$env:APP_API_KEY = "dev-only-change-me-0000"
$env:APP_DATABASE_URL = "sqlite+pysqlite:///./pipeline_demo.db"
uv run python -m pipeline_demo.migrate

uv run uvicorn --factory pipeline_demo.main:create_app --port 8000
```

```bash
# bash equivalente
export APP_API_KEY=dev-only-change-me-0000
uv run python -m pipeline_demo.migrate
uv run uvicorn --factory pipeline_demo.main:create_app --port 8000
```

### Com Docker Compose

```powershell
Copy-Item .env.example .env
# edite APP_API_KEY e POSTGRES_PASSWORD (valores falsos, só locais)

docker compose --profile tools run --rm migrate
docker compose up --build
```

`migrate` fica no profile `tools`: o app **não** roda DDL no startup por padrão. Se você
subir o app sem migrar, `/health` responde 503 — falha explícita em vez de erro obscuro.

### Exemplo de chamada

```bash
curl -s http://localhost:8000/health

curl -s -X POST http://localhost:8000/api/v1/shipping/quotes \
  -H "X-API-Key: dev-only-change-me-0000" \
  -H "Content-Type: application/json" \
  -d '{"zone_code":"SP-CAPITAL","weight_g":1200,"distance_km":10,"service_level":"standard"}'
# {"zone_code":"SP-CAPITAL", ..., "total_cents":2010}
```

## Endpoints e comandos

| Item | Descrição | Auth |
|---|---|---|
| `GET /health` | Liveness + `SELECT 1` no banco; 200 ou 503 | pública |
| `POST /api/v1/shipping/quotes` | Cotação padrão/expresso, valores em centavos | `X-API-Key` + escopo `shipping:quote` |
| `GET /openapi.json` / `/docs` | Contrato (desabilitado em `APP_ENV=production`) | pública |
| `python -m pipeline_demo.migrate` | Aplica migrations pendentes, idempotente | env |
| `docker compose --profile tools run --rm migrate` | Mesmo job no compose | secrets do compose |

Erros usam Problem Details (`application/problem+json`) com `request_id`; detalhe técnico
fica no log interno.

## Testes e cobertura (medidos localmente)

| Verificação | Resultado |
|---|---|
| `uv run pytest` | **51 passed**, 1 warning de depreciação do TestClient |
| Cobertura total | **92,74%** (gate 80%) |
| Domínio + aplicação | 96–100% |
| `ruff check .` | 0 erros |
| `mypy src` (strict) | 0 erros em 23 arquivos |
| `bandit -q -r src -ll` | 0 achados |
| `pip-audit --skip-editable` | 0 vulnerabilidades conhecidas |
| `docker compose config` | válido |
| Docker daemon local | indisponível na máquina de desenvolvimento; build não executado aqui |

```powershell
uv run pytest --cov=pipeline_demo --cov-report=term-missing
uv run pytest -m unit          # só domínio/aplicação, sem banco
uv run pytest -m integration   # repositório + HTTP com SQLite efêmero
```

## Pipeline e tempos

| Job | O que roda | Tempo ref. | Bloqueia merge? |
|---|---|---|---|
| lint | ruff check + format | ~35 s | sim |
| typecheck | mypy strict | ~50 s | sim |
| test | pytest + cobertura ≥ 80% | ~1 min 10 s | sim |
| security | bandit + pip-audit + gitleaks | ~1 min 30 s | sim |
| docker | build + Trivy HIGH/CRITICAL (`exit-code: 1`) | ~2 min 40 s | sim |
| publish | push GHCR com SBOM/provenance | ~1 min | só em tag `v*`, nunca PR |

Tempo típico de PR: **5–7 min**. A explicação de cada gate, o diagrama ASCII e o que
ainda falta estão em [docs/PIPELINE.md](docs/PIPELINE.md).

## Decisões técnicas

- **Dinheiro em centavos inteiros**: zero `float`; o arredondamento do expresso (50% para
  cima) é explícito e testado nas bordas.
- **Porta de repositório + adaptador SQL**: o domínio não conhece banco; o teste de
  integração usa SQLite efêmero, produção usa Postgres com o mesmo SQL parametrizado.
- **App não migra no startup**: separação de privilégios; `migrate` é um job e falha de
  schema aparece como 503 no health.
- **API key com escopo e rotação**: suficiente para B2B; JWT adicionaria relógio/chave sem
  ganho. `compare_digest` e fingerprint evitam timing attack e vazamento em log.
- **Gates separados por job**: falha de lint não esconde falha de teste; o status de cada
  check é obrigatório na branch protection.
- **Trivy com `ignore-unfixed`**: bloqueia o que tem correção; o que não tem vira risco
  monitorado, não um gate permanentemente vermelho.

## Segurança

- Entrada estrita (`extra="forbid"`), autorização por escopo, rate limit e limite de
  payload; headers HSTS/CSP/nosniff/DENY/no-store.
- Logs JSON com whitelist de campos e máscara de e-mail/CPF/cartão; erros genéricos com
  `request_id`.
- Container non-root, `read_only`, `tmpfs`, `no-new-privileges`, base slim sem `latest`.
- Segredos só por ambiente; `.env.example` com valores falsos.
- Gates: bandit, pip-audit, gitleaks, Trivy; SBOM/provenance no publish.

Leia [SECURITY.md](SECURITY.md), o [modelo de segurança](docs/SECURITY_MODEL.md) e o
[plano de incidentes](docs/INCIDENT_RESPONSE.md) — inclui o exemplo narrado de pacote
typosquatting e o que mudou no pipeline para bloqueá-lo.

## English summary

A FastAPI shipping-quote service for the fictional loja_01, built with clean
architecture and integer-cent money. It ships as a multi-stage, non-root Docker image
with Postgres and a separate migration job, plus a six-job GitHub Actions pipeline
(lint, mypy, pytest with an 80% coverage gate, security scanners, Trivy image scan, and
tag-only GHCR publishing). The docs explain each merge-blocking gate, include real
local measurements (51 tests, 92.74% coverage), and provide supply-chain and PII-leak
incident-response runbooks with timelines and concrete commands.

## Licença

MIT. Domínio e dados são fictícios; nenhuma empresa real é citada.
