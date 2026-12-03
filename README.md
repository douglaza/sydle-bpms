# Onboarding KYC/AML

Miniprojeto em Python para simular o onboarding de clientes com integração substituível ao Sydle One.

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

## Requisitos

- Python 3.12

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
python -m pytest
```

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
