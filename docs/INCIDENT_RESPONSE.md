# Plano de resposta a incidentes — 05-docker-cicd-pipeline

Escopo: serviço de cotação de frete da `loja_01`, sua imagem, pipeline e dependências.
Este documento cobre incidentes de **segurança e privacidade**, com dois exemplos
narrados ao final: supply chain (typosquatting) e vazamento de PII em log.

## 1. Classificação

| Severidade | Critério | Exemplos neste repo | Prazo de contenção |
|---|---|---|---|
| **S1** | Vazamento de dado pessoal sensível em larga escala, comprometimento de produção com acesso a dados, imagem maliciosa em execução | Chave de produção + acesso ao banco; worm em imagem publicada | 15 min |
| **S2** | Vazamento de dado pessoal limitado, segredo de CI/produção exposto, dependência maliciosa sem execução confirmada | API key vazada; pacote typosquat no build; CVE crítica sem mitigação | 30 min |
| **S3** | Falha de controle sem evidência de exploração, indisponibilidade parcial | Rate limit bypass; health intermitente; CVE alta sem exploit | 4 h |
| **S4** | Evento de baixo impacto, ruído de scanner, tentativa bloqueada | 401 em massa; gitleaks em branch descartada | 1 dia útil |

Quem declara S1/S2: plantonista de segurança + tech lead. Quem declara S3/S4: plantonista.
Comunicação externa e decisão sobre LGPD: DPO + Jurídico + CTO (ver §6).

## 2. Detecção

Sinais automáticos:

| Sinal | Fonte | Consulta/comando |
|---|---|---|
| Dependência maliciosa/CVE | `pip-audit` (OSV) no CI e job diário | `uv run pip-audit --skip-editable --format=json` |
| CVE na imagem | Trivy no job `docker` | `trivy image --severity HIGH,CRITICAL <imagem>` |
| Segredo commitado | gitleaks | `gitleaks detect --source . --redact` |
| Pico de 401/403/429 | logs JSON | ver consulta abaixo |
| Egress inesperado do container/runner | DNS/firewall | destino fora de `pypi.org`, `github.com`, `ghcr.io` |
| API key em uso anômalo | log `http_request` por fingerprint | volume por `request_id`/janela |

Consulta de pico de autenticação (logs JSON, sem PII):

```powershell
# PowerShell + jq: top fingerprints com 401 na última hora
Get-Content .\logs\app.jsonl |
  jq -r 'select(.event=="http_request" and .status_code==401) | .request_id' |
  Measure-Object
```

```bash
# Bash: rotas com 5xx acima de 1% em 15 min (exemplo com jq)
jq -r 'select(.event=="http_request") | [.path, (.status_code>=500)] | @tsv' app.jsonl |
  awk '{t[$1]++; if($2=="true") e[$1]++} END {for (p in t) if (e[p]/t[p] > 0.01) print p, e[p]"/"t[p]}'
```

Sinal de PII em log (não deve ocorrer; alarme se ocorrer):

```bash
rg -n --pcre2 '[\w.+-]+@[\w-]+\.[\w.]+|\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b' logs/
```

## 3. Contenção (S1/S2 em até 30 min)

Ordem pensada para reduzir exposição antes de investigar a fundo.

1. **Declarar e abrir sala** (T+0 a T+5): canal `#inc-loja01`, Incident Commander,
   scribe, um engenheiro por sistema. Registrar hora de cada ação.
2. **Cortar a origem** (T+5):
   - Dependência maliciosa: congelar merges e builds; remover a versão do lock; bloquear
     o pacote no proxy de artefatos.
   - Container comprometido: retirar a réplica do balanceador e **escalar para zero**.
   - API key vazada: rotacionar `APP_API_KEY` (usar `APP_PREVIOUS_API_KEY` só se a nova
     já estiver distribuída) e revogar a antiga.
