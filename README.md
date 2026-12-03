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

## Requisitos

- Python 3.12

## Instalação com pip (recomendado)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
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
config/
tests/
```

## Tutorial

Consulte o [tutorial de instalação e primeiros passos](data/tutorials/tutorial-inicial.html) para configurar o ambiente, explorar os modelos e executar as verificações.
