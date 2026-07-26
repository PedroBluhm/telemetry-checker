# telemetry-checker

Quality gate **agnóstico a ORM** para aferir a **quantidade de queries** por escopo e caçar as
famigeradas **N+1** em projetos Python.

Intercepta na camada **DB-API 2.0 (PEP 249)** — por onde todo ORM/driver passa por baixo — com
adapters finos para **Django** (`connection.execute_wrapper`), **SQLAlchemy** (`event.listen`) e
**drivers crus**. Quando o gate reprova, emite um **relatório estruturado** (JSON / markdown /
JUnit / SARIF) apontando o ofensor com `arquivo:linha` — pronto para delegar o refactor.

- **Repo:** https://github.com/PedroBluhm/telemetry-checker
- **Quatro superfícies:** pytest · middleware (ASGI/WSGI) · CLI · harness funcional
- **Duas regras:** contagem (`max_queries`) e N+1 por *fingerprint*

---

## Sumário

- [Como funciona](#como-funciona)
- [Instalação](#instalação)
- [Parâmetros (referência completa)](#parâmetros-referência-completa)
- [Configuração](#configuração-pyprojecttoml--env)
- [Superfície 1 — pytest](#superfície-1--pytest)
- [Superfície 2 — middleware](#superfície-2--middleware-runtime)
- [Superfície 3 — harness funcional](#superfície-3--harness-funcional)
- [Superfície 4 — CLI](#superfície-4--cli)
- [Adapters (instrumentação)](#adapters-instrumentação)
- [CI (GitHub Actions)](#ci-github-actions)
- [Desenvolvimento](#desenvolvimento)

---

## Como funciona

Um núcleo grava cada `execute`/`executemany` como um `QueryEvent` (SQL, *fingerprint*
normalizado, call-site) no escopo corrente — seguro em async/threads via `contextvars`. O gate
roda duas regras configuráveis:

- **Contagem** — reprova quando o total de queries passa de `max_queries` (padrão **10**).
- **N+1** — normaliza o SQL (`SELECT … WHERE id = 42` → `select … where id = ?`) e sinaliza o
  mesmo *fingerprint* repetido ≥ `nplusone_min_repeats`.

> N+1 só se manifesta com **volume**: um banco semeado com 50 linhas faz o loop ingênuo disparar
> 50 queries. Por isso o **harness** (contra o banco de teste do projeto, semeado) é o detector
> mais forte.

---

## Instalação

Direto do GitHub:

```bash
pip install "git+https://github.com/PedroBluhm/telemetry-checker.git"
```

Ou clonando (modo editável, para desenvolver):

```bash
git clone https://github.com/PedroBluhm/telemetry-checker.git
cd telemetry-checker
pip install -e ".[sqlalchemy,django,cli]"
```

### Extras opcionais

| Extra | Instala | Quando usar |
|---|---|---|
| `[sqlalchemy]` | `sqlalchemy>=1.4` | adapter SQLAlchemy |
| `[django]` | `django>=3.2` | adapter Django |
| `[cli]` | — | comando `telemetry-checker` (sempre disponível; extra semântico) |
| `[sqlparse]` | `sqlparse>=0.4` | normalização de SQL mais robusta |
| `[dev]` | `pytest`, `sqlalchemy` | rodar a suíte de testes |

Requer **Python ≥ 3.9**.

---

## Parâmetros (referência completa)

### `GateConfig` — os parâmetros centrais do gate

`telemetry_checker.core.gate.GateConfig`

| Parâmetro | Tipo | Default | Descrição |
|---|---|---|---|
| `max_queries` | `int` | `10` | Limite de contagem. Acima disso, viola a regra **count**. |
| `nplusone_min_repeats` | `int` | `2` | Nº de repetições do **mesmo fingerprint** que dispara a regra **nplusone**. Suba para reduzir ruído em suítes com pouco dado. |
| `fail_on` | `str` | `"both"` | Quais regras valem: `"count"`, `"nplusone"` ou `"both"`. |
| `ignore` | `Sequence[str]` | `()` | Substrings do SQL normalizado (ou fingerprints exatos) a ignorar — ex.: `["django_migrations", "select 1"]`. |

```python
from telemetry_checker.core.gate import GateConfig

config = GateConfig(max_queries=10, nplusone_min_repeats=2, fail_on="both",
                    ignore=["django_migrations"])
```

### Precedência de configuração

```
overrides explícitos  >  variáveis de ambiente  >  pyproject.toml  >  defaults
```

---

## Configuração (`pyproject.toml` + env)

### `pyproject.toml`

```toml
[tool.telemetry_checker]
max_queries = 10
nplusone_min_repeats = 2
fail_on = "both"              # "count" | "nplusone" | "both"
ignore = ["django_migrations"]
```

A CLI descobre o `pyproject.toml` do diretório atual automaticamente (ou passe `--config`).

### Variáveis de ambiente

| Variável | Equivale a | Exemplo |
|---|---|---|
| `TELEMETRY_CHECKER_MAX_QUERIES` | `max_queries` | `7` |
| `TELEMETRY_CHECKER_NPLUSONE_MIN_REPEATS` | `nplusone_min_repeats` | `3` |
| `TELEMETRY_CHECKER_FAIL_ON` | `fail_on` | `count` |
| `TELEMETRY_CHECKER_IGNORE` | `ignore` (CSV) | `django_migrations,select 1` |

```python
from telemetry_checker.config import load_config
config = load_config("pyproject.toml", max_queries=5)   # override explícito vence
```

---

## Superfície 1 — pytest

> A captura exige **instrumentação ativa** (proxy DB-API, ou um adapter SQLAlchemy/Django
> instalado numa fixture do projeto — veja [Adapters](#adapters-instrumentação)).

### Marker `@pytest.mark.query_budget`

| kwarg | Default | Descrição |
|---|---|---|
| `max` | `10` | mesmo que `max_queries` |
| `nplusone` | `2` | mesmo que `nplusone_min_repeats` |
| `fail_on` | `"both"` | mesmo que `fail_on` |

```python
import pytest

@pytest.mark.query_budget(max=10, nplusone=2)
def test_lista_usuarios(client):
    client.get("/users")          # reprova o teste se estourar o orçamento
```

### Fixture `assert_max_queries`

Mede um **bloco específico**. Assinatura: `assert_max_queries(max_queries=10,
nplusone_min_repeats=2, fail_on="both")`.

```python
def test_bloco(assert_max_queries, session):
    with assert_max_queries(3):
        service.carregar_dashboard(session)
```

O plugin registra-se sozinho (entry-point `pytest11`) ao instalar o pacote.

---

## Superfície 2 — middleware (runtime)

Parâmetros comuns a `ASGIQueryCounter` e `WSGIQueryCounter`:

| Parâmetro | Tipo | Default | Descrição |
|---|---|---|---|
| `app` | — | — | a app ASGI/WSGI que está sendo envolvida |
| `config` | `GateConfig` | `GateConfig()` | limites do gate |
| `mode` | `str` | `"warn"` | `"warn"` loga; `"raise"` levanta `QueryBudgetExceeded` |
| `header` | `str` | `"X-Query-Count"` | header com a contagem de queries do request |

```python
# ASGI (FastAPI / Starlette)
from telemetry_checker.middleware.asgi import ASGIQueryCounter
from telemetry_checker.core.gate import GateConfig

app.add_middleware(ASGIQueryCounter, config=GateConfig(max_queries=15), mode="warn")
```

```python
# WSGI (Flask / Django)
from telemetry_checker.middleware.wsgi import WSGIQueryCounter
app.wsgi_app = WSGIQueryCounter(app.wsgi_app, mode="warn")
```

Toda resposta ganha `X-Query-Count`; em `mode="raise"`, um request acima do orçamento levanta
`telemetry_checker.middleware.QueryBudgetExceeded`.

---

## Superfície 3 — harness funcional

O detector mais forte: roda cenários contra o **banco de teste do projeto**, semeado.

### `DatabaseProvider` (você implementa)

| Método | Retorno | Descrição |
|---|---|---|
| `setup()` | handle | Provisiona e **semeia** o banco; devolve o handle que os cenários usam. |
| `adapter(handle)` | `Adapter` | Adapter que instrumenta o handle. Padrão: `NoOpAdapter` (para proxy DB-API, que já grava). |
| `teardown(handle)` | `None` | Limpa o banco/conexão ao fim do cenário. |

### `Scenario` e `http_scenario`

| Param | Default | Descrição |
|---|---|---|
| `name` | — | nome do cenário (aparece no relatório) |
| `exercise` | — | `Callable[[handle], Any]` que exercita o código |
| `budget` | `None` | `GateConfig` próprio (override do global) |

`http_scenario(name, client, method, path, budget=None)` cria um `Scenario` que chama
`client.request(method, path)`.

### `run_harness(scenarios, provider, config=None) -> HarnessReport`

```python
from telemetry_checker.harness import DatabaseProvider, Scenario, run_harness
from telemetry_checker.adapters.dbapi import instrument_connection
from telemetry_checker.core.gate import GateConfig
import sqlite3

class MeuProvider(DatabaseProvider):
    def setup(self):
        conn = instrument_connection(sqlite3.connect(":memory:"))
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
        conn.executemany("INSERT INTO users (id) VALUES (?)", [(i,) for i in range(1, 51)])
        return conn
    def teardown(self, handle):
        handle.close()

def lista_naive(conn):
    ids = [r[0] for r in conn.execute("SELECT id FROM users").fetchall()]
    for uid in ids:                                     # N+1
        conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

report = run_harness([Scenario("lista-usuarios", lista_naive)],
                     MeuProvider(), GateConfig(max_queries=10))
assert report.passed is False
```

Exemplo completo (SQLAlchemy/Django/proxy): [examples/scenarios.py](examples/scenarios.py).

---

## Superfície 4 — CLI

Instalada como `telemetry-checker` (console script).

### `telemetry-checker run`

| Flag | Obrigatório | Default | Descrição |
|---|---|---|---|
| `--scenarios MOD:ATTR` | ✅ | — | módulo:atributo que devolve `(scenarios, provider)` (ou um callable que retorna isso) |
| `--format` | | `text` | `text` · `json` · `markdown` · `junit` · `sarif` |
| `--out FILE` | | stdout | arquivo de saída |
| `--config FILE` | | `./pyproject.toml` | pyproject com `[tool.telemetry_checker]` |
| `--max-queries N` | | — | override de `max_queries` |
| `--nplusone-min-repeats N` | | — | override de `nplusone_min_repeats` |
| `--fail-on` | | — | `count` · `nplusone` · `both` |

Retorna **exit code ≠ 0** quando o gate reprova → serve de gate de pipeline.

```bash
telemetry-checker run \
  --scenarios meu_pacote.cenarios:spec \
  --format sarif --out telemetry.sarif \
  --max-queries 10
```

O `--scenarios` aponta para um callable que retorna `(scenarios, provider)`:

```python
# meu_pacote/cenarios.py
def spec():
    return [Scenario("lista-usuarios", lista_naive)], MeuProvider()
```

### `telemetry-checker report`

Re-renderiza um finding JSON salvo em outro formato.

| Argumento/flag | Default | Descrição |
|---|---|---|
| `file` (posicional) | — | caminho do JSON gerado pelo `run --format json` |
| `--format` | `markdown` | `text` · `json` · `markdown` · `junit` · `sarif` |
| `--out FILE` | stdout | arquivo de saída |

```bash
telemetry-checker report telemetry.json --format markdown
```

---

## Adapters (instrumentação)

| Adapter | Construtor / função | Params |
|---|---|---|
| **DB-API** (universal) | `instrument_connection(conn, project_root=None)` | envolve a conexão; retorna um proxy que grava |
| **SQLAlchemy** | `SQLAlchemyAdapter(engine, project_root=None)` | `.instrument()` / `.uninstrument()` ou `with` |
| **Django** | `DjangoAdapter(project_root=None, using=None)` | `using`: alias da conexão (ou todas) |

`project_root` filtra o call-site para apontar só o **seu** código (por padrão, ignora
`site-packages`, a stdlib e o próprio `telemetry_checker`).

```python
# SQLAlchemy — instale numa fixture de sessão
from telemetry_checker.adapters.sqlalchemy import SQLAlchemyAdapter
adapter = SQLAlchemyAdapter(engine); adapter.instrument()
# ... ; adapter.uninstrument()
```

```python
# Django — no conftest.py
from telemetry_checker.adapters.django import DjangoAdapter
DjangoAdapter().instrument()
```

```python
# Driver cru (psycopg, mysqlclient, sqlite3, ...)
from telemetry_checker.adapters.dbapi import instrument_connection
conn = instrument_connection(psycopg.connect(DSN))    # use este handle no código
```

---

## CI (GitHub Actions)

Receitas prontas em [ci/github/](ci/github/) — copie para `.github/workflows/` e aponte
`--scenarios` para o seu módulo.

| Workflow | Gatilho | Papel | Parâmetros importantes |
|---|---|---|---|
| [`telemetry-pr.yml`](ci/github/telemetry-pr.yml) | `pull_request` | **pre-merge** | `permissions: security-events: write` (para publicar SARIF); `env: PYTHONPATH: .` |
| [`telemetry-predeploy.yml`](ci/github/telemetry-predeploy.yml) | `push` em `main` | **pre-deploy** | mesmo gate; bloqueia o deploy se reprovar |

O gate gera **SARIF** (annotations inline no diff do PR, apontando `arquivo:linha`) e **JUnit**;
o **exit code ≠ 0** reprova o job e bloqueia o merge/deploy.

```yaml
# trecho do telemetry-pr.yml
- name: Quality gate de queries → SARIF
  env:
    PYTHONPATH: .
  run: telemetry-checker run --scenarios examples.scenarios:spec --format sarif --out telemetry.sarif

- name: Publicar SARIF (annotations inline)
  if: always()
  uses: github/codeql-action/upload-sarif@v3
  with:
    sarif_file: telemetry.sarif
```

---

## Desenvolvimento

```bash
pip install -e ".[dev]"
pytest
```

Todo o código é coberto por testes (TDD). A suíte usa `sqlite3` da stdlib para exercitar o
núcleo, o proxy DB-API e o harness de ponta a ponta, sem infraestrutura externa.

## Licença

MIT.
