# Contexto do projeto

## Resumo

Este repositório implementa uma demonstração educacional de onboarding KYC/AML (Know Your Customer / Anti-Money Laundering) para abertura de conta. A aplicação recebe dados sintéticos de um solicitante, valida país e documentos, executa triagem fictícia de PEP/sanções, converte renda para USD, calcula um score de risco e decide entre aprovação automática, rejeição por correspondência confirmada em sanções ou revisão manual por compliance.

A integração com o BPMS Sydle One é simulada. O código tem um protocolo `SydleClient` para separar a lógica de negócio do transporte, mas a implementação existente (`MockSydleClient`) comunica-se apenas com o mock local. Os endpoints e schemas do mock são contratos didáticos, não contratos oficiais do Sydle One. O projeto não está pronto para decisões KYC/AML reais nem para produção.

## Escopo funcional atual

1. Receber `Applicant` e uma lista de `Document`, validados com Pydantic.
2. Conferir se o país de residência existe, se a idade atende ao mínimo e se os documentos são aceitos para esse país.
3. Consultar a lista sintética de sanções/PEP usando similaridade aproximada de nomes.
4. Converter a renda para USD usando cotações mock.
5. Calcular o risco e produzir uma decisão.
6. Criar/consultar processo e tarefas no Sydle mock, mantendo estado e histórico em SQLite.
7. Operar solicitações e revisões pela CLI `onboard` e `compliance`.
8. Apresentar os mesmos fluxos num frontend web, usando uma API da aplicação que reutiliza `OnboardingService`.

Os exemplos são fictícios. Não inserir dados pessoais, documentos, credenciais ou informações de clientes reais.

## Fluxo e decisões de risco

O score implementado em `app/services/risk.py` considera:

- risco do país: 10 pontos por nível (configurado entre 1 e 5);
- solicitante PEP: +20;
- similaridade com nome de sanções a partir de 80: acrescenta 25% da similaridade, arredondada;
- renda convertida >= USD 50.000: +10; >= USD 100.000: +20;
- ocupação contendo palavras-chave configuradas como arriscadas: +15;
- score limitado a 100; níveis: baixo abaixo de 30, médio de 30 a 59, alto a partir de 60.

Decisão:

- correspondência de sanções >= 95: rejeição automática;
- risco baixo sem correspondência confirmada: aprovação automática;
- nos demais casos: revisão manual.

Esses limiares e a lista de palavras-chave são regras de demonstração e não representam política regulatória ou recomendação de compliance.

## Arquitetura e responsabilidades

### Aplicação (`app/`)

- `app/domain/models.py`: modelos Pydantic de solicitante, documento, avaliação de risco e decisão.
- `app/domain/countries.py`: carrega e valida `config/countries.yaml`.
- `app/clients/sydle.py`: protocolo `SydleClient`, cliente HTTP `MockSydleClient`, autenticação, renovação de token, retries e erros de API.
- `app/clients/mock_services.py`: protocolos e clientes HTTP para screening e câmbio.
- `app/services/onboarding.py`: validação de entrada, coordenação de screening/câmbio/risco, criação do processo e aplicação de decisão automática.
- `app/services/risk.py`: score e decisão.
- `app/cli.py`: comandos Typer para submissão, consulta de estado, fila e decisão de compliance.
- `app/api/`: API da aplicação, perfis fictícios HTTP Basic, cenários e interface web Jinja2/HTMX. O frontend chama somente esta API; não chama o mock Sydle.

### Mock Sydle (`mock_sydle/`)

API FastAPI com autenticação Bearer e persistência SQLite. Simula tokens com expiração, instâncias do processo `account_onboarding`, tarefas de compliance, transições, histórico, idempotência e webhooks. O endpoint `/health` permite health check e `/docs` expõe a documentação interativa do mock.

Endpoints principais:

- `POST /auth/token`
- `POST /processes/account_onboarding/instances`
- `GET /instances/{id}`
- `GET /instances/{id}/history`
- `GET /tasks?role=compliance_analyst`
- `POST /tasks/{id}/complete`

O mock também inclui endpoints auxiliares para execução local integrada.

### Serviços auxiliares (`mock_services/`)

- `POST /screening`: busca fuzzy numa lista fictícia de PEP/sanções, com RapidFuzz.
- `POST /fx/convert`: conversão baseada em taxas estáticas; variação opcional e limitada por configuração.
- `mock_services.main:app`: aplicação FastAPI independente, usada como serviço separado no Docker Compose.

Os dados de screening e taxas ficam nos JSONs de `mock_services/data/`.

### API e frontend de demonstração (`app/api/`)

