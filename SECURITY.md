# Segurança — 05-docker-cicd-pipeline

## 1. Versões suportadas

| Versão | Suporte | Observação |
|---|---|---|
| 1.x | ✅ | Linha atual; recebe correções de segurança. |
| < 1.0 | ❌ | Sem suporte. |

Runtime: Python 3.15, imagem `python:3.15-slim`, PostgreSQL 18.1.

## 2. Como reportar uma vulnerabilidade

- Canal: `security@loja01.example` (endereço fictício do domínio de demonstração).
- Prazo de primeira resposta: **2 dias úteis**; triagem e severidade em **5 dias úteis**.
- Disclosure responsável: pedimos **90 dias** ou até a correção ser publicada, o que
  ocorrer primeiro. Não abra issue pública com detalhes exploráveis.
- Inclua: versão/imagem (digest), passos de reprodução, impacto e, se possível, PoC sem
  dados reais.
- Não envie dados pessoais reais; use identificadores fictícios.

## 3. Modelo de ameaças (STRIDE)

| Ameaça | Cenário | Controle | Onde está no código |
|---|---|---|---|
| **S**poofing | Uso de API key vazada para cotar em nome de outro cliente | API key obrigatória, comparação `hmac.compare_digest`, rotação com chave anterior, fingerprint em vez da chave | `interfaces/http/auth.py`, `config.py` |
| **T**ampering | Campo extra tenta alterar o cálculo; SQL injection na zona | Pydantic `extra="forbid"`, limites numéricos, regex; SQL com bind | `interfaces/http/schemas.py`, `infrastructure/db.py` |
| **R**epudiation | Cliente nega ter feito uma cotação | `X-Request-Id` validado/gerado, log JSON estruturado com método, rota, status e duração | `interfaces/http/api.py`, `observability.py` |
| **I**nformation disclosure | Stack trace, DSN ou PII na resposta/log | Erro genérico + `request_id`; máscara de e-mail/CPF/cartão; whitelist de campos no log; `Cache-Control: no-store` | `interfaces/http/errors.py`, `observability.py` |
| **D**enial of service | Flood de cotações ou corpo gigante | Rate limit por principal, limite de `Content-Length`, timeouts do servidor/proxy | `interfaces/http/rate_limit.py`, `interfaces/http/api.py` |
| **E**levation of privilege | Cliente sem escopo chama recurso | `require_scope("shipping:quote")` explícito; container non-root, `read_only`, `no-new-privileges` | `interfaces/http/auth.py`, `Dockerfile`, `docker-compose.yml` |
| **S**upply chain | Dependência maliciosa/vulnerável ou imagem com CVE | Pins exatos, `pip-audit`, `bandit`, `gitleaks`, Trivy com `exit-code: 1`, SBOM/provenance | `.github/workflows/ci.yml`, `pyproject.toml` |

## 4. Controles implementados

- [x] Validação estrita de entrada (`extra="forbid"`, limites, regex) —
  `src/pipeline_demo/interfaces/http/schemas.py`
- [x] Autorização por escopo em endpoint de dados —
  `src/pipeline_demo/interfaces/http/auth.py`
- [x] Rate limit por identidade autenticada — `src/pipeline_demo/interfaces/http/rate_limit.py`
- [x] Limite de payload (16 KiB padrão, configurável) —
  `src/pipeline_demo/interfaces/http/api.py`
- [x] Headers de segurança (HSTS, CSP, nosniff, DENY, no-store, Permissions-Policy) —
  `src/pipeline_demo/interfaces/http/api.py`
- [x] Erro genérico + `request_id`; detalhe técnico só no log —
  `src/pipeline_demo/interfaces/http/errors.py`
- [x] Log JSON com whitelist de campos e máscara de PII —
  `src/pipeline_demo/observability.py`
- [x] SQL parametrizado com `text()` e bind — `src/pipeline_demo/infrastructure/db.py`
- [x] Segredos apenas via ambiente; `.env` no `.gitignore`; exemplo falso —
  `src/pipeline_demo/config.py`, `.env.example`
- [x] Migrations transacionais e idempotentes — `src/pipeline_demo/infrastructure/db.py`
- [x] Docker multi-stage, non-root, slim, sem `latest`, healthcheck —
  `Dockerfile`, `docker-compose.yml`
- [x] Gates de segurança no CI (bandit, pip-audit, gitleaks, Trivy) —
  `.github/workflows/ci.yml`
- [x] Dependências fixadas — `pyproject.toml`

## 5. Dados tratados e classificação

| Dado | Classificação | Onde trafega | Retenção |
|---|---|---|---|
| Código da zona, peso, distância, nível de serviço | Interno | Corpo JSON → banco (zona) | Zonas: enquanto vigentes. Corpo: não é persistido. |
| API key | **Segredo** | Header `X-API-Key` | Enquanto o cliente existir; rotação trimestral. |
| Fingerprint SHA-256 da chave | Interno | Log (`key-<12 hex>`) | 30 dias. |
| `request_id` | Interno | Header + log | 30 dias. |
| E-mail/CPF/cartão | **Pessoal/sensível** | **Não deve existir** neste serviço | Não aplicável |

Este serviço **não armazena dados pessoais de clientes finais**: a cotação recebe apenas
atributos logísticos. O mascaramento existe como defesa em profundidade para logs de
erro e para evolução futura.

## 6. Limites conhecidos e fora de escopo

- Rate limit é **por processo**. Com N réplicas o limite efetivo é N × configurado;
  produção exige Redis ou limitador no ingress.
- Limite de payload usa `Content-Length`; requests chunked precisam ser limitados no
  proxy. Documentado, não implementado.
- TLS não é terminado pela aplicação; HSTS pressupõe HTTPS no ingress.
- Autenticação é machine-to-machine por API key, sem usuário final, MFA ou JWT.
- Não há WAF, bot detection, antivírus de upload (não há upload).
- Não há criptografia em repouso gerenciada pela aplicação (responsabilidade do banco).
- Logs não são armazenados de forma imutável; retenção depende do agregador.

## 7. Verificação local

```powershell
uv venv --python 3.15
uv pip install -e ".[dev]"

uv run ruff check .
uv run mypy src
uv run bandit -q -r src -ll
uv run pip-audit --skip-editable
uv run pytest --cov=pipeline_demo --cov-report=term-missing

docker build -t loja01/pipeline-demo:local .
docker run --rm -p 8000:8000 --env-file .env loja01/pipeline-demo:local
```

Para escanear a imagem:

```powershell
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock `
  aquasec/trivy:0.62.0 image --severity HIGH,CRITICAL loja01/pipeline-demo:local
```

O plano de resposta a incidentes, com exemplo narrado de supply chain e de vazamento de
PII, está em [INCIDENT_RESPONSE.md](INCIDENT_RESPONSE.md). O modelo detalhado de
superfície e confiança está em [SECURITY_MODEL.md](SECURITY_MODEL.md).