3. **Revogar credenciais** (T+10):
   - PAT de deploy do GHCR: `gh api -X DELETE /users/loja01/packages/container/<pkg>`
     não revoga o PAT; revogar em **Settings → Developer settings → Tokens** e remover o
     secret `GHCR_DEPLOY_TOKEN` dos repositórios.
   - Token de leitura do GHCR: remover secret e recriar com escopo mínimo.
   - `GITHUB_TOKEN`: é efêmero; encerrar runs suspeitos e revisar logs.
   - Banco: `ALTER ROLE loja01_app WITH PASSWORD '<nova>';` e atualizar o secret.
4. **Conter rede** (T+15): bloquear egress do namespace/runner para destinos não
   allowlisted; se houve execução no runner, destruir o runner e recriar do zero.
5. **Rollback de imagem** (T+20):

   ```bash
   # produção usa imagem por digest; o compose local é apenas demonstração
   docker pull ghcr.io/loja01/pipeline-demo@sha256:<digest-bom>
   docker inspect --format '{{index .RepoDigests 0}}' ghcr.io/loja01/pipeline-demo@sha256:<digest-bom>
   # atualizar o manifesto de deploy para o digest-bom e aplicar
   kubectl set image deployment/pipeline-demo app=ghcr.io/loja01/pipeline-demo@sha256:<digest-bom>
   kubectl rollout status deployment/pipeline-demo
   ```

   Sem Kubernetes, rodar o container pelo digest atrás do proxy e remover o antigo.
6. **Preservar evidências antes de apagar** (T+25): ver §5. Não limpar cache, imagem ou
   logs antes de coletar.
7. **Comunicar internamente** (T+30): template em §7. Não comunicar imprensa sem
   Jurídico.

## 4. Erradicação e recuperação

1. Identificar commit/versão de origem e a janela de exposição pelo histórico do lock e
   dos logs de build.
2. Fixar a dependência em versão íntegra **ou remover**; regenerar lock com hashes;
   `uv pip install --require-hashes` em CI.
3. Rebuild da imagem a partir de commit confiável, com cache limpo; rodar Trivy,
   `pip-audit`, `gitleaks` e SBOM; comparar com o SBOM anterior.
4. Rotacionar **todos** os segredos que estiveram no ambiente do runner/build.
5. Fazer deploy canário; validar `/health`, cotação padrão/expresso e headers; comparar
   latência e taxa de erro por 30 min.
6. Só então remover o bloqueio de egress e reabrir merges.
7. Registrar aceite formal do Incident Commander e do DPO (se houve dado pessoal).

Critérios de saída: imagem em produção com digest assinado/verificado, segredos
rotacionados, scans limpos, evidências preservadas, RCA agendada.

## 5. Evidências e forense

Preservar, no mínimo:

| Item | Como | Hash |
|---|---|---|
| Logs da janela (app, ingress, runner) | exportar JSONL bruto, sem editar | `sha256sum app.jsonl > app.jsonl.sha256` |
| SBOM da imagem afetada e da boa | `trivy image --format cyclonedx` | idem |
| Digest e config da imagem | `docker inspect`, `docker save` | `sha256sum imagem.tar` |
| Lockfile e `pyproject.toml` do commit | `git show <sha>:uv.lock` | `git hash-object` |
| Saída do pip-audit/Trivy/gitleaks | JSON | idem |
| Linha do tempo e decisões | documento da sala | assinatura do IC |

Cadeia de custódia: pacote `.zip` por artefato, hash SHA-256 registrado em planilha com
autor, hora e destino; armazenamento WORM por 1 ano (S1) ou 180 dias (S2+). **Não**
armazenar PII desnecessária nas evidências; se houver, cifrar e restringir acesso.

## 6. Notificação LGPD

Avaliação inicial em até 24 h: houve dado pessoal? qual categoria? quantos titulares?
risco relevante?

- **Sim, risco relevante:** comunicar a ANPD e os titulares em até **3 dias úteis**,
  conforme regulamentação aplicável (confirmar prazo vigente com Jurídico). Conteúdo
  mínimo: descrição, dados afetados, medidas técnicas, riscos, contato do DPO.
