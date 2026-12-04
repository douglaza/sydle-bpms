# Onboarding KYC/AML

[![CI](https://github.com/douglaza/sydle-bpms/actions/workflows/ci.yml/badge.svg)](https://github.com/douglaza/sydle-bpms/actions/workflows/ci.yml)

Miniprojeto em Python para simular o onboarding de clientes com integração substituível ao Sydle One.

Consulte o [índice principal dos tutoriais](data/tutorials/index.html) para acessar os guias de todas as etapas.

Para uma visão detalhada da arquitetura, fluxo de risco, configuração e estado do roadmap, consulte [CONTEXT.md](CONTEXT.md).

## Fase 1 concluída

- Projeto compatível com `pip` e `uv`
- Python 3.12
- Pydantic para os modelos de domínio
- Configuração de países em YAML
- Ruff, pytest e pre-commit

## Fase 2 — Mock do Sydle One

O mock FastAPI simula a criação e consulta de processos, a fila de compliance e as decisões do analista. Processos, tarefas, tokens e histórico ficam persistidos em SQLite. Os contratos são demonstrativos e não representam uma especificação oficial do Sydle One.

Inicie o servidor localmente:

```powershell
python -m uvicorn mock_sydle.main:app --reload
```

Abra a documentação interativa em [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). O tutorial da [Fase 2](data/tutorials/tutorial-fase-2.html) apresenta o fluxo completo de chamadas, configurações de falha e webhooks.

## Fase 3 — Serviços auxiliares mockados

O mesmo servidor expõe `POST /screening` para busca aproximada em uma lista fictícia de sanções/PEP e `POST /fx/convert` para conversão com cotações estáticas. A variação cambial é opcional, fica desligada por padrão e pode ser limitada com `MOCK_FX_MAX_VARIATION_PERCENT`. Os serviços são exemplos locais, sem dados financeiros ou listas reais.

Consulte `/docs` para os schemas e o [tutorial didático da Fase 3](data/tutorials/tutorial-fase-3.html) para exemplos passo a passo no PowerShell e no Swagger UI.

## Fase 4 — Regras e integração

`OnboardingService` coordena validação do país/documento, screening, conversão para USD, score de risco e decisões. A interface `SydleClient` desacopla o serviço da implementação HTTP `MockSydleClient`, que renova tokens e repete falhas transitórias com espera exponencial. O `Idempotency-Key` evita processos duplicados; avaliação e decisão ficam junto ao processo e as transições são auditadas no histórico SQLite. Os logs mascaram o nome e não registram identificadores fiscais.

Consulte o [tutorial passo a passo da Fase 4](data/tutorials/tutorial-fase-4.html) para executar o fluxo integrado.

## Fase 5 — CLI e fila de compliance

A CLI permite iniciar solicitações a partir de JSON, consultar o estado de processos, listar tarefas pendentes e registrar decisões do analista. A fila destaca revisões que ultrapassaram o prazo padrão de 24 horas; use `--deadline-hours` para ajustar o limite.

Instale o projeto em modo editável para disponibilizar os comandos `onboard` e `compliance` no ambiente virtual:

```powershell
python -m pip install -e .
```

O arquivo de dados fictícios [application.json](application.json) já vem no repositório e pode ser passado com `--input`; não é necessário criá-lo manualmente. Consulte os comandos com `onboard --help` e `compliance --help`. O [tutorial didático da Fase 5](data/tutorials/tutorial-fase-5.html) ensina a submeter um processo, localizar a tarefa e concluir a revisão.

## Fase 6 — Testes, Docker Compose e integração real

As regras de risco têm testes unitários, os clientes HTTP têm testes de integração com `respx` e o fluxo de onboarding é exercitado contra os mocks Sydle e auxiliares. Execute os testes e as verificações locais com os comandos da seção abaixo.

### Executar com Docker Compose

Docker Desktop é um pré-requisito opcional do sistema — não é uma dependência Python e não deve ser instalado com `pip`. No Windows, instale o [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/), abra o aplicativo e aguarde o mecanismo Docker iniciar. Depois, feche e reabra o terminal do VS Code e confirme que o CLI e o Compose v2 estão disponíveis:

```powershell
docker --version
docker compose version
```

Se o PowerShell disser que `docker` não é reconhecido, o Docker Desktop/CLI ainda não foi instalado corretamente ou o terminal não recarregou o `PATH`. Instalar pacotes de `requirements.txt` não corrige esse erro. Quando os dois comandos acima funcionarem, suba os serviços mock e a interface a partir da raiz do projeto:

```powershell
docker compose up --build -d
docker compose ps
```

A interface/API da aplicação fica em `http://localhost:8002`, o mock Sydle em `http://localhost:8000` e o serviço de screening/câmbio em `http://localhost:8001`. A CLI é executada sob demanda; cada comando cria um container temporário e usa os dois serviços pela rede interna do Compose:

```powershell
docker compose run --rm app onboard submit --input /app/application.json --idempotency-key demo-docker-001
docker compose run --rm app compliance queue
```

Para consultar ou decidir um processo, substitua os IDs pelos valores impressos nos comandos anteriores:

```powershell
docker compose run --rm app onboard status ID_DO_PROCESSO
docker compose run --rm app compliance decide ID_DA_TAREFA --decision approved --reason "Documentos conferidos" --decided-by "analyst-001"
```

O frontend usa perfis HTTP Basic demonstrativos: `applicant` / `applicant-demo` e `analyst` / `analyst-demo`. Em desenvolvimento local, inicie o mock no Terminal 1:

```powershell
python -m uvicorn mock_sydle.main:app --reload
```

Em outro terminal, o Terminal 2, suba a API web:

```powershell
python -m uvicorn app.api.main:app --reload --port 8002
```

O mock local serve também screening e câmbio, então a API pode usar `http://127.0.0.1:8000` para ambos. O banco SQLite do mock Sydle é mantido no volume `mock_sydle_data`. `docker compose down` encerra os serviços sem apagar esse volume. Os dados e credenciais do Compose são apenas para demonstração; não os use em produção.

### Preparar a troca pelo Sydle real

O projeto oferece o protocolo `SydleClient` e usa `MockSydleClient` como implementação demonstrativa. **Alterar apenas `SYDLE_BASE_URL` não conecta ao Sydle real**: autenticação, endpoints, payloads, estados e respostas do mock são contratos fictícios, não uma especificação oficial.

Antes de implementar a integração real:

1. Obtenha com a equipe responsável a documentação e as credenciais de uma API Sydle autorizada para o ambiente desejado. Confirme autenticação, criação e consulta de processos, tarefas, idempotência, limites, erros e webhooks.
2. Crie um adaptador `RealSydleClient` que implemente o protocolo `SydleClient`, converta os contratos oficiais para os modelos internos e não dependa dos schemas do mock onde eles divergirem.
3. Injete essa implementação no ponto de composição da CLI (`_new_sydle_client` em `app/cli.py`). Mantenha os clientes de screening/câmbio separados; substitua-os também se os serviços auxiliares reais forem adotados.
4. Configure URL e segredos por variáveis de ambiente/gerenciador de segredos, com credenciais de menor privilégio. Não coloque tokens, segredos ou dados pessoais no código ou nos arquivos de exemplo.
5. Adicione testes de contrato com respostas sanitizadas e testes de integração autorizados em ambiente não produtivo antes de habilitar a implementação.

O cliente Sydle real não faz parte deste repositório porque os contratos oficiais e as credenciais do ambiente não foram fornecidos. O [tutorial didático da Fase 6](data/tutorials/tutorial-fase-6.html) detalha os testes, o Compose e o caminho de integração.

## Fase 7 — Interface de demonstração

A aplicação web em FastAPI/Jinja2/HTMX é uma camada de apresentação: o navegador conversa apenas com a API da aplicação, e a API reutiliza o mesmo `OnboardingService` da CLI. Inicie os mocks e o frontend com `docker compose up --build -d` e abra `http://localhost:8002`. O navegador solicita credenciais de demonstração: solicitante `applicant` / `applicant-demo`, analista `analyst` / `analyst-demo`. O perfil de analista acessa a fila e os controles de falha do mock; o perfil de solicitante submete casos.

A interface oferece quatro cenários, detalhe do processo com fatores do score e histórico, fila com alerta após 24 horas, decisão de compliance e atualização periódica. O identificador fiscal é mascarado nas respostas exibidas. Os perfis e senhas são apenas para demonstração; Basic Auth sobre HTTP não é apropriado para produção. Consulte o [tutorial da Fase 7](data/tutorials/tutorial-fase-7.html).

## Fase 8 — CI/CD com GitHub Actions

O workflow [ci.yml](.github/workflows/ci.yml) roda em push e pull request usando Python 3.12 e dependências travadas por `uv.lock`. Ele executa Ruff, auditoria de dependências, sobe os serviços com Docker Compose, valida imagens com Trivy, roda a suíte pytest/Playwright e publica relatórios de cobertura e capturas de falha como artefatos. Após CI verde na `main`, as imagens web, Sydle mock e serviços auxiliares são publicadas no GHCR com tag `sha-<commit>` e `latest`.

O [deploy.yml](.github/workflows/deploy.yml) contém o fluxo de deploy automático/manual e smoke test, mas fica inativo até escolher um provedor e configurar o ambiente `demo` no GitHub. O hook configurado deve aceitar o JSON com a tag da imagem e implantar os serviços correspondentes. A proteção da branch `main` também precisa ser ativada manualmente nas configurações do repositório, exigindo o check **lint, tests and image scans**. Consulte o [tutorial didático de CI/CD](data/tutorials/tutorial-fase-8.html) para configurar Actions, GHCR, ambiente e segredos sem gravá-los no código.

## Requisitos

- Python 3.12
- `requirements.txt` lista as dependências Python instaladas via `pip`.
- Docker Desktop com Docker Compose v2 é opcional e necessário somente para os comandos de container; instale-o separadamente seguindo as instruções acima.
- A aplicação web e os testes de ponta a ponta Playwright usam Jinja2 e Playwright, incluídos nas dependências do projeto. `pip-audit` e `pytest-cov` apoiam as verificações de CI.

## Instalação com pip (recomendado)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
```

Se o comando `py -3.12` não estiver disponível, instale o Python 3.12 e crie o ambiente com `python -m venv .venv`.

O projeto também pode ser instalado com [uv](https://docs.astral.sh/uv/):

```powershell
python -m uv sync --group dev
```

## Executar testes

```powershell
python -m playwright install chromium
python -m pytest
```

O comando Playwright é necessário somente na primeira execução dos testes de navegador, ou quando for atualizar o navegador instalado.

## Executar verificações

```powershell
python -m ruff check .
python -m ruff format --check .
python -m pre_commit run --all-files
```

## Estrutura inicial

```text
app/
  domain/
    models.py
    countries.py
  clients/
    sydle.py
    mock_services.py
  services/
    onboarding.py
    risk.py
mock_services/
mock_sydle/
config/
data/tutorials/
tests/
```

## Tutorial

Consulte o [tutorial de instalação e primeiros passos](data/tutorials/tutorial-inicial.html) para configurar o ambiente, explorar os modelos e executar as verificações.
