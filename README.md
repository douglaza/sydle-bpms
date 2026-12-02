# Onboarding KYC/AML

Miniprojeto em Python para simular o onboarding de clientes com integração substituível ao Sydle One.

## Fase 1 concluída

- Projeto compatível com `pip` e `uv`
- Python 3.12
- Pydantic para os modelos de domínio
- Configuração de países em YAML
- Ruff, pytest e pre-commit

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
