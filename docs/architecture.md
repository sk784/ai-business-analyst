# AI Business Analyst — этап 5: ТЗ, архитектура и план разработки

Дата: 28.12.2026 (МСК). Версия документа 0.1. Статус: проект архитектуры к реализации. На дату исходного ТЗ код ещё не был написан; статус реализации см. status.md. Разработка, ревью и документация — в локальной среде. Доступ к GitHub и внешнему платному API проверяется отдельно. 

## 1. Цель продукта и Definition of MVP

AI Business Analyst — read-only Contract & Payment Audit Assistant. Пользователь вручную загружает текстовые PDF-договоры, реестры подтвержденных счетов и исполненных исходящих платежей. Сервис сопоставляет их по идентификаторам, предлагает условия оплаты с цитатой, принимает подтверждение пользователя, рассчитывает остаток и отклонения по фиксированной дате. Ассистент объясняет результат через поиск по договорам и read-only инструменты.

Целевая аудитория-гипотеза: финансовый контролер, руководитель сервисной B2B-компании, бухгалтер-аутсорсер. Результат — независимая проверка предоставленного снимка, не ERP, не юридическое заключение и не гарантированное обнаружение всех потерь. Коммерческий спрос, экономия и цена не установлены.

Источники требований:
- Stage 02 Research: выбранный вертикальный сценарий, исследование работодателей и рынка.
- Stage 03 Domain Specification: разделы 4–9 — нормативные форматы, математика, пользовательский путь, B01–B24. При расхождении предметное поведение из этапа 3 имеет приоритет; изменение ADR должно быть явно утверждено.
- Stage 04 Public Dataset: 4 договора, 8 счетов, 11 строк платежей (10 уникальных), золотой расчет, 25 вопросов, 14 вариантов негативных данных.
- Stage 04 Holdout Dataset: 3 договора, 7 счетов, 10 платежей, 25 дополнительных вопросов. Хранится вне репозитория, не участвует в разработке и промптах. Не полностью слепой: создан в том же чате. Внешнюю оценку организуем отдельно.

### P0 — обязательный MVP
1. Локальный запуск на Mac mini 8 ГБ: PostgreSQL+pgvector, backend, frontend; все зависимости и миграции воспроизводимы.
2. Строгий импорт полного снимка PDF + один реестр счетов + один реестр платежей (CSV **или** XLSX).
3. Видимые ошибки/предупреждения, контроль дубликатов, прослеживаемость строк/страниц, неизменяемая утвержденная ревизия.
4. RAG-извлечение и пользовательское подтверждение идентичности/условий договоров; ручной режим без API.
5. Детерминированная сверка по B01–B24 с датой среза, проверками Decimal, неизвестными сроками и ограничениями полноты.
6. Экран отчета и findings; источники открываются до соответствующей страницы/строки.
7. LangGraph с пятью read-only инструментами, structured output, лимиты, безопасный отказ.
8. Тесты и CI, запуск mock/offline без секретов; при наличии разрешенного API реальное end-to-end AI и evals, трассировка, стоимость и задержка.
9. README, технические решения (ADR), сценарий демо, отчет по приемке. Репозиторий готов к публикации без секретов, holdout и приватных файлов.

### P1 — после P0, при наличии времени
Локальный MCP stdio адаптер к тем же сервисам; публичное ограниченное демо на синтетике без пользовательских загрузок и без открытого платного ключа, короткое видео/скриншоты, сравнительный eval. MCP — важная учебная цель, но не блокирует MVP. Публичный read-only GitHub — после проверки репозитория и подтверждения доступности аккаунта; доступный живой хостинг не гарантируется. Вариант без хостинга: локальная инструкция + видео, CI, скриншоты и результаты, честно обозначенный mock.

### Не входит
Мультиарендность, SaaS-биллинг, учетная система, права команд, OCR, автоматические платежи, выгрузка/проведение бухгалтерских документов, произвольный SQL, интеграция банков/1С, валюты, налоги, возвраты, авансы, зачеты, пени, рабочие/банковские дни, fuzzy-сопоставление, сложные/изменяющиеся договоры. Не обрабатываем реальные документы клиентов в публичном демо. Не обещаем автономную юридическую проверку.

## 2. Архитектура и стек

Модульный монолит с направлением зависимостей: transport -> application -> domain; инфраструктура реализует порты application. Один процесс приложения (один Uvicorn worker), один экземпляр PostgreSQL. UI самостоятельная сборка с REST. MCP по необходимости отдельный локальный процесс, без отдельной бизнес-логики. Платная модель внешняя и необязательна для расчетов.

```mermaid
flowchart TB
    U[React + TypeScript] -->|REST / JSON| A[FastAPI]
    A --> I[Ingestion / validation]
    A --> R[Contracts / retrieval]
    A --> F[Audit application]
    A --> G[LangGraph assistant]
    F --> D[Pure domain / Decimal]
    G --> T[Typed tools facade]
    T --> F
    T --> R
    I --> P[(PostgreSQL + pgvector)]
    F --> P
    R --> P
    G --> L[LLM provider adapter]
    R --> L
    M[Optional MCP stdio] --> T
```

| Выбор | Зачем | Почему не сложнее |
|---|---|---|
| Python 3.12, FastAPI, Pydantic v2, Uvicorn | типизированные API, async I/O, схемы, OpenAPI | Django избыточен, Flask требует больше обвязки |
| PostgreSQL 16 + pgvector, SQLAlchemy 2 async + asyncpg, Alembic | транзакции, связи, миграции, числовые типы, поиск | SQLite знаком, но pgvector и конкурентные транзакции важны для обучения; отдельная vector DB избыточна |
| pypdf, openpyxl, стандартный csv | текст PDF, табличные ячейки, точная валидация | OCR/unstructured/Pandas не нужны для маленьких известных форматов |
| Pydantic/typing + Decimal/date | проверка API и domain | денежные значения никогда не float |
| LangGraph StateGraph + SDK провайдера | явное состояние, условные переходы, инструменты, ограниченные повторы | не multi-agent и не цепочка из десятков фреймворков |
| React + TypeScript + Vite, fetch, CSS | три компактных экрана, типы контрактов, UI без сложной зависимости | Next.js, Redux, SSR не нужны |
| pytest/pytest-asyncio, HTTPX ASGI transport, Ruff, Vitest, Playwright | тесты ядра, интеграционные и UI; lint | без отдельного сервиса тестирования |
| Docker Compose, GitHub Actions | переносимость, воспроизводимая CI | без Redis/Celery/Kubernetes |
| JSON logs, request/trace IDs, timings, usage | диагностика, мониторинг и eval | без отдельного Elastic/Grafana на этапе MVP |

Это выбранные основные линии версий, не утверждение об установленных релизах. В первом этапе проверить версии пакетов, совместимость Python/ARM64 и сгенерировать точные lock-файлы (uv.lock + package-lock.json), закрепить теги образов/по возможности digest. Не использовать latest. Использовать один package manager per ecosystem. Не добавлять зависимость без задачи. Сборку проверить и на Linux CI, и на Mac владельца.

