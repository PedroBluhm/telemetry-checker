# telemetry-checker proxy mode: design

**Date:** 2026-12-08 · **Status:** approved by the owner on 2026-12-09 · **Repo:** `D:\Dev\telemetry-checker`
(github.com/PedroBluhm/telemetry-checker)

---

## 1. Intent

Today telemetry-checker finds N+1 queries and query-count overruns **in-process, for Python only**.
It wraps DB-API connections (or hooks Django and SQLAlchemy), opens a recording scope around a
test, a request or a harness scenario, and captures the Python stack for each query's `file:line`.

The owner wants a second mode. telemetry-checker runs **in a container, between an app and a
throwaway database, as a wire-protocol proxy**. Because it only reads the database protocol, it
works for apps in **any language**. It is still **built in Python**.

**Why now:** Codemate (`D:\Dev\codemate`, design §6.6) delegates its Phase 5 (N+1) to
telemetry-checker. Codemate reviews TypeScript and Python. Without this mode, anything that isn't
Python gets only static guesses ("suspected, not measured").

**Reference app:** `D:\Dev\pallet-control-backend-spring`, chosen by the owner. Every design
choice below was checked against it. Facts about it that shape the design:

- Java 21, Spring Boot 3.2, Spring Data JPA (Hibernate 6), the pgJDBC driver, **PostgreSQL 16**.
- **8 services share one Postgres** and call each other over gRPC and HTTP. A BFF (`bff-service`,
  port 8180) is the gateway.
- `compose-local.yml` starts the whole stack with Flyway migrations and test seeds
  (`db/seed/test`) on the `local` profile. That profile turns authentication off. The tenant comes
  from an `X-Tenant-ID` header.
- Its test suite runs **almost no real queries**: Mockito unit tests, `@WebMvcTest` controller
  tests, and 8 `ApplicationContextSmokeTest` classes whose only test is an empty `contextLoads()`.
  This is why the app is driven over HTTP, not through its tests (§4.1).
- Its N+1 risk is real and partly **cross-service**. Code comments in `MovimentacaoQueryService`,
  `PlantaNomeLookup` and `EstoqueServiceImpl` describe prefetching to avoid per-item gRPC calls.
  Because all services share one database, a per-item gRPC call shows up on the wire as the same
  query repeated by the called service.
- `perf/baseline.js` (k6) lists its three hot endpoints:
  `/api/v1/movimentacoes?page=0&size=50`, `/api/v1/conferencias` and
  `/api/v1/estoque/embarcador/saldos-agregados`.

---

## 2. Goals, non-goals, anti-goals

### Goals

- Measure N+1 and query count **per HTTP request** for an app in any language that talks to
  **PostgreSQL**, by sitting on the database wire.
- Measure a request **across every service** that shares the database, so cross-service N+1 is
  visible.
- Give findings a **real `file:line`** when the app runs on the JVM, or on Node with the `pg`
  driver, through optional in-app taggers that need no change to the app's source, build files or
  images.
- Keep **today's JSON report** readable by Codemate unchanged, and extend it only additively.
- Run on the owner's **Windows + Docker Desktop** machine and on Linux, with everything in
  containers.
- Reuse the existing core unchanged: `QueryEvent`, `core/fingerprint.py`, `core/gate.py`, and the
  renderers in `reporting/`.

### Non-goals (v1)

- **MySQL.** The protocol layer is designed to take a second protocol later (§6.1). No owner
  project uses MySQL today.
- **Driving the app through its own test suite.** It was the owner's first pick, then set aside
  for this reference app (§4.1). The proxy's scope API (§6.2) is what a future test-runner hook
  would call, so the door stays open.
- **TLS** between the app and the proxy.
- **Load or concurrency testing.** Requests go one at a time. k6 covers load.
- **Generating the request list** from OpenAPI. pallet-control publishes none (springdoc is not
  in any `pom.xml`).
- **Login flows.** v1 supports static headers with environment-variable interpolation only.
- **Pointing at the caller of a cross-service N+1.** The call-site is where the SQL ran, which
  for cross-service N+1 is the called service (§6.5).
- **Taggers beyond the JVM and Node's `pg` driver**, such as postgres.js, Prisma's default engine,
  Go or .NET. Those apps are still measured, with empty call-sites.
- Changes to the in-process surfaces (pytest, middleware, harness, CLI `run`).

### Anti-goals (failure even if it technically works)

- **The proxy changing or dropping the app's traffic.** Bytes are always forwarded unchanged. If
  the proxy can't parse a connection's messages, it stops parsing that connection, keeps
  forwarding, and counts it as unparsed in the report.
- **A run that measured nothing, or only part of the traffic, reporting "passed".** Any of these
  makes the run invalid (exit 2), and no report is written where Codemate would read one (§6.3):
  - no query seen in any request;
  - a connection the proxy couldn't parse;
  - an expected service that never connected through the proxy.

  pallet-control's test suite showed how easily a run can measure nothing.
- **Breaking the existing JSON contract** for Codemate, `telemetry-checker report`, or SARIF.
- **Requiring changes to the app's source, build files or images.** Everything is wired from a
  compose override file and environment variables.
- **Touching a database that isn't throwaway**, such as the developer's local volume.

