# ROADMAP — Onboarding KYC/AML com integração simulada ao Sydle One

> Miniprojeto em Python para um banco digital internacional. Simula a integração com o BPMS Sydle One por meio de um servidor mock, mantendo uma interface que permite trocar pelo Sydle real no futuro.

## Visão geral

Fluxo de abertura de conta:

```text
Cadastro → Validação de documentos → Triagem AML/Sanções/PEP → Score de risco
   → (alto risco) Revisão do analista de compliance → Aprovação/Rejeição → Conta criada
```

## Arquitetura

```text
[CLI (typer) / API (FastAPI)]
            │
   OnboardingService (regras de risco, país, moeda)
     │              │                │
 SydleClient    SanctionsClient    FxClient
 (Protocol)     (mock)             (mock de câmbio)
     ├── MockSydleClient → servidor mock FastAPI + SQLite
     └── RealSydleClient → futuro
```

## Stack

Python 3.12 · uv · FastAPI · httpx · pydantic · SQLite/SQLModel · typer · tenacity · rapidfuzz · pytest · respx · ruff · Docker Compose · (opcional) Streamlit

## Estrutura sugerida

```text
onboarding-kyc/
├── mock_sydle/          # servidor que simula o Sydle One
├── mock_services/       # sanções/PEP e câmbio
├── app/
│   ├── domain/          # modelos e regras de risco
│   ├── clients/         # SydleClient, MockSydleClient, RealSydleClient
│   ├── services/        # OnboardingService
│   └── cli.py
├── config/countries.yaml
├── tests/
├── docker-compose.yml
└── README.md
```

---

## Fase 1 — Setup e domínio
- [x] Criar o repositório e o projeto com `uv`; configurar `ruff`, `pytest` e pre-commit
- [x] Modelos pydantic: `Applicant`, `Document`, `RiskAssessment`, `ComplianceDecision`
- [x] `countries.yaml`: documentos aceitos, risco do país, moeda e idade mínima
- [ ] Estudar a documentação pública da API do Sydle One para aproximar os contratos do mock (pendente de documentação pública contratual)

**Entrega:** projeto rodando `pytest` com os modelos validados.

## Fase 2 — Mock do Sydle One
- [x] `POST /auth/token` (token com expiração)
- [x] `POST /processes/account_onboarding/instances`
- [x] `GET /instances/{id}` e `GET /instances/{id}/history`
- [x] `GET /tasks?role=compliance_analyst` e `POST /tasks/{id}/complete`
- [x] Máquina de estados do processo, persistida em SQLite
- [x] Simulação de falhas configurável: erros 500, latência e token expirado
- [x] Webhooks avisando cada mudança de estado

**Entrega:** mock subindo com `uvicorn` e documentação no `/docs`.

## Fase 3 — Serviços auxiliares mockados (1 dia)
- [x] Lista fictícia de sanções e PEP, com busca aproximada de nomes (`rapidfuzz`)
- [x] Serviço de câmbio (cotações fixas, com variação opcional)

**Entrega:** endpoints `/screening` e `/fx/convert` funcionando.

## Fase 4 — Regras e integração (1–2 dias)
- [x] Interface `SydleClient` e implementação `MockSydleClient`
- [x] Novas tentativas com espera crescente (`tenacity`) e renovação automática do token
- [x] Idempotência (`Idempotency-Key`): o mesmo pedido não cria dois processos
- [x] Score de risco: país, PEP, semelhança com sanções, renda convertida e ocupação
- [x] Decisões: risco baixo → aprovação automática; risco alto → revisão manual; sanção confirmada → rejeição
- [x] Mascarar dados pessoais nos logs (LGPD/GDPR) e manter trilha de auditoria

**Entrega:** fluxo completo rodando de ponta a ponta via código.

## Fase 5 — Interface e demonstração
- [x] CLI: `onboard submit`, `onboard status`, `compliance queue`, `compliance decide`
- [ ] (Opcional) Painel Streamlit — substituído pela Fase 7
- [x] Alerta de prazo para revisões atrasadas (padrão: 24 horas; ajustável na CLI)

**Entrega:** comandos de terminal para operar onboarding e compliance e alertar tarefas acima do prazo. O painel Streamlit continua opcional.

## Fase 6 — Qualidade e entrega (1 dia)
- [x] Testes unitários de cada regra de risco
- [x] Testes de integração com `respx` e testes de ponta a ponta contra o mock
- [x] `docker-compose.yml` para mock, serviços auxiliares e execução sob demanda da aplicação CLI
- [x] README com instruções de execução e o guia para trocar o mock pelo Sydle real

## Fase 7 — Frontend de demonstração (2 a 3 dias)

O frontend é uma camada fina: não repete regras de negócio e nunca chama o mock do Sydle diretamente. Ele consome uma API da aplicação que usa o mesmo `OnboardingService` da CLI.

```text
Navegador ──HTTP/JSON──► API da aplicação (app/api/) ──► OnboardingService ──► SydleClient (Mock hoje, real amanhã)
```

**Stack recomendada:** FastAPI + Jinja2 + HTMX (100% Python, sem Node). Alternativas: Streamlit (mais rápido, menos controle) ou React/Vite (mais esforço).