- `POST /applications` chama o `OnboardingService` existente e exige `Idempotency-Key`.
- `GET /applications/{id}` retorna estado, avaliação/fatores de risco, decisão, dados mascarados e histórico.
- `GET /compliance/tasks` retorna tarefas pendentes e sinaliza atraso após 24 horas.
- `POST /compliance/tasks/{id}/decision` registra aprovação/rejeição; somente o perfil analista pode decidir.
- `GET /countries` e `GET /currencies` abastecem os campos do formulário a partir da configuração existente.
- O frontend tem formulário com quatro cenários, página de detalhe com polling, fila de compliance e painel de falhas do mock.
- `app/api/static/` contém CSS e JavaScript; templates ficam em `app/api/templates/`. HTMX é carregado da CDN jsDelivr com versão fixada.
- Os perfis HTTP Basic são `applicant` e `analyst`, com senhas demonstrativas configuráveis por ambiente. O app de demonstração não possui gestão real de contas, sessões ou autorização por dono do processo.
- A tela mascara o identificador fiscal e mantém o aviso fixo de dados fictícios. A autenticação e senhas por HTTP não são apropriadas para produção.

### CI/CD (Fase 8)

- `.github/workflows/ci.yml` roda com Python 3.12 em pushes e pull requests, sincroniza dependências com `uv.lock`, executa Ruff, `pip-audit`, testes pytest/Playwright e sobe os três serviços pelo Docker Compose.
- A CI gera `coverage.xml`/JUnit como artefatos e guarda screenshots do Playwright quando os testes de navegador falham. Trivy verifica as três imagens locais antes de publicar.
- Após CI verde num push à `main`, o job `publish-images` publica as imagens web, Sydle mock e serviços auxiliares no GHCR com tag `sha-<commit>` e `latest`.
- `.github/workflows/deploy.yml` recebe o evento de CI concluída ou disparo manual, escolhe uma tag, chama `DEMO_DEPLOY_HOOK_URL` com JSON e executa `scripts/smoke_test.py` contra URLs/credenciais do ambiente GitHub `demo`.
- O provedor não foi escolhido. O job de deploy permanece desativado até configurar a variável `DEMO_DEPLOY_ENABLED=true`, o hook e as URLs/credenciais do ambiente `demo`. O hook precisa implantar a tag recebida para os três serviços. O rollback por tag depende do suporte do provedor.
- A proteção da branch `main` é configurada manualmente nas regras do repositório, exigindo o check **lint, tests and image scans**. O job de CI não altera configurações administrativas do GitHub.

### Configuração e dados de demonstração

- `config/countries.yaml`: países aceitos, tipos de documento, risco, moeda e idade mínima.
- `application.json`: exemplo sintético versionado para usar com a CLI.
- SQLite do mock: por padrão em `mock_sydle/data/mock_sydle.sqlite3`; no Compose, em volume nomeado persistente.

## CLI

Instalada em modo editável pelo passo de instalação, disponibiliza:

- `onboard submit --input <arquivo.json> --idempotency-key <chave>`: valida e envia uma solicitação.
- `onboard status <process-id>`: consulta estado, score e decisão.
- `compliance queue [--deadline-hours <horas>]`: lista revisões pendentes e alerta se ultrapassaram o prazo (24h por padrão).
- `compliance decide <task-id> --decision approved|rejected --reason <texto> --decided-by <identificador>`: registra decisão da tarefa pendente.

Uma tarefa concluída não pode ter sua decisão alterada. A CLI informa o estado atual sem gerar traceback. Repetir a submissão com a mesma chave e os mesmos dados é idempotente; reutilizar a chave com dados diferentes resulta em conflito.

## Executar localmente no Windows

Requisito Python: 3.12. `requirements.txt` contém dependências Python; instalar esse arquivo não instala Docker.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
```

Inicie o servidor local Sydle mock num terminal:

```powershell
python -m uvicorn mock_sydle.main:app --reload
```

Use outro terminal com o mesmo ambiente virtual para os comandos da CLI. Com a configuração padrão, Sydle e serviços auxiliares usam `http://127.0.0.1:8000`; a API interativa fica em `http://127.0.0.1:8000/docs`.

Exemplo de submissão:

```powershell
onboard submit --input .\application.json --idempotency-key minha-chave-unica
onboard status ID_DO_PROCESSO
compliance queue
compliance decide ID_DA_TAREFA --decision approved --reason "Documentos conferidos" --decided-by "analyst-001"
```

## Executar com Docker Compose

Docker Desktop com Docker Compose v2 é opcional e precisa ser instalado como ferramenta de sistema. Se `docker` não for reconhecido no PowerShell, instalar dependências Python não resolve; instale/inicie o Docker Desktop e reabra o terminal.