---

## 3. Constraints

- **Codemate's contract** (`codemate` design §6.6). Codemate runs a `command` from `codemate.toml`
  and then reads `report`: telemetry-checker's JSON, `scenarios[] → violations[]` with `type`,
  `count`, `fingerprint`, `sample_sql` and `callsites` (`reporting/finding.py`). Codemate exits 0
  regardless of what it finds, so it must not treat telemetry-checker's exit 1 (gate failed) as a
  tool failure.
- **`callsites` are strings** in the form `"<path>:<line> in <function>"` (the `Frame.__str__` format).
  `reporting/sarif.py` parses that form, and so does Codemate.
- **The package has no required dependencies** (`dependencies = []`, Python ≥ 3.9). Proxy mode
  must keep that: the proxy and runner use the standard library, and anything extra goes in a new
  `[proxy]` extra. The container image uses Python 3.12. The request file is TOML, so on a host
  below 3.11 the runner needs `tomli`.
- **pallet-control's compose specifics:**
  - The datasource URL comes from `.env` through `env_file`.
  - Each service already sets `JAVA_TOOL_OPTIONS` for the debugger (jdwp).
  - Postgres keeps its data in the named volume `postgres_data`.
  - Containers have fixed `container_name`s, so the dev stack and a measurement run can't run at
    the same time unless the override resets those names.
- **pgJDBC uses server-side prepared statements** once a statement has run 5 times
  (`prepareThreshold=5`). An N+1 loop is exactly that, so the proxy must follow named prepared
  statements, not only plain query text.
- **Without TLS, SCRAM authentication passes through a byte-forwarding proxy unchanged.** The
  channel-binding variant, SCRAM-SHA-256-PLUS, only exists over TLS, so Postgres won't offer it.
- **node-postgres's specifics** shape the Node tagger (§6.5):
  - `Pool.query` reaches the client's `query` through a callback, after the pool hands over a
    connection. By then the app's frames are gone from the stack.
  - Node keeps only 10 stack frames by default (`Error.stackTraceLimit`), and ORM layers can use
    all of them.
  - It rejects a named prepared statement whose text changes between executions.

---

## 4. Approaches considered

Three decisions shaped the design. Each records the options and who chose.

### 4.1 How the app is exercised

| | Option | Trade-offs |
|---|---|---|
| | The app's own test suite, pointed at the proxy | Nothing to write. But fixtures make few rows, setup inserts land in the measured scope, and a runner hook is needed to mark test boundaries. **On pallet-control it measures almost nothing**: its tests use mocks or start an empty context. |
| **✓** | **HTTP requests** to the running stack, one at a time | Real flows through every service, and one request is a natural scope. Catches cross-service N+1. Cost: someone writes the request list, and the seed data needs enough rows. |

The owner first picked the test suite. After the pallet-control finding, the owner **switched to
HTTP requests**.

### 4.2 How the queries are observed

| | Option | Trade-offs |
|---|---|---|
| **✓** | **Wire proxy** | Works in front of any Postgres. Cost: we implement the protocol reading (TLS refusal, prepared statements, pipelining, COPY, cancel), a bug could break the app's traffic, and MySQL is a second implementation. |
| | The throwaway database's own statement log (`log_statement=all` with JSON logs) | No protocol code, and nothing sits in the traffic path. Cost: only works on a database telemetry-checker configures, and it sits beside the app rather than between. |
| | `pg_stat_statements` reset and read per request | Least code. Drops per-call comments, so no call-sites. Ruled out. |

I recommended the statement log. The owner **chose the wire proxy**. The anti-goal on traffic
(§2) and the parse-failure rule (§6.1) exist because of that choice's main risk.

### 4.3 How a scope is drawn

In HTTP mode, the runner draws scopes itself. It sends one request at a time and tells the proxy
when each one starts and ends (§6.2). The app needs no cooperation.

For the deferred test-suite mode, the owner picked **a small hook per test runner** that calls the
same scope API, with tests run one at a time. The alternatives were splitting by test file (no
hook, many false N+1s) and splitting by per-test transaction (doesn't fit apps that isolate tests
by schema). In HTTP mode, that hook's other job carries over: tagging each query with its
`file:line` (§6.5).

---

## 5. Architecture

```
 telemetry.compose.yml  (override file in the app's repo; layered on the app's own compose file)

  ┌────────────┐  HTTP, one request at a time   ┌──────────────────────── app stack ─────────────┐
  │  checker   │ ─────────────────────────────► │ bff ─gRPC/HTTP─► cadastro, movimentacao, ...  │
  │ (runner)   │                                │   each service: optional tagger (JVM/Node)    │
  └─────┬──────┘                                └───────────────┬────────────────────────────────┘
        │ control API (HTTP :7070)                              │ Postgres wire (SQL + /*tc_…*/ tags)
        │ open/close scope, fetch events                        ▼
        │                                        ┌──────────────────────────┐   wire   ┌───────────┐
        └──────────────────────────────────────► │ tc-proxy  (:5432, :7070) │ ───────► │ postgres  │
                                                 │ forwards bytes unchanged │          │ throwaway │
                                                 │ reads SQL, records events│          │ (tmpfs)   │
                                                 └──────────────────────────┘          └───────────┘
        writes /out/telemetry.json  ──►  <app>/.codemate/telemetry.json  ──►  Codemate Phase 5
```

