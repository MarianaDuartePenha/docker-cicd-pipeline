# Arquitetura — 05-docker-cicd-pipeline

## Visão de 10 000 pés

```
                    ┌──────────────────────────────────────────────┐
   HTTPS            │  Container (python:3.15-slim, UID 10001)     │
 ┌────────┐         │                                              │
 │ cliente│ ──────► │  uvicorn ─► FastAPI                          │
 └────────┘         │    middlewares: request_id, payload, headers │
                    │        │                                     │
                    │        ▼                                     │
                    │  interfaces/http  (rotas, auth, rate limit)  │
                    │        │                                     │
                    │        ▼                                     │
                    │  application      (QuoteShipping, CheckHealth)
                    │        │  porta ZoneRepository               │
                    │        ▼                                     │
                    │  domain           (Money, Weight, Calculator)│
                    │        ▲                                     │
                    │        │ implementa a porta                  │
                    │  infrastructure   (SqlZoneRepository)        │
                    └────────┬─────────────────────────────────────┘
                             │ SQL parametrizado
                             ▼
                    ┌──────────────────┐      ┌───────────────────┐
                    │ PostgreSQL 18.1  │◄─────│ job migrate       │
                    │ volume pgdata    │      │ (profile tools)   │
                    └──────────────────┘      └───────────────────┘
```

## Regra de dependências

```
interfaces ──► application ──► domain
                     ▲
                     │ (implementa portas)
              infrastructure
```

- `domain/` só importa a biblioteca padrão. Não conhece FastAPI, SQLAlchemy, HTTP.
- `application/` depende de `domain` e de `typing.Protocol` (portas).
- `infrastructure/` depende de `application` (conceito de porta) e de `domain` (entidades).
- `interfaces/` depende de `application` e `domain`; nunca importa `infrastructure`.
- `main.py` é o composition root: o único arquivo que importa as três camadas e escolhe
  implementações. É por isso que o container pode ser trocado por SQLite/Postgres sem
  tocar em regra de negócio.

## Fluxo de uma cotação

1. `POST /api/v1/shipping/quotes` chega ao middleware: valida `Content-Length`, cria ou
   reaproveita `X-Request-Id` seguro, abre o escopo de log.
2. `require_scope("shipping:quote")` compara a API key em tempo constante e devolve um
   `Principal` com fingerprint SHA-256 (a chave em claro não é logada nem guardada).
3. `SlidingWindowLimiter` aplica o limite por principal.
4. Pydantic valida o corpo com `extra="forbid"`, limites numéricos e regex de zona.
5. `QuoteShipping` normaliza a entrada, carrega a zona via porta e chama o domínio.
6. `ShippingCalculator` calcula base + peso arredondado para cima + distância + 50% no
   expresso, tudo em centavos inteiros.
7. A resposta volta em JSON; o middleware adiciona headers de segurança e o
   `request_id`. Erros saem como `application/problem+json`.

## Decisões estruturais

| Decisão | Motivo |
|---|---|
| Dinheiro em centavos `int` | Elimina `float` em preço; arredondamento explícito e testável. |
| Peso arredondado para cima | Espelha a prática de transportadoras e evita cobrança abaixo do custo. |
| Zonas no banco, cálculo no domínio | Tarifa muda por operação, regra de cálculo não. |
| API key com escopo, não JWT | Serviço machine-to-machine; JWT traria complexidade de chave/relógio sem ganho. |
| Migrations fora do startup por padrão | App não precisa de DDL em produção; `migrate` roda com credencial própria. |
| Rate limit em memória | Demonstração single-instance; limitação declarada em SECURITY.md. |

## Banco e migrations

- `schema_migrations(version, applied_at)` registra cada arquivo aplicado.
- Cada script e o registro da versão rodam na **mesma transação**.
- `run_migrations` é idempotente: a segunda execução retorna `[]`.
- Seed cria `SP-CAPITAL`, `SP-INTERIOR` e `NORTE`; `ON CONFLICT DO NOTHING` protege
  reexecução.
- O app usa `pool_pre_ping=True`; `/health` executa `SELECT 1` e retorna 503 se o banco
  não responder.
- SQL sempre por bind (`:code`), nunca interpolação de string.

## Deploy

- Imagem multi-stage: builder instala em `/opt/venv`; runtime copia só a venv.
- Runtime non-root (`10001:10001`), `read_only`, `tmpfs /tmp`, `no-new-privileges`.
- `HEALTHCHECK` usa `urllib` da própria imagem (sem `curl` extra).
- Compose sobe `db` → `migrate` (profile `tools`, executado manualmente) → `app`.
- O job `publish` só empurra para `ghcr.io` em tag `v*`, com SBOM e provenance; PR nunca
  publica.

## O que este repositório deliberadamente não tem

- TLS termination (fica no ingress/load balancer).
- Rate limit distribuído (Redis) e autenticação de usuário final.
- Autoscaling, service mesh, observabilidade de produção (fica no repo 10).