```powershell
docker --version
docker compose version
docker compose up --build -d
docker compose ps
```

O Compose inicia três serviços persistentes:

- `mock-sydle` em `http://localhost:8000`, com SQLite num volume Docker;
- `mock-services` em `http://localhost:8001`, para screening e câmbio.
- `web` em `http://localhost:8002`, API e interface da aplicação.

A aplicação é uma CLI, não um servidor de longa duração. Execute cada ação sob demanda em container temporário:

```powershell
docker compose run --rm app onboard submit --input /app/application.json --idempotency-key demo-docker-001
docker compose run --rm app compliance queue
```

Os containers da CLI comunicam-se com os serviços por nomes internos (`mock-sydle` e `mock-services`). `docker compose down` para os serviços sem apagar o volume; `docker compose down --volumes` também apaga permanentemente os dados persistidos do mock.

## Variáveis de ambiente

| Variável | Uso | Padrão / exemplo |
| --- | --- | --- |
| `SYDLE_BASE_URL` | URL do servidor usado pelo cliente Sydle | `http://127.0.0.1:8000` |
| `MOCK_SYDLE_CLIENT_ID` | ID de cliente aceito pelo mock | `demo-client` |
| `MOCK_SYDLE_CLIENT_SECRET` | Segredo de demonstração aceito pelo mock | `demo-secret` |
| `MOCK_SERVICES_BASE_URL` | URL independente de screening/câmbio; se omitida, usa `SYDLE_BASE_URL` | `http://127.0.0.1:8001` |
| `MOCK_SYDLE_DATABASE_PATH` | Caminho SQLite do servidor Sydle mock | `mock_sydle/data/mock_sydle.sqlite3` |
| `MOCK_SYDLE_TOKEN_TTL_SECONDS` | Validade do token emitido pelo mock | `3600` |
| `MOCK_SYDLE_FAILURE_MODE` | Falha demonstrativa: `none`, `http_500`, `latency` ou `expired_token` | `none` |
| `MOCK_SYDLE_FAILURE_LATENCY_SECONDS` | Atraso usado pelo modo `latency` | `2` |
| `MOCK_SYDLE_WEBHOOK_URLS` | URLs separadas por vírgula para eventos de mudança de estado | vazio |
| `MOCK_FX_MAX_VARIATION_PERCENT` | Limite de variação cambial mock, de 0 a 20 | `0` |

As credenciais embutidas no exemplo e no Compose não são seguras para produção.

## Testes e qualidade

O projeto usa pytest, respx, Ruff e pre-commit. A cobertura inclui modelos/configuração, regras de risco, endpoints mock, cliente Sydle, CLI e fluxo ponta a ponta via ASGI transports.

```powershell
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m pre_commit run --all-files
```

Na validação da Fase 8, passaram 87 testes com cobertura, Ruff e pre-commit; `pip-audit` não encontrou vulnerabilidades conhecidas e o Docker construiu todos os alvos de imagem. Uma advertência de depreciação do `Starlette TestClient` com httpx foi emitida pelas dependências, sem falhar os testes. A execução hospedada dos workflows depende de push ao repositório.

## Status do roadmap

As Fases 1 a 7 do `ROADMAP.md` estão implementadas, com exceção explícita do estudo/validação de contratos oficiais Sydle na Fase 1, que depende de documentação pública/fornecida. A CI e publicação de imagens da Fase 8 estão preparadas. Deploy real e proteção da branch aguardam escolha do provedor e configuração do ambiente/regras GitHub. O SSE é opcional e não foi implementado; atualização de detalhe/fila ocorre por polling.

Fora do escopo atual / futuro:

- implementação `RealSydleClient` e integração autorizada com Sydle One real;
- confirmação de compatibilidade do mock com contratos oficiais;
- autenticação real, gestão de usuários e isolamento de aplicações por usuário;
- fluxo de chargeback;
- métricas Prometheus/Grafana.

Para integrar com Sydle real, obter primeiro documentação e credenciais autorizadas, implementar um adaptador `SydleClient` compatível com os contratos oficiais, mapear os modelos internos e adicionar testes de contrato/integrados em ambiente não produtivo. Alterar apenas `SYDLE_BASE_URL` não é suficiente.

## Documentação relacionada

- `README.md`: instalação e instruções de uso resumidas.
- `ROADMAP.md`: plano e status por fase.
- `data/tutorials/`: tutoriais passo a passo das fases e setup inicial.
- `Dockerfile`, `.dockerignore`, `docker-compose.yml`: construção e execução em containers.