The same image provides both roles: `telemetry-checker proxy` is a long-running service, and
`telemetry-checker http` is a one-shot runner. The proxy has to be up **before** the app's
services start, because they connect at boot (migrations, connection pools). That's why it can't
be part of the one-shot runner.

The proxy stays simple: it records events and assigns each to the open scope. The runner owns
everything else: health checks, seeding, baseline, requests, gate and report.

---

## 6. Components

### 6.1 Proxy (`telemetry-checker proxy`)

```
telemetry-checker proxy --listen 0.0.0.0:5432 --upstream postgres:5432 --control 0.0.0.0:7070
```

- An asyncio TCP server. For each client connection it opens one upstream connection and pumps
  bytes both ways **unchanged**. It parses a copy of the client-to-server stream only. The
  server-to-client stream is forwarded without parsing.
- **Connection start:**
  - `SSLRequest` and `GSSENCRequest`: the proxy answers `N` itself and doesn't forward them.
    pgJDBC's default `sslmode=prefer` then continues in plain text.
  - `CancelRequest`: forwarded as-is on its own upstream connection.
  - `StartupMessage`: forwarded. The proxy records `user`, `database` and `application_name`
    for that connection.
- **Messages read** (Postgres v3 protocol, frontend):

| Message | What the proxy does |
|---|---|
| `Q` Query | One event per query string. Splitting multi-statement strings is the builder's call. `DISCARD ALL` and `DEALLOCATE` clear the connection's statement map. |
| `P` Parse | Stores statement name → SQL (the unnamed statement included) for the connection. |
| `B` Bind | Stores portal → statement name. |
| `E` Execute | Looks up portal → statement → SQL, and records an event. |
| `C` Close | Drops the named statement or portal. |
| `S` Sync | Ends a pipeline (see batching below). |
| `d`/`c`/`f` COPY, `X` Terminate, others | Forwarded and otherwise ignored. |

- **Batching (my call):** if the same statement is executed several times between two `Sync`s,
  that is one batched round trip (JDBC `executeBatch`). It counts as **one** event with
  `batch_size = n`, so the N+1 rule doesn't flag batched writes.
- **Each event** is a `QueryEvent` (SQL, fingerprint, timestamp at receipt) plus connection id,
  `service` and the parsed tags (§6.5).
- **Parse failure:** if a message can't be decoded, parsing stops for that connection and the
  connection keeps forwarding. It's counted in `stats.unparsed_connections`. Bytes are never
  touched. A pooled connection lives for the whole run, so one parse failure would hide that
  connection's queries from every later request. Any unparsed connection therefore makes the run
  invalid (§6.3).
- **Service identity:** a connection's `service` is the `tc_service` tag when present. Otherwise
  it's the startup `application_name`, which the override sets per service: pgJDBC's
  `ApplicationName` URL parameter, or `PGAPPNAME` for node-postgres (§6.7). This works without
  the taggers.
- **Protocol seam:** message decoding sits behind one interface ("protocol reader": bytes in,
  events out), so a MySQL reader can be added later without touching scopes or reporting.

### 6.2 Scopes and the control API

A small HTTP JSON API on the proxy, built on the standard library:

| Call | Effect |
|---|---|
| `GET /health` | 200 once the proxy is listening. Used by compose healthchecks. |
| `POST /scope/open {"name": …}` | Starts a scope. Only one can be open at a time; opening a second returns 409. |
| `POST /scope/close` | Ends the open scope and returns its events as JSON. |
| `GET /stats` | Connection count, unscoped event count, unparsed connections. |

- An event belongs to the scope that is open **when the proxy receives it**. Events with no open
  scope are unscoped: boot traffic, migrations, seeds. They are counted and otherwise discarded.
- The proxy never evaluates the gate. Scopes return raw events to the runner.
- A future test-runner hook (the deferred mode, §4.3) calls the same `open` and `close`.

### 6.3 Runner (`telemetry-checker http`) and the request file

```
telemetry-checker http --scenarios /src/telemetry.toml --proxy http://tc-proxy:7070 \
                       --format json --out /out/telemetry.json
```

`--format` and `--out` behave as in `telemetry-checker run`. Gate settings come from the request
file's `[gate]` table, then environment variables, then CLI overrides, with the same precedence as
today (`config.py`).

**Request file** (`telemetry.toml` in the app's repo, written by the app's owner):

```toml
[run]
base_url    = "http://bff:8180"
health      = "/actuator/health"      # polled until 200 before anything else runs
health_timeout_s = 300
seed        = ["telemetry/seed.sql"]  # optional; see §6.4
seed_dsn    = "${TC_SEED_DSN}"        # direct to the real DB, not through the proxy
baseline_s  = 10                      # idle window used to learn background queries
settle_ms   = 250                     # wait after each response before closing its scope
source_root = "/src"                  # the app's repo, mounted read-only (§6.5)
expect_services = ["bff", "cadastro-service", "movimentacao-service", "conferencia-service",
                   "estoque-service", "ordem-servico-service", "pmm-service", "onsite-service"]
                                      # optional; each must connect through the proxy, or exit 2

[gate]                                # same keys as [tool.telemetry_checker]
max_queries = 10
nplusone_min_repeats = 2
fail_on = "both"
ignore = []

[defaults]
headers = { "X-Tenant-ID" = "1" }

[[request]]
name   = "movimentacoes-list"
method = "GET"
path   = "/api/v1/movimentacoes?page=0&size=50"
# optional: headers, body (string) or json (table), expect_status (default: any 2xx),
#           max_queries, nplusone_min_repeats, fail_on

[[request]]
name = "conferencias-list"
path = "/api/v1/conferencias"         # method defaults to GET
```