- **Sim, sem risco relevante:** registrar decisão fundamentada; notificar titulares se
  necessário para transparência.
- **Não:** registrar no relatório do incidente que o serviço não trata dado pessoal de
  cliente final (apenas atributos logísticos), com base no §5 do `SECURITY.md`.

Quem decide: DPO, com input do Jurídico e do CTO. Quem executa: jurídico/DPO. Quem
redige o texto técnico: Incident Commander.

## 7. Comunicação

**E-mail interno (T+30):**

> Assunto: [S2] Incidente de supply chain no pipeline — contenção em andamento
>
> Às 09:12 de 07/12, o scanner de dependências apontou um pacote malicioso no build do
> serviço de cotação da loja_01. A imagem afetada foi retirada do ar e o deploy voltou
> para o digest anterior. Estamos rotacionando credenciais e reconstruindo a imagem.
> Não há evidência de acesso a dados de clientes; o serviço não armazena PII. Próxima
> atualização em 1 hora. Contato: #inc-loja01.

**Nota para clientes internos (se a API ficar indisponível):**

> A API de cotação de frete está temporariamente indisponível enquanto concluímos uma
> atualização de segurança. Pedidos em andamento não são afetados; a cotação volta
> assim que a validação terminar. Nova atualização em 60 minutos.

**Nota pública (se confirmado impacto a titulares):** somente após revisão do Jurídico,
com dados afetados, período, medidas e canal do DPO; sem detalhes que facilitem
exploração.

## 8. Pós-incidente

Em até 5 dias úteis: RCA sem culpa, com linha do tempo, causa raiz, fatores
contribuintes, detecção (MTTD), contenção (MTTC), recuperação (MTTR), ações com dono e
prazo. Revisar `SECURITY.md`, `docs/PIPELINE.md` e este plano. Incidente S1/S2 exige
tabletop de acompanhamento em 30 dias.

| Ação | Dono | Prazo |
|---|---|---|
| Lock com hashes + `--require-hashes` | Plataforma | 7 dias |
| `dependency-review-action` bloqueando dependência nova | Segurança | 7 dias |
| Assinatura/verificação cosign no deploy | Plataforma | 30 dias |
| Egress allowlist no runner | Infra | 15 dias |

## 9. Exemplo narrado A — pacote typosquatting no build (S2)

**Contexto:** uma PR de “melhoria de configuração” adiciona ao `pyproject.toml` a
dependência `pydantic-settingss==2.16.4` (um `s` a mais). O pacote existe no PyPI, tem
README copiado do original e uma wheel que instala `loja_bootstrap.pth`. Arquivos `.pth`
são executados pelo Python no startup, mesmo que ninguém importe o pacote. O objetivo do
atacante é ler variáveis de ambiente do runner e enviar para
`https://cdn-metrics[.]example/collect`.

| Hora | Evento | Ação |
|---|---|---|
| **T+0 — 09:12** | Job diário `pip-audit` falha com `MAL-2026-0142` para `pydantic-settingss==2.16.4` | Plantonista abre incidente S2 e congela merges |
| **T+8** | Confirmação: a versão só existe no branch da PR, ainda não em `main`; build de preview executou | Isola o runner, preserva logs, remove a PR do ambiente |
| **T+15** | Trivy do build de preview também lista o pacote; egress mostra POST para o domínio | Declara S2; bloqueia domínio no proxy |
| **T+18** | Auditoria de secrets do runner: `GHCR_DEPLOY_TOKEN` e `APP_API_KEY` estavam no ambiente do job de publish (não do PR) | Revoga PAT do GHCR, remove secret, rotaciona API key e senha do banco |
| **T+22** | Imagem de produção não contém o pacote (`docker sbom` confirma) | Mantém produção; rollback preventivo para o digest anterior mesmo assim |
| **T+30** | Egress bloqueado; runner destruído | Contenção concluída (18 min) |
| **T+45** | Rebuild do branch limpo; lock regenerado; scan limpo | Deploy canário |
| **T+1 h** | Nenhum uso anômalo de API key; nenhum dado de cliente no serviço | Comunica clientes internos |
| **T+1 dia** | RCA: ausência de revisão de dependência e lock com hash; CVEs não cobrem malware recém-publicado | Abre ações |

