# Modelo de segurança — 05-docker-cicd-pipeline

Este documento complementa o `SECURITY.md` com a superfície de ataque, os limites de
confiança e o ciclo de vida de segredos.

## 1. Ativos

| Ativo | Valor | Proteção |
|---|---|---|
| Tabela de tarifas (`shipping_zones`) | Integridade comercial | DDL apenas via migration; app só lê; bind SQL |
| API key do cliente | Acesso ao cálculo | Env/secret manager; hash para log; rotação |
| Credencial do banco | Acesso a dados | Env/secret manager; usuário de app sem DDL |
| Imagem publicada | Integridade da entrega | Build reproduzível, Trivy, SBOM, provenance, tag sem `latest` |
| Token `GITHUB_TOKEN` do publish | Escrita no GHCR | Escopo mínimo `packages: write`, somente em tag |

## 2. Fronteiras de confiança

```
Internet (não confiável)
   │  TLS terminado no ingress
   ▼
Rede do compose (semi-confiável)
   ├── app  ── SQL ──► db (rede interna, sem porta publicada)
   └── migrate (efêmero, profile tools)
        │
        ▼
GHCR / GitHub Actions (cadeia de suprimentos)
```

- A porta do Postgres **não** é publicada no compose; só a 8000 do app.
- `migrate` roda em profile separado e com o mesmo binário, mas não fica em execução.
- O runner do GitHub é tratado como ambiente de terceiro: nenhum segredo de produção é
  exposto a PRs; `publish` só roda em tag protegida.

## 3. Fluxo de dados e PII

1. Corpo da requisição: `zone_code`, `weight_g`, `distance_km`, `service_level`.
2. Nenhum campo é persistido; apenas o código da zona é usado para consulta.
3. Log de acesso: método, path, status, duração, request_id. **Não** loga corpo, query
   string, IP ou header de autenticação.
4. Resposta de erro: título, detalhe genérico, `instance` e `request_id`.
5. Fingerprint da API key: SHA-256 truncado em 12 hex; não permite reverter a chave.

Conclusão LGPD: o fluxo atual não trata dado pessoal. Se um campo pessoal for adicionado
(ex.: e-mail para notificação), ele deve ser tokenizado antes de persistir e nunca
entrar em log; o teste `test_json_formatter_keeps_only_whitelisted_fields` protege a
whitelist.

## 4. Autenticação e autorização

- Um ou dois segredos configurados (`APP_API_KEY`, `APP_PREVIOUS_API_KEY`) permitem
  rotação sem janela de erro.
- Comparação em tempo constante evita timing attack.
- Escopos vêm de `APP_API_KEY_SCOPES`; o endpoint exige `shipping:quote`. Um cliente
  autenticado sem o escopo recebe 403, não 404 (não escondemos a existência do recurso,
  mas também não executamos regra de negócio).
- Não há identidade de usuário final; o serviço é B2B interno.

## 5. Segredos

| Segredo | Armazenamento | Rotação | Vazamento |
|---|---|---|---|
| `APP_API_KEY` | Secret do orquestrador | 90 dias | Nova chave + `PREVIOUS` por 1 deploy; revogar antiga |
| `POSTGRES_PASSWORD` | Secret do compose/secret manager | 90 dias | Alterar role, recriar app; ver runbook |
| `GITHUB_TOKEN` | Efêmero por run | Automática | Revogar run, revisar logs, reexecutar |
| Token de publish | `GITHUB_TOKEN` com `packages: write` | Por run | Remover versão do GHCR, revogar pacote |

Nunca commitar `.env`; o CI roda gitleaks no histórico completo (`fetch-depth: 0`).

## 6. Container

- Multi-stage: ferramentas de build não vão para o runtime.
- `USER 10001:10001`, sem home, shell `nologin`.
- `read_only: true`, `tmpfs: /tmp`, `no-new-privileges`.
- `PYTHONDONTWRITEBYTECODE=1` evita escrita de `.pyc`.
- Base `slim` fixa em `3.15`; Trivy bloqueia CVE corrigível HIGH/CRITICAL.
- Healthcheck sem `curl`, reduzindo pacotes instalados.

## 7. Riscos residuais

| Risco | Probabilidade | Impacto | Mitigação futura |
|---|---|---|---|
| Rate limit contornado por múltiplas réplicas | Média | Médio | Redis/ingress rate limit |
| Chunked body acima do limite | Baixa | Médio | Limite no proxy |
| Dependência maliciosa sem CVE | Baixa | Alto | Lock com hashes, allowlist, cosign, egress restrito |
| API key compartilhada entre integrações | Média | Médio | Uma chave por cliente + rotação automatizada |
| Log agregador sem retenção definida | Média | Baixo | Política de 30 dias e acesso por papel |

## 8. Revisão

Revisar este modelo a cada mudança de arquitetura, nova dependência de runtime ou
incidente S1/S2. Dono: time de plataforma da `loja_01`. Última revisão: 2026-12-07.