`${VAR}` in header values, paths, bodies and `seed_dsn` is replaced from the environment.

**Run sequence:**

1. **Delete any existing file at `--out`**, so a stale report from an earlier run can never be
   read as this run's. Load the request file and the gate config. Wait for `GET /health` on the
   proxy, then for `[run].health` on the app.
2. Run the seed files, if any (§6.4).
3. **Baseline:** open a scope named `__baseline__`, wait `baseline_s` with no requests, then
   close it. The fingerprints seen there are **background**: scheduled jobs, ShedLock polling,
   pool keep-alives. They are listed in the report and left out of every request's evaluation.
4. For each request in file order: open a scope, send the request, read the full response, wait
   `settle_ms`, close the scope. Drop background fingerprints and the built-in noise list (below),
   then evaluate the gate with the request's own overrides.
5. **Validity check** (from the proxy's `GET /stats` and the scopes). The run is **invalid** if:
   - no events were seen across all requests ("no queries observed: are the services pointed at
     the proxy?");
   - any connection went unparsed;
   - a service in `[run].expect_services` never connected through the proxy;
   - every request failed.
6. **Exit and output:**

| Exit | When | Output |
|---|---|---|
| **0** | Valid run, every request passed. | Report at `--out`. |
| **1** | Valid run; the gate failed or some request failed. | Report at `--out`. |
| **2** | Invalid run (step 5), or telemetry-checker's own error before the first request: bad config, proxy unreachable, app health timeout. | **No report at `--out`.** The reason goes to stderr and to `<out>.error.json` (top-level `"passed": false`, the reason, and whatever was measured). |

   An invalid run leaves no report where Codemate reads, so Codemate sees "phase failed" whatever
   exit code reaches it.

**Built-in noise list for proxy mode (my call):** these never count toward either rule:
transaction control (`BEGIN`, `COMMIT`, `ROLLBACK`, `SAVEPOINT`, `RELEASE`), `SET`, `SHOW`,
`DISCARD`, `DEALLOCATE`, and queries on `pg_catalog`/`information_schema` (driver type lookups).

**Rules in proxy mode (my call):**
- The N+1 rule covers reads **and** writes (`SELECT`, `INSERT`, `UPDATE`, `DELETE`). The earlier
  "reads only" call was for test-suite mode, where fixture setup inserts land in the scope. HTTP
  requests have no fixtures, and a write per item in a loop is a real finding. Batched writes
  count once (§6.1).
- The count rule is **on** by default, as in today's harness.

**A request that fails** after the app was healthy (connection error or unexpected status): the
scenario gets `passed: false` and an `error` string, its events are still evaluated and reported,
and the runner moves on to the next request (exit 1). Only "app unreachable" **before the first
request** (the health wait) is exit 2.

### 6.4 Seeding

- The base data is **the app's own**. For pallet-control that's the Flyway migrations and the
  `db/seed/test` repeatable seeds that `cadastro-service` runs at boot on the `local` profile.
- **Volume:** N+1 shows once a listed collection has ≥ 2 rows (`nplusone_min_repeats = 2`).
  More rows make the signal unmistakable (50 repeats vs 2). If the app's seeds are too thin,
  the app's owner adds SQL files under `[run].seed`. The runner executes them **directly against
  the database** (`seed_dsn`), after the app is healthy and before the baseline.
- telemetry-checker **does not generate data** in v1.
- Seeding needs a Postgres client, so `psycopg` goes in the `[proxy]` extra, which the image
  installs.

### 6.5 Call-sites

**Tag format:** sqlcommenter-compatible key/value pairs in one trailing block comment, with
values URL-encoded:

```sql
SELECT … FROM cadastro.planta WHERE id = $1
/*tc_callsite='com%2Fbluhmwerk%2Fpalletcontrol%2Fcadastro%2F…%2FPlantaGrpcService.java%3A41',tc_function='getPlanta',tc_service='cadastro-service'*/
```

- The proxy reads `tc_callsite`, `tc_function` and `tc_service` from a trailing comment. It also
  keeps the standard sqlcommenter keys apps may already send (`route`, `controller`, `action`,
  `framework`), and treats `source_location` (Rails) as a call-site.
- **Fingerprints are unaffected.** `core/fingerprint.py` already strips block comments, so tagged
  and untagged runs of the same query group together.
- `tc_*` comments are removed from `sample_sql` in the report.
- **Path resolution:** the JVM tagger reports a package-relative path, and the Node tagger a path
  relative to the app's working directory. When `[run].source_root` is mounted, the runner looks
  for files whose path ends with the tagged one. If exactly one matches, it reports the
  repo-relative path (for example
  `cadastro-service/src/main/java/com/bluhmwerk/…/PlantaGrpcService.java:41 in getPlanta`).
  Otherwise it reports the path as tagged.
- **No tag** gives empty `callsites`, and Codemate infers the location (codemate design §6.6).
- **Both taggers** tag a query only when they find an app frame, append nothing but the tag, and
  fall back to passing the SQL through untagged on any error. A query with no call-site is
  better than one with a wrong call-site.

**JVM tagger** (`taggers/java/`, this repo):
- A Java agent jar, built into the image at `/opt/tc/tc-tagger.jar`. It is loaded in each service
  with `JAVA_TOOL_OPTIONS=-javaagent:/opt/tc/tc-tagger.jar` and shared with the services through
  a named volume (§6.7).
- It appends the tag to **every SQL string the JDBC driver receives**, not only Hibernate's, so
  `JdbcTemplate` and ShedLock are covered too. The instrumentation technique is the builder's
  call (§9).
- **App frame** = the first stack frame whose class starts with a prefix from
  `-Dtc.tagger.include` (for pallet-control, `com.bluhmwerk.`). If unset, it's the first frame
  outside `java.`, `jdk.`, `sun.`, `org.hibernate.`, `org.springframework.`, `com.zaxxer.`,
  `org.postgresql.`, `io.grpc.` and the agent itself.
- `tc_service` comes from `-Dtc.tagger.service`.
- The tag depends on the call-site, not on each call, so pgJDBC's statement cache and its switch
  to server-side prepared statements still work per call-site.

**Node tagger** (`taggers/node/`, this repo):
- One dependency-free CommonJS file, built into the image at `/opt/tc/tc-tagger.cjs` and shared
  through the same named volume as the jar. It runs inside the app's own Node, loaded with
  `NODE_OPTIONS="--require /opt/tc/tc-tagger.cjs --enable-source-maps"`.
- It covers **node-postgres (`pg`)**, which Knex, TypeORM, Sequelize, Drizzle's node-postgres
  driver, Kysely, MikroORM and Prisma's `pg` adapter all sit on. It patches every copy of `pg` the
  app loads, whether through `require` or `import`. The hooking technique is the builder's call
  (§9).
- **Where the call-site is captured:** at `Pool.prototype.query` as well as
  `Client.prototype.query`, whichever the app calls first. `Pool.query` reaches the client only
  after a callback, which has dropped the app's frames (§3). A query that's already tagged isn't
  tagged again.
- **What gets tagged:**

| Query form | Tagged? |
|---|---|
| `query(text, …)`, `query({ text, … })` | Yes: the tag is appended to the text. |
| `query({ name, text, … })`, a named prepared statement | **No.** node-postgres rejects a name whose text changes, and one name is often executed from several call-sites, so any fixed tag could point at the wrong line. These get empty `callsites`. |
| Objects with a `submit` method (`pg-cursor`, `pg-query-stream`) | No. Passed through untouched. |

- **App frame** = the first stack frame outside `node_modules`, Node's internals (`node:`) and the
  tagger itself. `TC_TAGGER_INCLUDE` (comma-separated path prefixes) narrows it, like
  `tc.tagger.include`. The tagger captures its own stack with a raised frame limit and leaves the
  app's `Error.stackTraceLimit` as it was.
- **Through ORMs:** an ORM that awaits a pooled connection before calling `pg` keeps the app's
  frame only if V8's async stack traces can follow the chain (`await` in async functions, not
  `.then()` or callbacks). Where they can't, those queries go untagged. §8 lists the check.
- **TypeScript:** `--enable-source-maps` makes frames point at `src/*.ts` lines when the app's
  build emits source maps, or when it runs through `tsx` or `ts-node`. Without source maps they
  point at the compiled `dist/*.js`. The tagger never requires changing the build.
- `tc_service` comes from `TC_TAGGER_SERVICE`.
- **Not covered:** drivers other than `pg` (postgres.js, Prisma's default engine), `pg-native`,
  and apps that bundle `pg` into their build output (esbuild, webpack, ncc), where there's no
  module load to hook. Those apps are still measured, with empty `callsites`.

**Cross-service N+1:** the call-site is where the repeated SQL ran: the called service's gRPC
handler, not the caller's loop. Each violation also lists the `services` that issued it, so a
reader (or Codemate's agent) can follow it to the caller.

### 6.6 Report

The JSON stays as today. **New fields only, all optional:**

```jsonc
{
  "passed": false,
  "mode": "http-proxy",                                  // new; absent = in-process
  "scenarios": [{
    "name": "movimentacoes-list",
    "passed": false,
    "total_count": 63,
    "violations": [{
      "type": "nplusone", "count": 50, "message": "…",
      "fingerprint": "…", "sample_sql": "…",
      "callsites": ["cadastro-service/src/main/java/…/PlantaGrpcService.java:41 in getPlanta"],
      "services": ["cadastro-service"],                  // new
      "callsite_source": "tag"                           // new: "tag" | "stack" | "none"
    }],
    "request": { "method": "GET", "path": "/api/v1/movimentacoes?page=0&size=50",
                 "status": 200, "duration_ms": 412 },     // new
    "error": null,                                       // new
    "background_dropped": 2                              // new
  }],
  "background": [{ "fingerprint": "…", "sample_sql": "…", "count": 4 }],          // new
  "stats": { "connections": 31, "unscoped": 1204, "unparsed_connections": 0 },   // new
  "warnings": []                                                                // new
}
```

- `callsite_source` is `"stack"` for today's in-process surfaces. They don't need to emit it.
- `from_dict` already ignores unknown keys, so readers of old reports still work. But
  `telemetry-checker report` re-renders from objects. To keep the new fields on a JSON round-trip,
  `ScenarioResult`, `Violation` and `HarnessReport` gain optional fields for them.
- Markdown, JUnit and SARIF work unchanged. Showing `request`, `services` and `error` in Markdown
  is the builder's call.

### 6.7 Container and wiring an app

**Image** (`docker/Dockerfile`, multi-stage):
- A JDK stage builds `taggers/java` into `tc-tagger.jar` and runs its tests.
- A Node stage runs the Node tagger's tests. The tagger itself needs no build: `tc-tagger.cjs` is
  copied as it is.
- The final stage is Python 3.12-slim with `telemetry-checker[proxy]` installed, and the jar and
  `tc-tagger.cjs` at `/opt/tc/`. It has no JDK and no Node: each tagger runs inside the app's own
  runtime.
- The entry point is the `telemetry-checker` CLI. The registry and tag are the builder's call.

**The app's override file** (`telemetry.compose.yml`, in the app's repo). telemetry-checker ships
a commented example under `examples/proxy/`. For pallet-control:

```yaml
services:
  postgres:                          # throwaway: data on tmpfs, never the dev volume
    volumes: !reset
      - ./postgres/initdb:/docker-entrypoint-initdb.d:ro
    tmpfs: [/var/lib/postgresql/data]

  tc-proxy:
    image: telemetry-checker
    command: ["telemetry-checker", "proxy", "--listen", "0.0.0.0:5432",
              "--upstream", "postgres:5432", "--control", "0.0.0.0:7070"]
    volumes: [tc-tagger:/opt/tc]     # an empty named volume is filled from the image: exposes the taggers
    depends_on: { postgres: { condition: service_healthy } }
    healthcheck: { test: ["CMD", "telemetry-checker", "proxy-health"], interval: 2s, retries: 30 }
    networks: [backend]

  cadastro-service:                  # same block for each of the 8 services
    environment:
      SPRING_DATASOURCE_URL: jdbc:postgresql://tc-proxy:5432/palletctrldb?ApplicationName=cadastro-service
      JAVA_TOOL_OPTIONS: "-javaagent:/opt/tc/tc-tagger.jar -Dtc.tagger.include=com.bluhmwerk. -Dtc.tagger.service=cadastro-service"
    volumes: [tc-tagger:/opt/tc:ro]
    depends_on: { tc-proxy: { condition: service_healthy } }

  checker:
    image: telemetry-checker
    command: ["telemetry-checker", "http", "--scenarios", "/src/telemetry.toml",
              "--proxy", "http://tc-proxy:7070", "--format", "json", "--out", "/out/telemetry.json"]
    environment: { TC_SEED_DSN: "postgresql://…@postgres:5432/palletctrldb" }
    volumes: [".:/src:ro", "./.codemate:/out"]
    depends_on: { bff: { condition: service_started } }
    networks: [backend]

volumes: { tc-tagger: {} }
```

- `environment` in the override replaces the `.env` value of `SPRING_DATASOURCE_URL`, and
  replaces the existing `JAVA_TOOL_OPTIONS` (the jdwp debugger option is dropped unless it's added
  back).
- `!reset` needs Docker Compose ≥ 2.24. The fixed `container_name`s in `compose-local.yml` either
  get reset in the override or mean the dev stack must be stopped first.
- `checker`'s `depends_on` pulls the whole chain up when it runs:
  `postgres → tc-proxy → services → bff`.

For a Node service, the block is:

```yaml
  api:
    environment:
      DATABASE_URL: postgresql://…@tc-proxy:5432/appdb   # whichever variable the app reads
      PGAPPNAME: api                                      # service identity without the tagger
      NODE_OPTIONS: "--require /opt/tc/tc-tagger.cjs --enable-source-maps"
      TC_TAGGER_SERVICE: api
    volumes: [tc-tagger:/opt/tc:ro]
    depends_on: { tc-proxy: { condition: service_healthy } }
```

`PGAPPNAME` applies only when the app doesn't set `application_name` itself. As with
`JAVA_TOOL_OPTIONS`, this replaces any `NODE_OPTIONS` the service already sets.

**One command: `telemetry-checker stack`** (a host-side wrapper, standard library only):

```
telemetry-checker stack -p tc -f compose-local.yml -f telemetry.compose.yml --service checker
```

It runs, in order:
1. `docker compose … down -v --remove-orphans`, to clear anything a killed earlier run left
   behind. A fresh database and seeds that run exactly once depend on this.
2. `docker compose … run --rm checker`, keeping its exit code.
3. `docker compose … down -v`, always: in a `finally`, and on Ctrl-C or SIGTERM.

It exits with the checker's code. One process with no shell chaining works the same from
PowerShell, cmd.exe, POSIX sh, or a subprocess call without a shell. If the process tree is
killed hard (for example by a caller's timeout), step 3 doesn't run, and step 1 of the next run
cleans up.

The separate project name (`-p tc`) keeps volumes and networks apart from the dev stack. Without
the wrapper (no Python on the host), the same three compose commands can be run by hand.

### 6.8 Codemate contract

```toml
# <app>/codemate.toml
[nplusone]
command = "telemetry-checker stack -p tc -f compose-local.yml -f telemetry.compose.yml --service checker"
report  = ".codemate/telemetry.json"
```

- Same fields Codemate reads today, plus optional `services`, `callsite_source`, `request` and
  `error`.
- Exit codes: **0** pass, **1** gate failed (report written), **2** invalid run or
  telemetry-checker error (**no report** at `report`). Codemate needs no change to see a failed
  phase: the report is either valid or absent, never stale (step 1 of §6.3 deletes it).
- Follow-up for Codemate: its phase timeout must allow a cold stack start. That's image builds,
  plus up to `health_timeout_s` for 8 Spring services to boot.
- With a tagger, `callsites` are filled: the JVM tagger for pallet-control, the Node tagger for
  TypeScript and JavaScript apps on `pg`. Where no tagger applies, or a query went untagged,
  they're empty and Codemate infers them, as its §6.6 already plans.
- Follow-up for the Codemate design (not changed here): §3 and §13 say TypeScript gets no measured
  N+1 until proxy mode exists. With this design, any language on Postgres gets measured results
  over HTTP, and TypeScript on `pg` gets call-sites from the Node tagger.

---

## 7. Testing

The existing suite stays dependency-free (sqlite, no Docker). Proxy-mode tests are split:

- **Unit (no Docker):**
  - The protocol reader is fed **recorded byte streams** from pgJDBC, psycopg and node-postgres.
    These cover simple queries, unnamed and named prepared statements (including after pgJDBC's
    threshold of 5), a pipelined batch before one `Sync`, `SSLRequest`, `CancelRequest`, COPY,
    `DISCARD ALL`, and a deliberately corrupt message (parsing stops, forwarding goes on).
  - Also unit-tested: tag parsing, request-file loading and interpolation, background filtering,
    the noise list, and report round-trips, both with the new fields and for old reports without
    them.
- **Integration (marked; needs Docker):** a real Postgres, the proxy, and a **tiny TypeScript
  HTTP app** (Node's `http` module and `pg`'s `Pool`, compiled with source maps) with `/naive` and
  `/optimized` endpoints. It runs twice:
  - with the Node tagger: exactly one `nplusone` violation, on `/naive`, whose call-site is the
    `pool.query` line inside the loop in `src/*.ts`, with `callsite_source: "tag"`;
  - without it: the same violation, empty `callsites`, and `services` filled from `PGAPPNAME`.

  This proves the mode works for a language other than Python, without a JVM in CI, and that the
  Node tagger works end to end.
- **Taggers**, both tested during the image build:
  - Java unit tests in `taggers/java`.
  - Node tests in `taggers/node` (`node --test`, with `pg` as a dev dependency): loading through
    `require` and `import`; `Pool.query` and `Client.query` tagged exactly once; named statements
    and cursors untouched; frame selection with and without `TC_TAGGER_INCLUDE`; source-mapped
    frames; no app frame means no tag; an error inside the tagger means no tag.
- **Codemate path (manual):** run Codemate on a scratch repository holding a copy of the fixture
  app, with the `[nplusone]` block from §6.8. Expect one `CM-N1` finding at the tagged `.ts` line,
  not marked as inferred. pallet-control can't serve as this check, because Codemate v1 doesn't
  review Java.
- **Acceptance on pallet-control (manual, owner's machine):**
  - Measure the three `perf/baseline.js` endpoints.
  - Then, on a scratch branch of pallet-control, revert one prefetch (for example, in
    `MovimentacaoQueryService`) and confirm the run reports an N+1 with a call-site in the
    expected service.

---

## 8. Risks: verify first

1. **pgJDBC traffic through the proxy.** Capture real pallet-control traffic before writing the
   reader, and check named statements, pipelined Parse/Bind/Execute/Sync, `DEALLOCATE`, and
   binary parameters.
2. **The Java agent inside Spring Boot fat jars.** The driver classes load through Spring Boot's
   own class loader. Check that instrumentation reaches them, that the agent's dependencies
   (shaded) don't clash with the app's, and that replacing `JAVA_TOOL_OPTIONS` loses nothing the
   app needs.
3. **Scope noise from async work.** Spring events and `@Async` listeners
   (`ConferenciaDivergenteListener`, `ValePaleteValidadoListener`), schedulers
   (`SaldoEmbarcadorNegativoScheduler`, `BolsaoOverdueScheduler`) and ShedLock polling can land in
   a request's window. Measure how well the baseline and `settle_ms` handle it on pallet-control.
4. **Seed volume on pallet-control.** Do the test seeds give ≥ 2 rows per tenant on the three
   endpoints' lists? If not, a seed file is needed before the first useful run.
5. **The throwaway guarantee.** `!reset` on the Postgres volume and the fixed `container_name`s
   need checking on the owner's Docker Desktop version.
6. **Frame-to-path resolution** across the 9 Maven modules. Same-named classes in different
   modules must not resolve to the wrong file.
7. **The Node tagger's reach through ORMs.** Check which of Knex, TypeORM, Drizzle and Prisma's
   `pg` adapter keep an app frame at `pg`'s `query` (§6.5), on CommonJS and ESM apps. Plain `pg`
   works by design. If an ORM the owner's apps use loses the frame, the follow-up is a hook for
   that ORM that captures the frame where the app awaits the query. Also check that
   `--enable-source-maps` with one stack capture per query doesn't slow requests past their
   timeouts.

---

## 9. Left to the builder

- Module layout. A suggestion: `src/telemetry_checker/proxy/` (server, protocol reader, scopes,
  control API) and `src/telemetry_checker/http/` (request file, runner).
- The tagger's instrumentation technique: driver-level bytecode instrumentation, or wrapping
  connections from the agent. Hibernate's `StatementInspector` alone isn't enough, because it
  misses `JdbcTemplate`. Must stay within §6.5.
- The Node tagger's hooking technique (a CommonJS load hook, Node's module customization hooks, or
  both) and the oldest Node version it supports.
- Defaults for `baseline_s`, `settle_ms` and `health_timeout_s`.
- Splitting multi-statement simple queries.
- The control API's exact JSON shapes, and the `proxy-health` subcommand (or another healthcheck).
- Image registry and tag. Whether a prebuilt tagger jar is also published.
- Markdown rendering of the new fields.

---

## 10. Decisions

**Owner decided:**

- telemetry-checker gets a mode that runs **containerized, between the app and a throwaway
  database**: language-agnostic, built in Python.
- **Wire proxy**, over reading the database's statement log (which I recommended).
- **Drive the app with HTTP requests.** The owner first chose the app's own test suite, then
  switched once pallet-control's suite turned out to run no real queries.
- **A hook for scopes and call-sites.** Chosen as "a hook per test runner" for test-suite mode.
  In HTTP mode it carries over as the call-site taggers. The owner saw that proposal when choosing
  to switch.
- **pallet-control-backend-spring is the reference app.** An earlier candidate was set aside by
  the owner.
- **Call-site taggers in v1: JVM and Node (`pg`)**, over JVM only or Node only. pallet-control
  gets call-sites from the JVM tagger. Codemate's TypeScript apps get them from the Node tagger,
  which also lets the Codemate path be checked end to end (§7).

**Calls made while writing (owner to check):**

- **Postgres first**, with MySQL later behind the protocol-reader seam.
- **A hand-written TOML request list** (`telemetry.toml`), since pallet-control has no OpenAPI.
  Static headers with `${VAR}` interpolation, and no login flow in v1.
- **One request at a time.** A scope runs from the request being sent to `settle_ms` after the
  response.
- **An idle baseline** learns background queries, which are excluded and listed. There's also a
  built-in noise list (transaction control, `SET`/`SHOW`, catalog queries).
- **The N+1 rule covers reads and writes** in HTTP mode, which reverses the "reads only" call made
  for test-suite mode. Executions pipelined before one `Sync` count once.
- **The count rule is on** by default.
- **Seeds:** the app's own, plus optional SQL files run directly against the database. No data
  generator.
- **Call-site tags in a sqlcommenter-compatible format** (`tc_callsite`, `tc_function`,
  `tc_service`).
- **Node tagger rules:** it captures the call-site at `Pool.query` as well as `Client.query`;
  named prepared statements and cursors stay untagged; frames point at `.ts` lines through
  `--enable-source-maps` when the build emits source maps. A query with no app frame goes
  untagged, in both taggers.
- **The integration fixture is a TypeScript app** on `pg`, run with and without the Node tagger.
- **Cross-service N+1 points at the called service** and lists `services`.
- **Additive report fields:** `mode`, `services`, `callsite_source`, `request`, `error`,
  `background_dropped`, `background`, `stats` and `warnings`.
- **Exit codes 0/1/2.** An invalid run is an error, never a pass. A run is invalid when:
  - no queries were seen;
  - a connection went unparsed;
  - an expected service never connected;
  - every request failed.

  An invalid run writes **no report** where Codemate reads (only `<out>.error.json`), and the
  runner deletes any old report first.
- **Service identity comes from pgJDBC's `ApplicationName`**, set per service in the override.
  This keeps `expect_services` and the `services` field working without the tagger.
- **`telemetry-checker stack`**, a host-side wrapper: it cleans up first, runs the checker, keeps
  its exit code, and always tears down. It's a single command with no shell chaining, so it works
  the same on Windows.
- **The throwaway database is enforced by the override file:** tmpfs data, a separate compose
  project, and `down -v`.
- **The proxy refuses TLS.** Apps connect in plain text.
- **One image provides both roles** (proxy and runner) plus the tagger jar.
- **Test-suite mode is deferred, not dropped.** The scope API is what its runner hooks would call.
- **The taggers are the only non-Python pieces** (Java and JavaScript), and both are optional.
  Without them, everything works except call-sites.
- **This document is in English**, like the Codemate design, while the README is in Portuguese.
