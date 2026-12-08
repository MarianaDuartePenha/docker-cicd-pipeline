# Pipeline CI/CD — 05-docker-cicd-pipeline

## Diagrama

```
 PR / push                    tags v*
    │                            │
    ▼                            │
┌────────┐                       │
│ lint   │ ruff check + format   │
└───┬────┘                       │
    ▼                            │
┌──────────┐                     │
│typecheck │ mypy --strict       │
└───┬──────┘                     │
    ▼                            │
┌────────┐                       │
│ test   │ pytest + cov ≥ 80%    │
└───┬────┘                       │
    ▼                            │
┌──────────┐                     │
│ security │ bandit + pip-audit  │
│          │ + gitleaks          │
└───┬──────┘                     │
    ▼                            ▼
┌──────────────────────────────────────┐
│ docker: build + trivy HIGH/CRITICAL  │
└───────────────┬──────────────────────┘
                ▼
        ┌────────────────┐
        │ publish ghcr.io│  (somente tag, nunca PR)
        └────────────────┘
```

## Jobs, tempo de referência e o que cada um impede

Tempos de referência em `ubuntu-latest`, com cache do uv quente. O `pytest` local deste
repositório roda em ~1,1 s; os tempos de CI incluem instalação e checkout.

| Job | Etapa | Tempo ref. | Gate | O que impede de entrar em `main` |
|---|---|---|---|---|
| `lint` | `ruff check` + `ruff format --check` | ~35 s | erro de lint ou formatação | Código inconsistente, imports mortos, padrões inseguros baratos (ex.: `eval`, `assert` em produção). |
| `typecheck` | `mypy src` | ~50 s | qualquer erro de tipo | Contrato quebrado entre camadas e `None` não tratado chegando em produção. |
| `test` | `pytest` + `--cov-fail-under=80` | ~1 min 10 s | teste vermelho ou cobertura < 80% | Regressão funcional e queda de cobertura no domínio/aplicação. |
| `security` | `bandit -ll`, `pip-audit`, `gitleaks` | ~1 min 30 s | achado médio/alto, CVE, segredo | SAST, dependência vulnerável e credencial commitada. |
| `docker` | build + Trivy | ~2 min 40 s | CVE HIGH/CRITICAL com correção disponível | Imagem quebrada ou base/dependência vulnerável indo para registry. |
| `publish` | push GHCR + SBOM/provenance | ~1 min | só `refs/tags/v*` | Publicação acidental a partir de PR ou branch. |

**Tempo total típico:** 5–7 min em PR; o job `publish` só existe em tag.

## Por que o merge é bloqueado

O repositório deve ter branch protection exigindo os checks `lint`, `typecheck`, `test`,
`security` e `docker`. Sem isso, o pipeline é apenas informativo. Com os checks
obrigatórios:

1. **Lint + format** evitam discussão de estilo em review e pegam classes inteiras de
   erro (import circular, variável morta, `except` vazio).
2. **Mypy** é o contrato entre `interfaces → application → domain`. Um erro aqui
   normalmente é um `AttributeError` esperando o primeiro cliente.
3. **Cobertura** é um piso, não uma meta: 80% garante que o caminho de cálculo e as
   bordas (peso máximo, zona inexistente, expresso) tenham teste. Cobertura alta com
   assert fraco não é detectada por esse gate — por isso os testes de contrato também
   verificam valores exatos.
4. **Bandit** bloqueia padrões perigosos; **pip-audit** bloqueia CVE conhecida;
   **gitleaks** bloqueia segredo no histórico. Juntos, cobrem a parte barata de supply
   chain.
5. **Trivy com `exit-code: 1`** impede que uma imagem com CVE HIGH/CRITICAL corrigível
   seja publicada. `ignore-unfixed: true` evita bloquear por algo sem correção — a
   exceção é registrada e monitorada.
6. **Publish condicionado a tag** separa “construir” de “entregar”. Um PR não tem
   permissão de `packages: write` no fluxo de publish.

## Regras de operação

- Não usar `latest` em imagem, action ou dependência. Ações estão presas em major
  (`@v4`, `@v7`) e ferramentas de segurança em versão fechada (`trivy-action@0.33.1`).
- Dependabot/Renovate deve abrir PR; o merge passa pelos mesmos gates.
- Se um gate for desabilitado emergencialmente, abrir issue com prazo e registrar no
  `docs/INCIDENT_RESPONSE.md` do incidente que motivou.
- O token do `GITHUB_TOKEN` é efêmero por run; o job `publish` declara apenas
  `contents: read` e `packages: write`.

## O que ainda não está no pipeline

- Assinatura de imagem com cosign/Sigstore e verificação no deploy (recomendado antes de
  produção).
- `dependency-review-action` em PR para bloquear dependência nova com CVE/licença
  incompatível.
- Teste de container em runtime (smoke test com `docker run` + `curl /health`).
- Mutation testing. O gate de 80% não mede qualidade dos asserts.