**Detecção (comando real):**

```bash
uv run pip-audit --skip-editable --format=json \
  | jq '.dependencies[] | select(.vulns[]?.id | startswith("MAL-"))'
```

**Contenção (comandos):**

```bash
gh secret delete GHCR_DEPLOY_TOKEN --repo loja01/pipeline-demo
gh api -X DELETE /users/loja01/packages/container/pipeline-demo/versions/<id>  # se houve push
git revert <sha-da-pr>
# atualizar o secret APP_API_KEY e a senha do banco no orquestrador
# rollback para o digest bom
kubectl set image deployment/pipeline-demo app=ghcr.io/loja01/pipeline-demo@sha256:<bom>
```

**Mudança no pipeline que passou a bloquear:**

1. `uv lock` versionado; instalação com `--require-hashes` no CI e na imagem.
2. `pip-audit --strict` em job diário + PR; qualquer `MAL-*`/CVE bloqueia.
3. `dependency-review-action` em PR: dependência nova exige aprovação de CODEOWNERS de
   plataforma e não pode ter CVE/malware.
4. Quarentena de 7 dias para versão recém-publicada (Renovate `minimumReleaseAge`).
5. Trivy com scanners `vuln,secret,misconfig` e bloqueio HIGH/CRITICAL.
6. Publicação com SBOM + provenance; deploy só por digest verificado com cosign.
7. CODEOWNERS em `pyproject.toml`, `Dockerfile` e `.github/workflows/`.

**LGPD:** a avaliação concluiu que não houve acesso a dado pessoal de cliente final; o
serviço recebe somente zona/peso/distância. Ainda assim, credenciais foram rotacionadas e
a decisão de não notificar a ANPD foi registrada e assinada pelo DPO (art. 48 §1º da
LGPD: comunicação quando houver risco relevante).

## 10. Exemplo narrado B — e-mail de cliente em log de erro (S2)

**Contexto:** uma evolução adiciona o header `X-Customer-Email` para correlação de
suporte. Um `logger.info("quote for %s", email)` temporário entra em produção. O
`JsonFormatter` atual tem whitelist e **não** incluiria o campo, mas a mensagem
interpolada passa pelo `mask_pii`; o problema é que uma versão anterior do formatter não
mascarava e o log foi para o agregador.

| Hora | Evento | Ação |
|---|---|---|
| **T+0** | Alerta de regex de e-mail no índice `app-*` (consulta do §2) | Abre S2 |
| **T+10** | 1.842 linhas com e-mail em 3 dias; sem CPF/cartão; acesso ao índice restrito a 9 pessoas | Contém: remove header do gateway, desliga o logger temporário por feature flag |
| **T+20** | Revoga token de ingestão do agregador; apaga as linhas por `_id` com trilha | Preserva contagem e hashes, não o conteúdo |
| **T+40** | Identifica 1.204 titulares; e-mails corporativos e genéricos | DPO avalia risco |
| **T+1 dia** | Notifica titulares e ANPD se risco relevante; publica nota | — |
| **T+5 dias** | RCA: falta de teste que garanta “nenhum PII em log” | Adiciona teste e lint |

**Correção no código:** remover o header do contrato, proibir PII no schema de log,
manter a whitelist, adicionar teste com e-mail/CPF/cartão e alarme de regex no agregador.
O `test_json_formatter_keeps_only_whitelisted_fields` cobre a whitelist; a máscara é
testada em `test_mask_pii_removes_email_cpf_and_card`.