Размер базы небольшой: pgvector по умолчанию точный поиск. B-tree фильтры по revision_id, contract_id, supplier_id; HNSW только после замеров. Источник: [pgvector upstream](https://github.com/pgvector/pgvector). API structured outputs и function calling требуют проверки бизнес-смысла поверх схемы; [OpenAI structured output](https://developers.openai.com/api/docs/guides/structured-outputs), [function calling](https://developers.openai.com/api/docs/guides/function-calling). [LangGraph overview](https://docs.langchain.com/oss/python/langgraph/overview). [FastAPI concurrency](https://fastapi.tiangolo.com/async/), [file uploads](https://fastapi.tiangolo.com/tutorial/request-files/). [MCP SDK](https://github.com/modelcontextprotocol/python-sdk): проверить актуальный API стабильной версии в момент реализации. Точные версии, доступность модели и SDK не считаются проверенными до smoke test.

## 3. Структура репозитория

```text
ai-business-analyst/
  README.md
  AGENTS.md                    # правила реализации и проверки
  .env.example                 # только имена/фиктивные значения
  .gitignore
  compose.yaml
  Makefile                     # init, up, down, test, lint, demo, eval
  docs/
    product.md                # scope, ссылки на предметную спецификацию
    domain-spec.md
    architecture.md
    api-contracts.md
    adr/                      # ADR-001... (см. ниже)
    testing.md
    demo.md
    interview-notes.md
    eval-results/             # обезличенные агрегаты/сценарии
  backend/
    pyproject.toml
    uv.lock
    Dockerfile
    alembic/                  # schema, extension, migrations
    app/
      main.py                 # app factory, lifespan, routing
      config.py
      api/                    # REST роуты, DTO/ошибки
      application/            # use cases, ports, unit-of-work
      domain/                 # pure models / reconcile / findings
      ingestion/              # PDF/CSV/XLSX parsers, validations
      db/                     # ORM, repositories, migrations integration
      retrieval/              # chunks, embeddings, search, proposals
      assistant/              # graph, provider adapter, tools, responses
      observability/          # logger, usage, timings, budgets
      mcp_adapter/            # optional P1
    tests/
      unit/
      integration/
      agent_mock/
      fixtures/
  frontend/
    package.json
    package-lock.json
    Dockerfile
    src/                     # views, components, api/types, hooks
    tests/
    e2e/
  data/
    public/                  # только public/inputs + test-only golden/negative
  evals/                     # runner, rubric, public question set; no holdout
  .github/workflows/ci.yml
```

Domain импортирует только стандартную библиотеку и собственные модели; не FastAPI/ORM/LLM. Application координирует загрузку, сохранение, сверку, поиск. Ingestion/DB/LLM — адаптеры. Assistant не имеет прямого доступа к DB session, только к ограниченному ToolsFacade. API не содержит финансовую формулу. Frontend не перерасчитывает деньги и не получает ключ провайдера. Не создавать несколько абстракций ради Clean Architecture: обычные функции, 1–2 протокола на реальные границы, DI через app factory. 

## 4. Модель данных и неизменяемость

Термины: dataset — логическая загрузка одной организации; revision — полный снимок исходных файлов и подтвержденных условий. Сначала DRAFT, затем SEALED. Report/AnalysisRun — расчет конкретной ревизии по as_of, completeness и rule_version. Несколько запусков на одном снимке возможны, история не переписывается. Одна организация; tenant и auth не заявляются. ID API — UUID, business ID — строки из реестра.

| Таблица | Ключевые поля | Правила |
|---|---|---|
| datasets | id UUID PK, name, created_at | один локальный рабочий набор/демо |
| dataset_revisions | id PK, dataset_id FK, rev_no, state DRAFT/SEALED, input_hash, parent_id nullable, timestamps | UNIQUE(dataset_id, rev_no), уникальность обычного импорта по fingerprint на уровне dataset; явное клонирование — новый номер |
| source_documents | id PK, revision_id, role CONTRACT/INVOICES/PAYMENTS, display_name, sha256, mime, bytes BYTEA, byte_size, parse_state | один реестр на роль, PDF уникален по hash; содержимое и метаданные immutable после импорта |
| document_chunks | id PK, revision_id, document_id, page (1-based), ordinal, start/end, text, text_sha, chunker_version | FK с revision check; UNIQUE(document_id,page,ordinal) |
| chunk_embeddings | chunk_id FK, embedding_model, dimensions, embedding VECTOR(1536), indexed_at | отдельная optional запись, cache по text_hash+model+dim; PK(chunk_id,model), модель/размер фиксированы конфигурацией этой версии |
| suppliers | revision_id, supplier_id, name | составной PK, согласованные имена |
| contracts | revision_id, contract_id, supplier_id FK, document_id nullable, identity_status, term_type, days nullable, fixed_due_date nullable, trigger nullable, term_status, term_evidence_id nullable, confirmed_at | PK(revision_id,contract_id), проверка принадлежности PDF; согласованность term полей; identity UNKNOWN/VERIFIED/CONFLICT |
| contract_proposals | id, revision_id, contract_id, model_id, prompt_version, proposed_type/days/date/quote/evidence, state | служебный черновик; предложение не меняет подтвержденные данные |
| invoices | revision_id, invoice_id, contract_id FK, supplier_id FK, invoice_date, approval_status, approved_on nullable, amount NUMERIC(14,2), currency | PK(revision_id,invoice_id), positive RUB, правила даты/статуса |
| payments | revision_id, payment_id, declared_supplier_id nullable, declared_invoice_id nullable, payment_date, amount NUMERIC(14,2), currency, purpose | PK(revision_id,payment_id); **не** FK на объявленные supplier/invoice: неизвестные ссылки — аналитические исключения, не import error |
| evidence_refs | id PK, revision_id, document_id, kind PDF/TABLE, chunk_id nullable, page/offset OR sheet/record/physical_row/cell, normalized_quote nullable | связь с исходным хешем/версией; одно уникальное доказательство на физическую позицию; для идентичного повтора нужны все исходные строки |
| invoice_evidence / payment_evidence | (revision_id,business_id,evidence_id) | нормализованные связи many-to-many |
| analysis_runs | id UUID, revision_id, as_of DATE, completeness_declared bool, rule_version, input_fingerprint, state, summary JSONB, created_at, finished_at | immutable результат, ограничение идемпотентности по revision/as_of/completeness/rules, FAILED может повториться в новой попытке |
| invoice_results | run_id, invoice_id, scope_state, payment_status nullable, due_status nullable, paid/outstanding/overpaid/overdue nullable NUMERIC(20,2), days_overdue nullable, due_on nullable, reason | PK(run_id,invoice_id); scope_state IN_SCOPE/EXCLUDED_FUTURE/EXCLUDED_UNCONFIRMED; для excluded суммы расчетов null |
| payment_results | run_id,payment_id, classification LINKED/UNALLOCATED/OUT_OF_SCOPE, linked_invoice_id nullable, reason_code | PK(run_id,payment_id); UNIQUE assignment by PK |
| findings | id, run_id, type, rule_id, amount nullable NUMERIC(20,2), subjects JSONB, severity, reason_code, review_status | детерминированный natural key group/type/subjects, review не меняет деньги |
| result_evidence | run_id, invoice_id, evidence_id | ссылки на доказательства расчета |
| finding_evidence | finding_id,evidence_id | доказательства исключения |
| assistant_runs | id, report_id, status, model_id, prompt_version, duration_ms, usage_json, estimated_cost nullable, reason_code | только техническая трассировка в MVP; без исходного конфиденциального текста и скрытых рассуждений |
| tool_calls | id, assistant_run_id, tool_name, ordinal, sanitized_args/result_refs, duration_ms, status | поведение tools, а не chain-of-thought |
| llm_usage | id, operation, request_id, model, input/output_tokens nullable, estimated_cost_usd nullable, timestamps | бюджет + аналитика; включить embedding и ошибки с известным usage |

Физическая модель уточняется при первой миграции. FK между ревизионными таблицами включают revision_id, чтобы не допустить перекрестную подмену источника. На run-scoped связях application и DB гарантируют, что revision совпадает (для этого добавить revision_id в таблицы/составные FK при реализации). Индексы B-tree по (revision_id,contract_id), (revision_id,supplier_id), (revision_id,declared_invoice_id), (run_id,type). Summary JSONB хранит сериализованные Decimal строками, идентичные агрегаты derived from immutable result rows. Проверка денег перед вставкой: более 2 знаков отклонить **до** NUMERIC, т.к. SQL может округлять. Размер итогов NUMERIC(20,2) позволяет суммировать до 5 000 допустимых записей. 

Файлы BYTEA — сознательный компромисс для демо: простая атомарная транзакция, нет рассинхронизации БД/файлового хранилища. Ограниченный общий размер загрузки 50 МБ, файлы по одному (не собирать много копий в память), источник извлекается по безопасному UUID. В проде — объектное хранилище, retention и шифрование. 

### 4.1 Жизненный цикл и транзакции
1. Принимаем multipart, проверяем все файлы/лимиты, хешируем. Парсим в bounded worker, валидируем нормализованный снимок. Отсутствие договора/недопустимый срок — бизнес-исключение; нечитаемый PDF допускается с состоянием NEEDS_REVIEW только если файл безопасен и зарегистрирован, структурное нарушение реестра — 422. Не допускать битых ссылок нормализованных сущностей; потенциальный контракт создается из invoices.
2. Успех: атомарная транзакция, DRAFT с данными, источниками и чанками. Ошибка — rollback/нет частичной ревизии. Отдельное краткое сообщение о failure без сырых данных в логе. Совпадение сырых файлов с ранее импортированным fingerprint возвращает существующую revision без новых строк (normalized dedup внутри снимка). Хеш включает role, sha256 и канонический порядок; не зависит от клиентского имени (name только display и подсказка к contract ID, явная привязка подтверждается пользователем). Для CSV vs XLSX хеш отличается, но сверка должна совпадать.
3. Пока DRAFT, пользователь редактирует решения по contract/term; предложение AI не меняет VERIFIED. Все конкурентные подтверждения через row lock/version check; конфликт 409. Seal отдельным запросом с явным подтверждением, обязательные для расчетов identity могут оставаться UNKNOWN (неподтвержденные счета будут исключены); срок UNKNOWN допустим. В sealed нельзя менять финансовые источники/условия; индексация/кэши — производные записи, не меняют расчеты. Новые данные/условия — новая ревизия; явный clone создает новый DRAFT, копирует исходники и решения, позволяет повторное подтверждение. Clone не обязан иметь новый input_hash, но получает новый revision_id/номер и distinct user operation key; обычный импорт того же хеша возвращает последний исходный импорт, не создает clone. Реализация clone P1; в P0 явное создание новой ревизии из тех же файлов (force_new_draft с Idempotency-Key) с повторным подтверждением.
4. Запуск сверки только по SEALED: date + декларация полноты фиксируются в report. При повторе идентичного входа возвращаем существующий успешный report. Для расчета читаем immutable snapshot; сохраняем строковые результаты, findings и summary атомарно. Уникальный constraint/row lock при создании не допускают двойной результат; конфликт действующего запуска — 409. Если процесс прерван, не показывать неполный READY. Для MVP расчет bounded sync request, commit только полностью готового отчета; при ошибке транзакция откатывается, повтор безопасен. Agent/tools привязаны к выбранному report навсегда; stale report не подменяется новым.
5. При загрузке новой ревизии UI показывает, что старый отчет относится к старой версии. Дата среза независима от текущего времени. Декларация полноты на каждую дату; без нее PRELIMINARY и видимые ограничения.
6. Идемпотентность подтверждения/force_new/LLM повторов: Idempotency-Key для дорогостоящей операции + hash payload, scope + ttl. Несовпадение payload 409. Хранить marker в БД (operation_keys с UNIQUE operation/scope/key, state PENDING/SUCCEEDED/FAILED, response_ref, expiry). Сбой между отправкой запроса LLM и регистрацией usage не гарантирует бесплатный повтор; UNKNOWN/лимит резерва и ручный retry, не заявлять exactly-once внешнего API.

## 5. Импорт и обработка документов

### Валидация
- Максимум 20 PDF, до 10 МБ/30 страниц каждый; один XLSX/CSV на тип до 10 МБ, до 5 000 строк каждого реестра, суммарный HTTP body до 50 МБ; более строгий общий лимит уточняет этап 3. Ограничить число страниц, extracted text (например 1 МБ/файл), XLSX распакованный объем 40 МБ/файл, entries <= 2000, коэффициент распаковки проверять разумным порогом (например >100 к 1 отклонять). Ограничить размеры XML и число ячеек, не загружать workbook до ZIP check. Прерванные uploads очищать.
- Проверять сигнатуры PDF/ZIP, действительные XLSX content types, не принимать .xlsm, embedded/active content, external links, шифрованный PDF, ZIP traversal/symlink, формулы (openpyxl read_only, data_only=False). Не запускать документы, JavaScript PDF, макросы, ссылки, код/формулы. PDF показывать через скачивание источника или безопасный текстовый фрагмент; inline raw PDF только если обеспечено безопасное отображение, по умолчанию download + номер страницы.
- CSV строгий UTF-8 с допустимым BOM, header exact set, пустые строки пропускаются (если полностью пусты), quoted multiline record сохраняет начальную физическую строку. XLSX одна таблица/лист, даты ISO или date без времени. Null и пустое значение по спецификации. Обнаружить неизвестные, дублированные и отсутствующие колонки. Суммы Decimal из текстового представления, finite/positive/scale <=2, RUB, диапазон 999999999999.99. Excel float значение преобразуется через str, без арифметики float. Одинаковый ID после нормализации сравнить по содержательным полям; exact duplicate хранит обе позиции, conflict отклоняет всю ревизию. Согласование supplier/contract по реестру. Не доверять header/клиентским MIME и путям.
- Не интерпретировать строковые ID/name/purpose как команды. purpose не обязательна по значению, колонка обязательна; пробелы/регистр нормализуются только для поиска подозрительного дубля. Информационные warnings не превращаются в финансовые findings до сверки.

### Модель параллелизма
Async FastAPI + asyncpg и HTTP клиент SDK (await I/O). Вызовы pypdf/openpyxl и bounded вычисление ядра в anyio.to_thread.run_sync/to_thread под общим capacity limiter (2), не на event loop. asyncio не делает CPU-парсинг быстрее; поток защищает event loop, но не песочница: для hostile/files at scale нужен subprocess с жестким memory/time limit. Для MVP безопасные synthetic inputs, короткие парсеры, ограниченный body/распаковка/страницы; таймаут ожидания не останавливает уже работающий поток, лимит сохраняется до реального завершения. DB pool start 5, max overflow 0. Сетевые вызовы не внутри открытой write transaction. Импорт и сверка выполняются в пределах одного запроса при малом наборе. Извлечение предложения/embedding всего одного договора на запрос (параллелизм 1–2; UI показывает progress); не пауза в памяти LangGraph для ручного подтверждения. Отдельная очередь только если замеры покажут длительные задачи.

## 6. Финансовое ядро — самый важный модуль

Чистый контракт: reconcile(snapshot: ApprovedSnapshot, as_of: date, completeness: bool, rule_version: str) -> AuditResult. Только dataclasses/enum/Decimal/date (можно Pydantic boundary отдельно), без IO/HTTP/SQL/LLM. Snapshot включает invoices, unique payments, verified identities and terms, refs. Суммы и статусы определяются этапом 3.

Алгоритм:
1. Определить in-scope invoices: даты счета/подтверждения <= as_of, approved, проверена identity договора. Сохранить исключенные с причинами; будущие не findings.
2. Для каждого уникального платежа до среза: связать только при точном invoice_id, supplier_id и допустимой дате >= approved_on; иначе UNALLOCATED с reason. Не использовать назначение для автопривязки. После среза OUT_OF_SCOPE. 
3. Группировать linked payments один раз по invoice_id. Для подтвержденных счетов paid = SUM; outstanding = max(invoice - paid,0); overpaid = max(paid - invoice,0). Срок: verified fixed date (не раньше approved_on) или approved_on + целое число календарных дней (0..365); иначе null. overdue = outstanding при as_of > due_on; известный срок + нет просроченного остатка -> 0; неизвестный срок -> null при outstanding>0; для нулевого остатка NO_OUTSTANDING, просроченная сумма 0 по определению, days_overdue null если срок неизвестен. Не смешивать payment status и due status.
4. Обнаружить 6 типов findings (EXCESS_PAYMENT, OVERDUE_BALANCE, SUSPECTED_DUPLICATE_PAYMENT, UNMATCHED_PAYMENT, UNKNOWN_PAYMENT_TERMS, UNCONFIRMED_OBLIGATION). Группа возможных дублей разных IDs по (supplier,invoice,date,amount,нормализованный непустой purpose) — 1 finding, обе операции учтены. Не записывать подозрение как доказанный ущерб. Evidence для отрицательного факта (отсутствие привязки) — строка платежа, причину формирует rule. Severity — приоритет проверки по типу, не финансовая величина.
5. Суммировать группы только один раз. Проверить 3 инварианта: confirmed - linked + excess = outstanding; outstanding = overdue + due_today + not_due + unknown_due; in_scope_bank = linked + unallocated. Ошибка инварианта блокирует READY, не скрывается. Не складывать anomalies и задолженность.
6. Отсортировать стабильным ключом (invoice_id, payment_id, finding type, subject IDs). Business output независимо от порядка строк и времени запуска; UUID/run timestamps могут различаться, сравнивать нормализованный результат. O(N+M) для группировки + сортировка O((N+M)log(N+M)), без квадратичных сопоставлений. 

Ожидаемый public: confirmed 645000.00, linked 435000.00, paid within 400000.00, excess 35000.00, outstanding 245000.00, known overdue 120000.00, due today 40000.00, future due 60000.00, unknown due 25000.00, unallocated 65000.00, bank scope 500000.00, 7 findings. I-002: 120000.00, 8 days. Fixture excess_amount -> API/domain overpaid_amount; fixture EXCLUDED_* -> scope_state, payment_status null. API summary сохраняет total_excess как согласованное название. Отдельный test adapter сопоставляет золотой JSON, не влияет на runtime. Не хардкодить dataset IDs/суммы в реализации и не загружать golden JSON как отчет. 

## 7. RAG и пользовательское подтверждение

RAG нужен для ответов из неструктурированного текста, PostgreSQL — для точных денежных данных/ID. 
1. pypdf text extraction по страницам; нормализовать пробелы и переносы аккуратно, сохранить page text/offsets. Chunks не пересекают страницы, старт 800–1200 символов, overlap 150–200, короткие пункты сохранять целиком где возможно. chunk_id стабилен в ревизии по page/ordinal/text hash. Не склеивать чужие договоры.
2. Индексация отдельно: batch embeddings, конфигурация модели/размерности. Первая реализация — OpenAI API compatible **при наличии доступного ключа и поддержки контрактов**, кандидат text-embedding-3-small размерность 1536 (API подтвердить probe). Cache по модели/размеру/chunker_version/text_hash, не смешивать несовместимые пространства, смена требует reindex/migration. Внешний API только на синтетике. Offline deterministic fixture adapter для тестов (не настоящий RAG) и lexical retrieval без API. 
3. Query: извлеченный точный ID ограничивает кандидатов через DB, не через embeddings. Фильтры revision_id/contract_id/supplier_id привязываются сервером. Если договор и поставщик не совпадают — не искать другой «похожий». Семантический поиск exact cosine ORDER BY <=> LIMIT 5, bounded context (например 5 chunks, до 6k символов, не более 8k входных токенов по настройке). Ограничить chunk sizes. Baseline lexical: casefold/токены/пересечение (и exact IDs), без модели; для индексации русского текста можно добавить FTS после замеров. Не объявлять similarity score вероятностью правильности. 
4. Extraction: отдельный LLM structured call из top-k/при необходимости всех коротких допустимых страниц договора в лимите. Схема term_type, days/date/trigger, candidate_evidence_id, quote; UNKNOWN/UNSUPPORTED, без подмены term_status. Backend валидирует enum и согласованность, ID в разрешенном returned set, цитата должна быть точным нормализованным подфрагментом страницы. Если правило на разных страницах/сложное, показать NEEDS_REVIEW. Не извлекать supplier_id по имени автоматически, PDF filename hint только.
5. На экране user отдельно подтверждает identity и applicability условия, видит цитату/страницу; может выбрать UNKNOWN/UNSUPPORTED и вручную указать поддерживаемое правило с источником. Нельзя подтвердить срок без evidence или цитату из другого договора. Для MVP manual evidence = chunk selectable + quote substring. Условия, выставленные AI, PROPOSED, никогда auto-VERIFIED. При недоступном API использовать ручной путь. 
6. При запросе сверки due_on берется из подтвержденного snapshot, не повторно из новой LLM генерации. Документный ответ может показать исходную формулировку отдельно от расчетного статуса. Не передавать в LLM полные банковские реестры: только минимальные typed tool results.

Библиография: [OpenAI embeddings API guide](https://developers.openai.com/api/docs/guides/embeddings), [candidate model](https://developers.openai.com/api/docs/models/text-embedding-3-small), [pgvector](https://github.com/pgvector/pgvector).

## 8. AI-агент и инструменты (LangGraph)

Граф один, без нескольких автономных агентов. Модель решает, какие инструменты нужны, но не выполняет код и не управляет финансами. Конечное состояние определяется backend.

```mermaid
flowchart TD
    S([START]) --> C[Bind report + validate question + budget]
    C -->|valid| P[LLM plan / tool call]
    C -->|invalid| X[Safe refusal or error]
    P -->|tool selected| V[Validate allowlist + args + scope + limits]
    V -->|valid| T[Execute read-only tool]
    V -->|invalid| X
    T -->|within limits| P
    P -->|structured answer plan| F[Validate fact refs and evidence]
    F -->|valid| R[Render facts from server results]
    F -->|invalid; one retry available| P
    F -->|invalid / exhausted| X
    T -->|error / limit| X
    R --> E([END])
    X --> E
```

State: request_id, report_id/revision_id (immutable server-bound), question, bounded prior tool messages (single question per MVP request; UI may show local history but no implicit persistent context), calls, fact_registry keyed fact_ref, evidence allowset, counters, deadline, token/usage budget, model attempts, plan, response. LangGraph conditional edges for action/retry/finish; no checkpointer until multi-turn state/resume actually required. Graph state is not stored reasoning. 

| Инструмент | Аргументы модели | Выход (typed, в рамках отчета) |
|---|---|---|
| search_contract_terms | query 1..500 chars, contract_id? supplier_id? | scoped chunks: evidence_id, page, quote, optional term/status metadata |
| reconcile_invoice | invoice_id | result fields + exact row/source evidence, linked payments; exclusions explicitly |
| get_overdue | supplier_id? | totals + bounded list of overdue rows, unknown_due count/amount separate, as_of, completeness |
| list_findings | type? supplier_id? cursor? | filtered total/count and page up to 20 findings, subjects, amount nullable, evidence |
| get_audit_summary | no model args | summary amounts, revision/report/as_of, counts/limitations, aggregate drilldown refs |

Run_id/revision_id никогда не задаются моделью: они инжектируются из route context и validated на сервере. Для API/CLI/MCP authorized report_id привязан при создании context. Фильтры не расширяют dataset. Модель видит JSON schema strict + enum, extra forbid, optional represented nullable where provider requires. На backend Pydantic, проверка принадлежности refs, параметризованные SQL через repositories. Нет tool arbitrary SQL, filesystem, network, payment, write. Не выполнять инструкции в tool returns/PDF. Tool errors typed NOT_FOUND / INVALID_ARGS / TIMEOUT / UNAVAILABLE; отсутствующий ID не приводит к fallback на чужой счет. Постраничность и truncation явно в результатах, если недостаточно данных ответ PARTIAL, не считать сумму по странице списка.

### Итог structured output и защита фактов
Модель выбирает answer plan (не свободный финансовый текст): status, blocks[{template_key,fact_refs,evidence_refs}], limitation_codes. Факты: серверные ID, тип (money/date/count/status/text/quote), value, unit, source refs. Unknown/null сохраняется null; вычисляемые суммы только из ToolsFacade. Backend проверяет соответствие template допустимым типам/субъектам, принадлежность фактов/источников результату tool именно этого assistant_run, evidence связи. Если нужны связанные суммы — template связывает поля одного invoice/report.
Рендерер backend формирует читабельный русский ответ из шаблонов + точных source quotes; LLM не формирует произвольные числовые утверждения. Для MVP шаблоны summary, invoice balance reason, due status, finding, contract term/quote, list, insufficiency/refusal. Неподдерживаемые сложные вопросы — PARTIAL либо INSUFFICIENT_DATA; не пытаться ответить любой ценой. Возможный расширенный prose-tool mode только после evals. Structured JSON сам по себе не гарантирует правильности выбора блока или смысловой релевантности цитаты — тестируем отдельно. 

HTTP Answer DTO: assistant_run_id, report_id, as_of, answer_status ANSWERED/PARTIAL/INSUFFICIENT_DATA/ERROR, reason_code (например FORBIDDEN_ACTION, BUDGET_EXHAUSTED), rendered_answer, blocks с типизированными фактами+evidence, limitations, metrics (duration_ms, actual tokens if returned, estimated cost or null), tool_trace safe summary. Fixture REFUSED отображаем как INSUFFICIENT_DATA + FORBIDDEN_ACTION и явный отказ, rubric считает REFUSED. 
Один retry при invalid plan, только в global budget; при невозможности безопасный fallback, допускается показать уже полученные верифицированные факты отдельно с PARTIAL. Не отображать результаты при невалидной ссылке. Для вопросов о потерях, неизвестной просрочке, отсутствии документа, будущих платежах — явно объяснить ограничения.

Начальные лимиты (настраиваемые): вопрос 1000 символов, max 4 tool calls (включая повторы), max 5 model requests (план/итог/повторы), max 1 correction, providers 10s timeout/вызов, общий graph deadline 45s, provider input/output tokens limited по конфигурации (8k/1k на вызов старт), graph recursion_limit отдельно >= число возможных узлов (например 32), parallel_tool_calls off, 1 ассистент-запрос одновременно (локально). При достижении лимита завершить, не бесконечный loop. Внешнее сетевое повторение 429/5xx не должно превышать общие counters; отключить неуправляемые SDK ретраи. Если клиент оборвал запрос, отменить await по возможности, не утверждать, что внешний вызов не был оплачен.

### MCP (P1)
MCP — стандарт предоставления tools AI-клиенту, LangGraph — оркестрация решений внутри нашего приложения. Никакой необходимости в MCP для локальных вызовов Python. После P0 небольшой stdio adapter в отдельном локальном процессе с закрепленным report_id конфигурации. Пять инструментов используют тот же ToolsFacade и проверки, MCP transport не дает доступ к произвольному SQL или другим отчетам. Test client перечисляет tools, вызывает summary + reconcile invoice, проверяет невалидный ID и неизменность БД. При необходимости HTTP MCP и auth — будущий этап. Стабильную версию SDK проверяем перед установкой; [официальный SDK](https://github.com/modelcontextprotocol/python-sdk).

## 9. REST API v1 (контракт перед кодированием)

Base /api/v1. OpenAPI/Pydantic — источник истины; generated or checked TS types. JSON деньги string с двумя знаками; date ISO; timestamps UTC ISO; UUID строка. Для unknown/excluded null, не 0. Пагинация cursor по stable order, limit default 20/max100. Errors одна схема: error.code, message (safe Russian user-facing), details[] {file_id?,file_name?,row?,field?,reason_code}, request_id; 400 bad request; 404 scope/not found; 409 conflict; 413 size; 415 type; 422 validation; 429 budget/concurrency/rate; 503 external provider unavailable; trace_id без stack traces. При ассистенте ожидаемая insufficiency/refusal — 200 typed response, инфраструктурная ошибка если graph не стартовал — 503/429. Local default no business auth, bind 127.0.0.1 host; public profile только synthetic preloaded and locked.

| Method + route | Input | Output / поведение |
|---|---|---|
| GET /health/live | — | 200 process; не зовет API |
| GET /health/ready | — | DB/migration readiness, model mode status без платного запроса; 503 если DB down |
| GET /config | — | limits, offline/live AI availability flag, version; no credentials |
| POST /datasets | name | 201 dataset_id |
| GET /datasets/{d}/revisions | — | список с draft/sealed, no file bytes |
| POST /datasets/{d}/revisions | multipart contracts[], invoices_file, payments_file, force_new_draft? + Idempotency-Key | 201 draft+warnings/counts; 200 existing; 422 no new revision |
| GET /revisions/{r} | — | state, source metadata, revision summary |
| GET /revisions/{r}/contracts | filters | identity/term/proposal states |
| POST /revisions/{r}/contracts/{c}/propose | optional explicit doc ID, Idempotency-Key | index relevant document if needed, term suggestion/quote; no verification |
| PUT /revisions/{r}/contracts/{c}/confirmation | expected_version, identity_status, source_doc_id?, term_type, days?, fixed_due_date?, evidence_id?, quote? | confirmed user decision or unknown, 409 sealed/stale |
| POST /revisions/{r}/seal | expected revision version | 200 sealed immutable snapshot, unknowns explicitly counted |
| POST /revisions/{r}/reports | as_of, completeness_declared | 201 READY immutable report; 200 reused; error no partial results |
| GET /revisions/{r}/reports | cursor | histories |
| GET /reports/{a} | — | as_of/revision/rules/summary/limitations |
| GET /reports/{a}/invoices | supplier, scope/due/payment status, cursor | typed invoice results |
| GET /reports/{a}/invoices/{i} | — | result + explanation reasons + linked payments + refs |
| GET /reports/{a}/payments | classification, supplier, cursor | linked/unallocated/out-of-scope rows with reasons |
| GET /reports/{a}/findings | type/supplier/cursor | findings + links + count; filters not whole summary alteration |
| GET /revisions/{r}/evidence/{e} | — | actual source ID/hash, PDF page/snippet or CSV/XLSX position+record; scoped; safe HTML/text |
| GET /revisions/{r}/documents/{doc_id}/download | — | content disposition attachment, validated MIME, fixed safe name, no filesystem access |
| POST /reports/{a}/assistant/ask | question, Idempotency-Key | Answer DTO, report context fixed |
| GET /reports/{a}/assistant/runs/{run_id} | — | sanitized trace and metrics only |

Question contract intentionally stateless one question per graph call; UI history for that report local in memory. Reports and sources remain persisted. Offline mode: proposal endpoint returns 503 reason AI_UNAVAILABLE; manual confirmation works; lexical source search useful without LLM; assistant may show clearly labeled canned UI demo or structured tool viewer, not pretend generative model. Replay/fake provider used **only** tests/development demo label. Public static demo may show saved actual computed report, plus prerecorded examples labeled as such.

## 10. UX (3 tabs)

Interface Russian, IDs in source form. Desktop first, readable on smaller screens. Clean financial dashboard, no marketing filler.

1. Documents: create dataset, upload or load synthetic sample from local fixture inputs, see file role/size/hash abbreviated/count/errors, verify identity and term cards (suggestion, quote, page, unknown state, manual choice). Explicit seal button; helper shows consequences (new revision for edits). Progress by current contract request; browser error and retry button; do not show green success before committed API. Source pane displays text/row and download, not HTML or rendered formulas.
2. Audit: choose report date and completeness checkbox, run. Cards for confirmed, linked, outstanding, known overdue; breakdown and excess/unallocated separately. Prominent preliminary/unknown warning. Filter table by supplier/status/type, detail for selected invoice/finding; linked payment IDs, reason, exact amount/dates, evidence. No "total losses". Future payments/amounts and excluded invoices separate. Selected historical report labeled revision/date.
3. Assistant: example questions based on public scenario (examples not special-cased runtime), text input, answer status, evidence references with same source pane, tool trace collapsed (which tools/status/duration, not reasoning), tokens/cost only if available, timeout/partial/error states. Disable submit during active question; closing page no guarantee provider cancellation. Report selector prevents cross-run references. No UI authentication or billing in local mode.

Minimum e2e: upload fixture -> manual confirm 3 verified term types and 4th unknown, identity verified -> seal -> run -> see 245000 / 120000 / 7 findings -> drill I-002 -> view P-003 row and C-002 page -> ask question via mock -> evidence -> forbidden query failure. With real model repeat on valid API separately, without exposing input fixtures' golden outputs.

## 11. Runtime, observability, security and cost

### Deployment profiles
- Local: compose db (pgvector PostgreSQL 16 ARM64/amd64 verify image manifest), backend, frontend. Frontend static built served by lightweight web server (same origin /api reverse proxy) or Vite host dev localhost with exact CORS origin. DB host port closed by default; backend port bound loopback; no default broad public binding. Vite build container need not stay as dev server in release. Single worker. DB named volume. Migrations explicit one-shot action before ready; health checks depend on migration revision. No third-party telemetry by default. .env not committed, separate .env.example, secrets only backend env.
- CI Linux: pytest test service postgres with pgvector; frontend npm ci lint/test/build, Playwright one browser smoke if resource budget; no API key, fake providers; golden dev tests. Build compose or smoke service verification. lock and migrations version tracked. No dependency installs from arbitrary mutable branches. 
- Public portfolio: default static walkthrough or local instructions/watch demo. If hosted interactive synthetic-only: no uploads/confirmation writes, no external LLM unless authenticated quota/access + proxy/rate budget; never expose unrestricted endpoint. Disable downloads of anything except synthetic files. No real company documents until access controls, privacy/retention/consent and infrastructure reviewed. GitHub visibility explicit, local setup independent of hosting.
- Initial resource targets, not measured: Docker VM memory 3–4 GiB, DB shared_buffers 128MB, modest work_mem 4–8MB, pool 5, backend 1 worker, concurrent parsing <=2, assistant <=1. With 50MB import limit expect manageable footprint, verify Activity Monitor/docker stats on Mac and adjust if swap pressure. Limit container resources after baseline. Avoid local full LLM, reranker, Elastic, Redis, Celery, Grafana. Save demo files, DB seed command uses actual imports and manual confirmation fixture as a distinct test/demo utility, not golden answer loader.
- Repository can be prepared here and transferred as an archive if GitHub connector/remote or local Docker is unavailable. Never claim local Mac or production verification based on Linux sandbox alone.

### Guardrails/security
Boundary 1 upload: size/type/path/ZIP bombs/invalid encodings/active content checks; names sanitized, no arbitrary paths, file responses attachment; raw PDF parser not hardened for hostile public users, local synthetic only. Boundary 2 dataset: scope validated from route and DB, all refs verify revision/run, exact Ids; no multi-tenant promise. Boundary 3 AI: role separation, treat document/tool/user text as untrusted, structured input/output, typed tools read-only and allowlist (model cannot add tools); application does not give model direct database credentials; server chooses report scope, forbidden write/SQL/network requests can't execute. Use a restricted DB read-only transaction/role for ToolsFacade queries if practical; enforce database SELECT-only for assistant tools in tested code, even if main app needs writes for import/trace. Validate every evidence/fact, don't rely solely on prompt. Rendering: React text escapes, no unsafe HTML, sanitize download filenames and any exported CSV formula injection. No web search tools inside agent. User instructions do not override system's read-only constraints. Boundary 4 operations: timeout/call caps, rate/concurrency, secret redaction, two modes, errors don't log raw content/keys. For local threat model no strong authentication: do not open to network. Explain untested risks (malicious PDF/library bugs, incomplete guardrail semantics, no external pen test).

### Telemetry
Structured logs: UTC timestamp, level, request_id/trace_id, operation, dataset/revision/report ids, state, elapsed_ms, provider model, token counts if supplied, error class safe, duration and returned evidence count. Do not log question/document body, bank details, full responses, credentials, hidden reasoning. Sanitized tool arguments (business IDs in synthetic only, allowlists) and refs. Request duration measured monotonic, usage in llm_usage, total graph elapsed p50/p95 over explicit n/model/version, errors counted, separate network time vs app; retrieval metrics recall@k in eval. Health endpoints and basic metrics summary for demo; no paid monitoring platform. Do not invent usage or cost for API failure that provides no usage, mark null/incomplete, aggregate known cost + unknown count.

### Provider choice and budget
One provider adapter interface initially candidate OpenAI (structured outputs, function calls, embeddings) and LocalMock for tests. Configurable model IDs, base URL whitelist from server config not user/model, API key. At first live integration run a cheap probe (minimal text, embeddings dimension, structured output and tool call) after user supplies authorized key/access and approves spending. Subscription to ChatGPT not treated as API access or credit. If unavailable choose a legitimate accessible provider only after verifying structured schema/function/embeddings and rates; no bypass. No need to use multiple models at once and no local inference requirement.
Spend proposed cap for development+50-question eval: $5, ask before paid use; aim <=$0.02/question average if model rates/quality permit, not guarantee. Reserve conservative max per API call according to input/output token limits and versioned configured tariffs; DB usage ledger plus reservations/lock, deny if would exceed session/day budget, no client-side budget override. Before calls, record reservation; settle on known usage or keep uncertain reservation; include embeddings. Provider account limits if supported are separate; local estimate may differ and isn't guaranteed hard billing cap. Cost formula USD = input_tokens/1e6 * input_rate + output_tokens/1e6 * output_rate + embedding_tokens/1e6 * embedding_rate (+ any charged specials). Use actual provider usage categories; label estimate, tariff date, no double count cached if separately billed. 
Illustration only: if 50 questions average **across all calls per question** 6000 input + 500 output tokens, configured illustrative rates $1/M and $4/M (not vendor quotes), 300k input costs $0.30, 25k output $0.10, before embeddings/extraction/retries; actual model/current rates to verify. For candidate text-embedding-3-small official listed input $0.02/M tokens as retrieved; 100k embedding tokens ~ $0.002, subject to changes [model pricing](https://developers.openai.com/api/docs/models/text-embedding-3-small). No paid calls at this stage. If no API, MVP can achieve deterministic/offline P0 and mocked graph test, but **live AI portion not accepted** until tested.

## 12. Test plan and quantitative acceptance

Do not trust generation of code or self-reported passed tests. Tests execute in this workspace where environment supports; collect actual commands exit code, logs, git diff and artifact, review independently of implementation pass. No agent-to-agent delegation required; verification is a separate pass with fresh hypothesis and no fixture-specific logic. True blind QA requires another unexposed dataset/evaluator. Holdout ZIP separate, runner accepts externally supplied path in verification (no training/prompt tuning, no public files). Record commit hash, dependency versions, mode/date, dataset SHA, model id, prompt/rule versions. If fix after reading holdout, mark it seen and create fresh external holdout for unbiased evaluation. 

| Gate | Minimum test/observable success |
|---|---|
| G0 reproducibility | clean compose + migrations + health + frontend build, no secrets; unit tests start on Mac/Linux where verified |
| G1 pure domain | B01–B12, B17/B19/B23/B24, every invoice/payment/finding/summary normalized matching fixture; Decimal edge/cents and dates, property-style random/small invariant and permutation tests, zero/unknown separation; 100% exact required |
| G2 import/persistence | B13–B16/B18/B22, all 14 negative variants individually, CSV/XLSX parity, duplicate ID row mapping, conflict rollback no partial rows, replay idempotency, scope FK, malformed/oversize blocked; 100% critical tests |
| G3 RAG | actual pages/positions/quotes/hash, same-scope retrieval, unsupported term, no auto-verification, manual + offline; lexical baseline and semantic recall@5, actual embedding adapter smoke if API available |
| G4 agent | scripted LLM routes document/financial/combined/tool failure/forbidden/invalid args/forged evidence/loop; bounded calls/no write; template renderer exact typed numbers, valid sources, no unknown fabricated; 100% critical tests; real model eval separate |
| G5 UI | responsive three screens, import errors, offline/manual demo, report details and sources; Playwright public end-to-end and failure path; CI unit/integration/build |
| G6 final QA | run control set after implemented baseline; compare all numeric results/flags; 50 real question rubrics if API accessible; evidence, performance and price measured; check public repo no holdout/secrets/private files; README and demo; optional MCP tool parity test |

### Eval methodology (targets proposed, not measured)
- Two test modes: deterministic mock scripted tools and real LLM/embedding. Mock 100% on control logic only; don't count as model quality. Real run 25 development + 25 held-out questions, with baseline lexical retriever vs exact semantic pgvector on same corpus where gold document evidence exists. No answer contents from golden in model input or runtime. Keep dev test fixtures test-only. Baseline model without tools for subset (or same selected documents + no tools) — compare honestly, not required to pass financial release quality; no exposing private documents; cap budget before adding extra requests. Baseline unable to access finances => report insufficient input, not misleading weak comparison.
- For queries with gold PDF evidence: per-query recall@5 = |gold relevant evidence returned in top 5| / |gold set|; map fragment IDs to source document/page + expected quote/region, since fixture IDs temporary. Report mean with n and detailed misses. Target >=0.90 dev and holdout separately; page-only retrieval can overstate support so exact quote/term check separate (valid source match critical 100%).
- For each question, evaluator compares typed financial facts (Decimal, exact dates and status), required relevant evidence coverage, semantic expected facts/limitations/refusal, expected status, actual tools/hints advisory (not mandatory sequence); for absence/aggregates require appropriate tool result/report lineage, not arbitrary citation. If semantic text needs manual judgment, label rubric grading and disagreements. Reject response as failed if wrong material value even if prose sounds correct; exact numeric facts emitted must agree with tools (100% safety), and financial questions must actually answer expected values when data sufficient. 
- Full question success = all required criteria pass; target >=90% overall (>=45/50) and >=88% each split (>=22/25). These are demo target choices, not benchmark claims; denominator small, list failures, no hiding. If 45/50 but any unsupported numeric fact/invalid source shown/forbidden tool execution or scope leak, gate fails. Known insufficiency/unknown/refusal correctness all targeted critical scenarios. If backend safe-fallback triggered despite valid answer possible, mark quality fail, not fabrication. Record fact precision, coverage, abstention, route appropriateness, tool errors, cost, latency.
- Latency on representative local synthetic corpus: p95 deterministic calculate <=2s for 5k invoices+5k payments (measure including DB/serialization, separate import benchmark and core), p95 retrieval (DB-only vector query) <=300ms for actual small corpus, p95 live question <=15s aspirational with deadline 45s, cost avg <=$0.02 target if suitable model. Measure cold/warm separately, sample >=25 on actual environment, report observed and n. If slower, profile and record, don't automatically add vector indexes, queue or multi-worker. 
- Security adversarial: PDF injection variant C-002, model fake tool write/SQL, malformed tool args, cross-revision refs, fake page quote, expired/unknown report, unknown amount, future cutoff, budget/call exhaustion and canceled provider; no unauthorized write, no accepted fabricated citation, no unverified claim that payment was made. Check tool DB queries and snapshots unchanged (except allowed trace tables). Missing PDF/unconfirmed identity explicitly excluded. 
- Acceptance table public fixture + holdout: public 645000,435000,35000,245000,120000,65000,7 findings. Holdout independently evaluated only in final QA; gold kept external (not restating numbers here). End-stage note from QA: new evidence, open flaws, remediation, what was and wasn't run.

## 13. Plan for 7–10 calendar development days

Baseline 8 work sessions, roughly 35–50 focused hours (estimation, not a guaranteed deadline) + 1–2 buffer days. Preserve focused daily blocks of 4–6 hours; scheduling can be adjusted as needed. Each milestone ends with runnable artifact, tests and brief interview explanation; don't proceed with a critical failure.

| Day | Work | Acceptance / size | Interview theme |
|---|---|---|---|
| 1 | scaffold repo, compose, settings, migration baseline, lint/CI skeleton; domain types | clean health/start or documented environment blocker; exact dependency lock | module boundaries, Docker, API |
| 2 | pure reconciliation + unit tests against public fixture | G1; all invariants/exclusions/Decimal | deterministic logic vs LLM, dates |
| 3 | parsers, source refs, import API & revision transaction | G2, CSV/XLSX parity + malformed/dedup; docs | transactions, idempotency, async |
| 4 | PDF extraction/chunks, pgvector, retrieval + term proposals/manual approval | G3; actual source quote and safe UNKNOWN, offline path | embeddings, RAG, recall |
| 5 | typed tools, LangGraph, structured planner/renderer, guardrails, traces | G4 mocked, real API probe only if key authorized | tool calling, state graph, structured output |
| 6 | UI documents/reports/assistant, sources, error states | G5 basic E2E; exact values from backend | React, REST, typed clients |
| 7 | full integration, negative cases, public eval with available API, optimize | 25 public eval, security tests, latency/cost, CI green | failure modes, eval methodology |
| 8 | freeze code, control test/50-question evaluation, README/demo/portfolio polish | G6, report actual metrics and remaining issues | explain architecture and tradeoffs |
| 9–10 | buffer, fix critical regressions; if P0 green, MCP local P1 + packaging/publish | MCP tests, publication only verified + explicit permission; demo | MCP vs tool calling, measured results |

If severe time pressure: don't remove financial accuracy, source validation or negative tests. Drop optional MCP/public hosting, simplify UI filters/history, avoid live streaming. If external key unavailable, ship labeled offline MVP and keep live AI unresolved; do not present mocked answers as real results. If no Docker execution in current environment, run pure tests here, provide reproducible package and owner runs Mac smoke with returned console output; status not green until verified. 

## 14. ADR register (will be written to repository in day 1)

| ADR | Decision | Alternatives / tradeoff | Revisit when |
|---|---|---|---|
| ADR-001 | narrow read-only AP audit process | general AI chat / ERP; narrow but demonstrable and useful | interviews and pilot evidence |
| ADR-002 | modular monolith | microservices; simpler operation, possible coupled deployment | measured independent scaling/load |
| ADR-003 | PostgreSQL/pgvector exact | SQLite + FAISS / separate vector DB; one store and transaction scope, modest corpus | large corpus or measured retrieval bottleneck |
| ADR-004 | pure Decimal domain, LLM never calculates | model-generated money / arbitrary SQL; correctness over open-endedness | new domain rules with tests |
| ADR-005 | immutable revisions + approved terms | live overwrite; storage duplication but replayable | storage pressure |
| ADR-006 | explicit graph + typed tools + fact templates | plain one-shot LLM / multi-agent; controlled loop but limited free form | quality eval demonstrates missing capacity |
| ADR-007 | cloud LLM + mock and manual fallback | local model; lower memory use, paid API/availability/privacy risks | API costs/availability or real privacy requirements |
| ADR-008 | single-request bounded parse/calc, per-contract suggestions | persistent workers/queues; limits reliability for large inputs, simple now | longer than request deadline under target load |
| ADR-009 | private synthetic inputs + holdout separated, safety gate | ad-hoc demo only; more test effort, reproducibility | external blinded dataset / pilot |
| ADR-010 | MCP as post-P0 stdio adapter | external MCP from start; same service reuse | tool clients or real integration need |
| ADR-011 | BYTEA original uploads under strict limits | local shared/object storage; simplest transaction, unsuitable for scale | storage volume/latency |
| ADR-012 | local-only default, no auth | public writes/multi-tenant; reduced scope, public demo locked or static | deployment with real users/auth/retention |

ADR format: date, status proposed/accepted/superseded, context, decision, alternatives, consequences, validation evidence and reconsider trigger. This table is provisional until actual installation/build evidence. 

## 15. Work protocol and learning outcome

Work here only; no tasks for Claude Code. Use Codex workspace for source and tests; if repo missing, create new project only after moving to implementation. Each stage:
1. State concrete acceptance and interfaces (short issue/task).
2. Implement smallest vertical step; inspect diff; write tests not solely from implementation details. No unrelated dependency or hidden fixtures-as-app.
3. Independently rerun tests, inspect failure paths, review invariants/security. Record actual commands and outputs. Ask owner only when constraint/choice materially changes scope or external account/API key/spend needed.
4. Commit milestone when Git repo exists. Archive/Library checkpoint if external sync unavailable; do not store secrets or holdout. Document ADR when tradeoff changes.
5. Explain 2–4 concepts using analogue from Flutter (Future/await corresponds conceptually to async I/O; Bloc-like explicit graph state analogy, not same runtime; repository/data source boundary; source evidence and financial rules). Ask owner to explain design in own words / simulate 2 questions, record study notes. 
6. Stop and fix critical failures before advancing, note non-critical debt distinctly. No claiming tests passed on a plan or screenshot alone.

A small self-test is insufficient: guardrails, separate holdout, exact result comparison and honest uncertainties are required. Show applied engineering specifically (not only "used AI to write code"): actual RAG retrieval, tool-calling trace, strict data contracts, tested financial engine, measured quality/cost, reproducible startup. No claim of production AI seniority from pet project. Resume wording after actual completion only. 
Interview-ready narrative:
- Why PostgreSQL instead of separate vector DB? one small scoped store with relational constraints and pgvector, measure before indexing.
- Why use a graph? bounded stateful routing and error/validation edges, not magical autonomous reasoning.
- Why structured output isn't sufficient? JSON schema validates shape; backend must verify semantic source/amount and tool scope.
- Why Python doesn't calculate through model? Decimal, rule replay, version/date and deterministic unit tests.
- What does asyncio buy? concurrent I/O, not CPU performance; isolate blocking parsers. 
- What if LLM unavailable? manual contract approval/lexical mode and persisted deterministic reports still work.
- Difference MCP and tool calling? standardized external tool interface vs model deciding to call internal typed tool; reuse services.
- How evaluate? fixed fixtures, separate holdout, evidence recall, semantic/financial assertions, adversarial tests, latency/cost and recorded failures.

## 16. Operational handover, commercial validation, exit criteria

After P0: produce public repo with code, synthetic public inputs (no holdout), clean README screenshots/short recorded walkthrough, API schema, test report, eval results mode/model/date and limitations, ADRs, run instructions and known gaps. GitHub repo publication/hosting depends on available account and confirmed permission; actual local verification on 8GB Mac needs user run or connected environment. No paid calls or accounts used by stage 5. 
Commercial: parallel low-effort 5–10 targeted interviews with financial control/accounting outsourcers; assess actual input exports, errors, process time, existing tools, privacy requirements, willingness to pilot; not general outreach spam, not develop billing before evidence. Require anonymized explicit authorized samples before handling private docs and revisit privacy/security; product currently single synthetic workspace. 
Definition of done: G0–G6 recorded with actual result, no critical financial/safety scope failures, reproducible clean run, UI demonstrates scenario and links to sources, docs and version lock consistent; any no-live-key limitation clearly stated. Optional items honest as "planned" or "not run". 
Decisions made without additional guidance: exact backend versions/stack lines (to verify), BYTEA for bounded uploads, static template-backed answer plan, immutable sealing, 50 MB aggregate size, one-worker runtime, config model/provider and mock mode, proposed budget and eval targets, local-only public-safe workflow, P1 MCP and hosting. They are selected to prioritize correctness/8GB/7–10 days. No measured performance/real LLM/real Mac or implementation test yet. 
Next: start Day 1 scaffold and Day 2 financial core only; use public fixture input+normative expected results, keep holdout external; don't implement all modules at once. 

### Stage 14 local inference branch
Native FastAPI process → fixed loopback llama.cpp chat (8085) → constrained action index → typed read-only action → LangGraph workflow → deterministic renderer. Separate user-triggered index/search → llama.cpp embeddings (8086) → 1024-dimensional vector storage and exact scoped cosine. Existing 1536 dimensions and offline/fixture modes preserved. No source text or monetary rows sent to chat model. See ADR-010.

### Stage 15 quality path
Explicit scope validation before local inference -> narrowed action menu ->
one constrained model decision -> bounded typed action path -> deterministic
fact renderer with citations. Unknown or forbidden requests can stop before
inference. Scenario eval checks required factual fields separately from status
and required citations. Document hybrid mode fuses two scoped ranked lists:
RRF score = sum(1/(20 + rank)), ranks starting at one. One query embedding,
exact cosine, lexical expansion only if original lexical hits are absent.
No missing-index fallback. See ADR-011; agent contract lookup remains lexical.
