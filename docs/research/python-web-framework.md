# Python web framework for the local replay coach

## Question

Which of FastAPI, Flask, or Django is the smallest dependable fit for a one-user, local `sc2_improver` application that serves a simple HTML UI, stores structured data in SQLite, copies replay files into managed storage, and runs deterministic replay analysis locally on macOS (with Linux kept feasible)?

## Recommendation

Use **Django 5.2 LTS**, with server-rendered Django templates, a little vanilla JavaScript for job-status polling, Django's ORM and migrations, and SQLite. Keep replay files in an application-managed filesystem directory and store only their metadata, hashes, paths, parsed facts, generated analyses, corrections, and job state in the database.

This is the smallest fit when “smallest” means the fewest application-level integration decisions over the life of the MVP, not the fewest lines in the first hello-world. Django supplies the parts this product is already known to need—templates, static assets, validated forms and file uploads, CSRF protection, an ORM, schema migrations, transactions, management commands, and a test client—as one maintained stack ([Django documentation index](https://docs.djangoproject.com/en/5.2/), [database-driven overview](https://docs.djangoproject.com/en/5.2/intro/overview/)). Flask starts smaller, but a durable evolving data model pushes it toward separately choosing and integrating SQLAlchemy, Alembic, form validation, and CSRF. FastAPI is strongest when the interface is primarily a typed JSON API; its HTML, form, and database story is deliberately assembled from optional or separate components.

Choose the 5.2 LTS line rather than Django 6.1 for the initial MVP. Django 5.2 is supported on Python 3.10–3.14 and receives security updates through April 2028; current Django 6.1 requires Python 3.12–3.14 and has a shorter published support horizon ([official supported-version table](https://www.djangoproject.com/download/), [Python compatibility](https://docs.djangoproject.com/en/dev/faq/install/)). Nothing in this local tool needs a 6.1-only feature.

The framework should **not** own the replay-analysis algorithm. Put parsing, state reduction, clustering, plan derivation, and diagnosis in plain Python modules behind application-owned interfaces. Django owns HTTP, persistence, migrations, and UI composition. This keeps analysis directly testable and leaves a clean path to a different delivery shell later.

## Candidate comparison

| Concern | Django 5.2 LTS | Flask 3.1 | FastAPI 0.141 |
|---|---|---|---|
| Maintenance and Python | LTS, Python 3.10–3.14, security support to April 2028 ([support table](https://www.djangoproject.com/download/), [5.2 notes](https://docs.djangoproject.com/en/5.2/releases/5.2/)). | Current docs are 3.1.3; Python 3.9+ ([installation](https://flask.palletsprojects.com/en/stable/installation/), [changes](https://flask.palletsprojects.com/en/stable/changes/)). | Current release notes show 0.141.1; package metadata requires Python 3.10+ ([release notes](https://fastapi.tiangolo.com/release-notes/), [official package metadata](https://github.com/fastapi/fastapi/blob/master/pyproject.toml)). |
| Server-rendered pages and static files | Template system and `staticfiles` are integrated; default project setup includes the static-file application ([templates](https://docs.djangoproject.com/en/5.2/topics/templates/), [static files](https://docs.djangoproject.com/en/5.2/howto/static-files/)). | Jinja is a required Flask dependency and configured automatically; a `static` directory is automatically exposed ([templates](https://flask.palletsprojects.com/en/stable/templating/), [quickstart](https://flask.palletsprojects.com/en/stable/quickstart/)). This is the lightest HTML-only start. | Jinja is optional and used through Starlette utilities; static files are explicitly mounted ([templates](https://fastapi.tiangolo.com/advanced/templates/), [static files](https://fastapi.tiangolo.com/tutorial/static-files/)). Straightforward, but more wiring than Flask or Django. |
| Forms and replay uploads | Rich `Form`/`ModelForm` validation, rendering, uploads, and CSRF support are built in ([forms](https://docs.djangoproject.com/en/5.2/topics/forms/), [file uploads](https://docs.djangoproject.com/en/5.2/topics/http/file-uploads/), [CSRF](https://docs.djangoproject.com/en/5.2/howto/csrf/)). | Request form/file access is built in, but declarative validation and CSRF normally require an extension; Flask's patterns page points form validation to WTForms ([request data](https://flask.palletsprojects.com/en/stable/quickstart/#accessing-request-data), [patterns](https://flask.palletsprojects.com/en/stable/patterns/)). | Typed request parsing is excellent, but HTML form/file parsing needs the multipart dependency and is not a page-form rendering/CSRF/model-form system ([files](https://fastapi.tiangolo.com/tutorial/request-files/), [package optional dependencies](https://github.com/fastapi/fastapi/blob/master/pyproject.toml)). |
| SQLite and schema evolution | SQLite is the default database; ORM models and `makemigrations`/`migrate` are first-class ([tutorial database setup](https://docs.djangoproject.com/en/5.2/intro/tutorial02/), [migrations](https://docs.djangoproject.com/en/5.2/topics/migrations/)). | Official tutorial supports Python's `sqlite3`, but core Flask deliberately does not select an ORM or migration system ([database tutorial](https://flask.palletsprojects.com/en/stable/tutorial/database/), [project description](https://github.com/pallets/flask)). A realistic evolving schema adds SQLAlchemy and Alembic; Alembic is a separate SQLAlchemy migration tool ([Alembic docs](https://alembic.sqlalchemy.org/en/latest/)). | Database-agnostic. The official relational example separately adds SQLModel/SQLAlchemy and SQLite; migrations remain a separate choice ([SQL database tutorial](https://fastapi.tiangolo.com/tutorial/sql-databases/)). |
| Background work | Django 5.2 has no built-in background runner. This MVP needs an application-owned coordinator. | Flask warns that tasks spawned by an async view are cancelled when its event loop ends and recommends a task queue for long work ([async/background caveat](https://flask.palletsprojects.com/en/stable/async-await/)). This MVP would still need its own coordinator. | `BackgroundTasks` runs work after the response, but official guidance says heavy computation may require a larger task system ([background tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/)). It is not durable job infrastructure, so it does not remove the need for persisted job state and controlled execution here. |
| Testing | Integrated test client can assert responses, redirects, templates, and template context; Django also supplies database-aware test cases ([testing tools](https://docs.djangoproject.com/en/5.2/topics/testing/tools/)). | Built-in test client and CLI runner integrate cleanly with pytest ([testing](https://flask.palletsprojects.com/en/stable/testing/)). | Starlette/HTTPX `TestClient` integrates cleanly with pytest ([testing](https://fastapi.tiangolo.com/tutorial/testing/)). |
| Development operation | `manage.py runserver` supplies a local development server and autoreload. | `flask --app ... run --debug` supplies a local development server and reload. | `fastapi dev` supplies a local development server, reload, and automatic API docs. |
| Net fit | More initial convention, least integration ambiguity for the product already described. | Smallest hello-world; becomes a custom stack once persistence, migrations, validated edits, and job state arrive. | Best API-first option; its strongest features are not central to a server-rendered personal tool. |

All three are actively maintained as of August 2026. Maintenance does not decide this choice; product shape does.

## Application shape

Use one installable Python package and one application command. A practical module boundary is:

```text
sc2_improver/
  domain/       # Build Family, Build Execution, Build Plan, benchmarks, diagnosis
  replay/       # parser adapters and normalized replay records
  analysis/     # clustering, ranges, adaptation, divergence, rebuild orchestration
  library/      # managed replay-file and content-hash operations
  web/          # Django views, forms, templates, static assets, URL configuration
  persistence/  # Django models/repositories and migrations
```

Keep Django model objects out of the analysis interfaces. The analysis modules should accept and return ordinary typed Python values so algorithm tests do not need HTTP or Django setup. Persistence adapters translate between those values and rows.

The launcher can be a small application command that performs migrations, starts the localhost-only server, waits until it answers, and opens the URL with Python's standard `webbrowser` module. None of the three framework launchers documents automatic browser opening, so that requirement does not favor a framework. Bind to `127.0.0.1`, not `0.0.0.0`.

For the MVP, remove or leave disabled Django subsystems that the personal tool does not need, especially admin, authentication, email, and internationalization. Keep forms/CSRF, templates, static files, ORM, migrations, transactions, and management commands. This avoids confusing “Django” with an obligation to build a multi-user site.

## Replay library and database boundary

Use a configurable application-data root outside the source tree, with a shape such as:

```text
<data-root>/
  replays/<sha256-prefix>/<sha256>.SC2Replay
  sc2-improver.sqlite3
```

Import through a staging file, hash while copying, then atomically move the completed file to its content-addressed path. A uniqueness constraint on the replay content hash makes repeated imports idempotent. Preserve original filename and import source as metadata only; never depend on the source path after import and never modify the source file.

Use database migrations from the first schema. Store the parser/extraction version separately from generated-analysis versions. Rebuild only affected matchup/balance-regime groups, write replacement generated data inside a transaction, and expose it only after the rebuild succeeds. Keep the previous current result visible if a rebuild fails, while recording the failure. SQLite is appropriate for this single-user workload, but its writes are serialized; keep transactions short and avoid having the web request and analyzer hold write transactions while doing replay computation. Django's database documentation explicitly warns that SQLite cannot sustain high write concurrency and recommends short transactions when lock errors appear ([SQLite concurrency notes](https://docs.djangoproject.com/en/5.2/ref/databases/#database-is-locked-errors)).

Store Player corrections independently of generated cluster rows. Corrections should target stable replay hashes and durable semantic constraint records, not transient generated family ids. A rebuild can then reapply compatible rename/merge/split intent and flag unresolved mappings for review.

## In-process analysis jobs

Do not use request handlers to perform a corpus rebuild, and do not adopt Celery/Redis or another service for the personal MVP. Implement one explicit, single-flight analysis coordinator inside the process:

1. The request creates a persisted job record and returns immediately.
2. One worker thread takes queued jobs in order; each job opens its own database connection and transaction scope.
3. The browser polls a small status endpoint and renders progress/failure.
4. On startup, jobs left in `running` are marked interrupted and made retryable.
5. Only one analysis job writes generated results at a time.

This is an application decision, not a claimed Django facility. It meets the one-user/local constraint and avoids infrastructure. Run the development server without its autoreloader when the in-process worker is enabled, because reloaders create/restart processes and can duplicate process-owned worker initialization. Code changes can be picked up by restarting the single launcher command. If responsiveness under CPU-heavy parsing proves poor, the next step is a managed local subprocess—not a framework switch.

## Why not Flask?

Flask would win if the application were a handful of read-only pages over a fixed schema, or if hand-written `sqlite3` and manually managed schema changes were acceptable. Its first server-rendered page is the cleanest of the three.

That is not this product. Managed imports, parse failures, normalized facts, versioned generated results, clustering corrections, rebuild jobs, comparisons, and diagnoses imply a nontrivial evolving relational model. Once SQLAlchemy, Alembic, and form/CSRF support are added, Flask no longer has a meaningful simplicity advantage; the project owns more integration policy and lifecycle glue.

## Why not FastAPI?

FastAPI would win if the intended boundary were a typed public/local JSON API consumed by a separate frontend, if interactive API documentation were a central development surface, or if other local clients were expected soon. It is also attractive for small after-response tasks.

The stated UI is server-rendered and intentionally simple, there is no separate client, and replay analysis is too important and potentially too heavy to treat as an untracked response callback. FastAPI's key advantages therefore do not offset assembling templates, forms, database access, and migrations from separate layers.

## Decision

Adopt **Django 5.2 LTS + SQLite + server-rendered templates + vanilla JavaScript polling**, with managed replay files outside the database and a single application-owned analysis worker. Keep analysis framework-independent. Start with a localhost development launcher rather than Mac packaging, and keep filesystem paths/configuration portable to Linux.

Reconsider Django only if the UI prototype establishes that the product is actually API-first or client-rendered. In that case FastAPI becomes the leading candidate. Reconsider the in-process worker only after measuring poor UI responsiveness, crash recovery, or throughput; that concern is orthogonal to the web framework.

## Primary sources

- [Django supported versions](https://www.djangoproject.com/download/)
- [Django 5.2 documentation](https://docs.djangoproject.com/en/5.2/)
- [Django database-driven application overview](https://docs.djangoproject.com/en/5.2/intro/overview/)
- [Django forms](https://docs.djangoproject.com/en/5.2/topics/forms/)
- [Django migrations](https://docs.djangoproject.com/en/5.2/topics/migrations/)
- [Django testing tools](https://docs.djangoproject.com/en/5.2/topics/testing/tools/)
- [Flask documentation](https://flask.palletsprojects.com/en/stable/)
- [Flask SQLite tutorial](https://flask.palletsprojects.com/en/stable/tutorial/database/)
- [Flask async/background-task caveat](https://flask.palletsprojects.com/en/stable/async-await/)
- [FastAPI templates](https://fastapi.tiangolo.com/advanced/templates/)
- [FastAPI SQL database tutorial](https://fastapi.tiangolo.com/tutorial/sql-databases/)
- [FastAPI background tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/)
- [FastAPI testing](https://fastapi.tiangolo.com/tutorial/testing/)
- [Alembic documentation](https://alembic.sqlalchemy.org/en/latest/)