### 7.1 API da aplicação (0,5–1 dia)
- [ ] `POST /applications` — submete solicitante e documentos, repassando `Idempotency-Key`
- [ ] `GET /applications/{id}` — estado, score, decisão e histórico
- [ ] `GET /compliance/tasks` — fila com sinalização de prazo vencido (24 h)
- [ ] `POST /compliance/tasks/{id}/decision` — aprovar/rejeitar com justificativa
- [ ] `GET /countries` — países e documentos aceitos (lidos do YAML)
- [ ] Testes com `TestClient` e mock em memória

### 7.2 Telas (1–1,5 dia)
- [ ] **Nova solicitação:** formulário com país, documentos filtrados por país, renda e moeda; botões "carregar cenário" para os 4 cenários de demonstração
- [ ] **Detalhe do processo:** linha do tempo das etapas e score decomposto por fator (país, PEP, sanções, renda, ocupação)
- [ ] **Fila de compliance:** tabela com risco, tempo decorrido, alerta de atraso e painel lateral de decisão
- [ ] **Painel do mock:** ligar/desligar falhas simuladas para demonstrar retries e idempotência

### 7.3 Atualização ao vivo (0,5 dia)
- [ ] Polling periódico do estado do processo e da fila
- [ ] (Opcional) Webhooks do mock repassados ao navegador via SSE

### 7.4 Qualidade (0,5 dia)
- [ ] Testes ponta a ponta com Playwright (Python) para cada cenário
- [ ] Perfis fictícios de acesso (solicitante e analista) para mostrar separação de papéis
- [ ] Identificador fiscal mascarado nas telas, como nos logs
- [ ] Aviso fixo de "dados fictícios" e textos em inglês (ou bilíngues)
- [ ] Serviço web no `docker-compose.yml` e README atualizado

**Entrega:** interface web para submeter solicitações, acompanhar processos e operar a fila de compliance, executando os 4 cenários sem terminal.

## Fase 8 — CI/CD com GitHub Actions (1 a 1,5 dia)

Integração contínua a cada push e pull request; deploy automático só quando os testes passam na branch `main`. O Actions testa e publica, mas não hospeda: o ambiente de demonstração fica em um serviço como Render, Railway ou Fly.io.

```text
push/PR ──► lint + testes ──► testes contra o mock ──► Playwright ──► build das imagens ──► (main) deploy ──► smoke test
```

### 8.1 Integração contínua — `.github/workflows/ci.yml` (0,5 dia)
- [x] Disparo em `push` e `pull_request`; cache do `uv`
- [x] `ruff check` e `ruff format --check`
- [x] Testes unitários e de integração (`respx`) com relatório de cobertura salvo como artefato
- [x] Subir mock do Sydle e serviços auxiliares (`docker compose up -d --build --wait`) e rodar os testes
- [x] Testes Playwright do frontend em modo headless, com capturas de tela salvas em caso de falha
- [ ] Proteção da branch `main`: merge apenas com CI verde

### 8.2 Imagens e publicação (0,5 dia)
- [x] `Dockerfile` multi-stage para app/API, mock do Sydle e serviços auxiliares
- [x] Build e push das imagens para o GitHub Container Registry (`ghcr.io`), com tag do commit e `latest`
- [x] Varredura de dependências (`pip-audit`) e imagens (`Trivy`)

### 8.3 Deploy automático — `.github/workflows/deploy.yml` (0,5 dia)
- [x] Disparo após CI verde na `main` (`workflow_run`) e manual (`workflow_dispatch`)
- [x] Workflow vinculado ao ambiente `demo`, com nomes de variáveis/segredos documentados
- [ ] Configurar o ambiente `demo` e os segredos depois de escolher o provedor
- [ ] Deploy via hook/CLI do provedor escolhido (Render, Railway ou Fly.io)
- [x] Smoke test implementado para `/health` da API e dos mocks e cenário de baixo risco
- [ ] Validar o smoke test no ambiente hospedado e configurar rollback pelo provedor

### 8.4 Sydle real (futuro)
- [ ] Job manual separado com `SYDLE_ADAPTER=real` e credenciais em *Secrets*, sem bloquear o CI principal

O provedor de hospedagem ainda não foi escolhido. Por isso, o deploy permanece desativado até configurar `DEMO_DEPLOY_ENABLED=true`, o hook e as URLs no ambiente GitHub `demo`; o workflow genérico envia a tag da imagem em JSON e pressupõe que o hook do provedor saiba implantá-la. A seção 8.4 (Sydle real) não faz parte desta entrega.

**Entrega:** CI, varredura e publicação de imagens preparadas; deploy e proteção da branch aguardam configuração administrativa/provedor.

---

## Cenários de demonstração
1. Cliente brasileiro de baixo risco → aprovado automaticamente
2. Nome parecido com alguém da lista de sanções → revisão manual → aprovado pelo analista
3. País de alto risco e renda alta em moeda estrangeira → conversão → revisão manual
4. Sydle fora do ar no meio do processo → novas tentativas recuperam sem duplicar o pedido

## Futuro
- [ ] `RealSydleClient` integrado ao Sydle One de verdade
- [ ] Fluxo de chargeback (disputa de transação) reaproveitando a mesma base
- [ ] Métricas com Prometheus/Grafana

**Estimativa total:** 9 a 12,5 dias (incluindo as Fases 7 e 8).
