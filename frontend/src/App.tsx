import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { AssistantView, type Exchange } from "./Assistant";
import { ImportView } from "./Import";
import { ReviewView } from "./Review";
import { ReportView } from "./Report";
import { DocumentsView, SystemView } from "./Documents";
import { Badge, EvidenceDialog, type Run } from "./components";
import type { Config, Contract, Report, Revision } from "./types";
import { today } from "./format";
type Page =
  | "import"
  | "review"
  | "report"
  | "assistant"
  | "documents"
  | "system";
const navigation: {
  id: Page;
  title: string;
  icon: string;
  description: string;
}[] = [
  {
    id: "import",
    title: "Загрузка",
    icon: "↑",
    description: "Импорт счетов, платежей и договоров",
  },
  {
    id: "review",
    title: "Проверка договоров",
    icon: "✓",
    description: "Подтверждение условий оплаты и фиксация ревизии",
  },
  {
    id: "report",
    title: "Финансовый отчёт",
    icon: "▤",
    description: "Детерминированная сверка расчётов с поставщиками",
  },
  {
    id: "assistant",
    title: "Ассистент",
    icon: "✦",
    description: "Ответы на вопросы с проверяемыми источниками",
  },
  {
    id: "documents",
    title: "Документы и поиск",
    icon: "⌕",
    description: "Просмотр первичных документов и поиск по PDF",
  },
  {
    id: "system",
    title: "Состояние системы",
    icon: "◷",
    description: "Локальные метрики инструментов и ассистента",
  },
];
export default function App() {
  const [page, setPage] = useState<Page>("import"),
    [revision, setRevision] = useState<Revision | null>(null),
    [report, setReport] = useState<Report | null>(null);
  const [history, setHistory] = useState<Exchange[]>([]);
  const [contracts, setContracts] = useState<Contract[]>([]),
    [title, setTitle] = useState(""),
    [date, setDate] = useState(today);
  const [config, setConfig] = useState<Config | null>(null),
    [configError, setConfigError] = useState(false),
    [busy, setBusy] = useState(""),
    [error, setError] = useState<{
      message: string;
      code?: string;
      details?: unknown[];
    } | null>(null);
  const [evidence, setEvidence] = useState<string | null>(null),
    lock = useRef(false),
    errorAlert = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let live = true;
    api
      .config()
      .then((c) => {
        if (live) setConfig(c);
      })
      .catch(() => {
        if (live) setConfigError(true);
      });
    return () => {
      live = false;
    };
  }, []);
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [page]);
  useEffect(() => {
    if (error) errorAlert.current?.focus();
  }, [error]);
  const run: Run = async (message, task) => {
    if (lock.current) return undefined;
    lock.current = true;
    setBusy(message);
    setError(null);
    try {
      return await task();
    } catch (e) {
      if (e instanceof ApiError)
        setError({ message: e.message, code: e.code, details: e.details });
      else
        setError({
          message: e instanceof Error ? e.message : "Запрос не выполнен",
        });
      return undefined;
    } finally {
      lock.current = false;
      setBusy("");
    }
  };
  async function updateRevision(r: Revision) {
    const list = await api.contracts(r.id);
    if (list.version !== r.version || list.state !== r.state)
      throw new Error("Ревизия изменилась. Обновите её и повторите действие.");
    setRevision(r);
    setContracts(list.items);
  }
  async function imported(r: Revision, n: string, d: string) {
    // Set new scope before any further requests; never show an older report against newly loaded data.
    setReport(null);
    setHistory([]);
    setRevision(r);
    setContracts([]);
    setEvidence(null);
    setTitle(n);
    setDate(d);
    setPage("review");
    await updateRevision(r);
  }
  async function resume(id: string) {
    const r = await api.revision(id);
    await imported(r, "Ревизия " + r.id.slice(0, 8), today());
    if (r.state === "SEALED") {
      const refs = await api.reports(r.id);
      if (refs.items.length) {
        const restored = await api.getReport(refs.items.at(-1)!.id);
        acceptReport(restored, r.id);
        setDate(restored.as_of);
      }
      setPage("report");
    }
  }
  function acceptReport(r: Report, expected = revision?.id) {
    if (!expected || r.revision_id !== expected)
      throw new Error("Отчёт относится к другой ревизии");
    if (report?.id !== r.id) setHistory([]);
    setReport(r);
    setEvidence(null);
  }
  async function refresh() {
    if (revision) await updateRevision(await api.revision(revision.id));
  }
  function navigate(p: Page) {
    if (lock.current) return;
    setPage(p);
    setError(null);
    setEvidence(null);
  }
  const active = navigation.find((n) => n.id === page)!;
  const steps = [
    { id: "import" as Page, title: "Импорт", done: !!revision },
    {
      id: "review" as Page,
      title: "Проверка",
      done: revision?.state === "SEALED",
    },
    { id: "report" as Page, title: "Отчёт", done: !!report },
  ];
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">
            A<span>·</span>
          </div>
          <div>
            <strong>Business Analyst</strong>
            <span>Контроль расчётов</span>
          </div>
        </div>
        <div className="nav-caption">Рабочая область</div>
        <nav aria-label="Основная навигация">
          {navigation.map((n) => (
            <button
              key={n.id}
              className={"nav-item " + (page === n.id ? "active" : "")}
              aria-current={page === n.id ? "page" : undefined}
              disabled={!!busy}
              onClick={() => navigate(n.id)}
            >
              <span aria-hidden="true" className="nav-icon">
                {n.icon}
              </span>
              <span>{n.title}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="mode-dot">
            <span
              className={
                config ? "online" : configError ? "offline" : "pending"
              }
            />
            {config
              ? "Backend подключён"
              : configError
                ? "Backend недоступен"
                : "Подключение…"}
          </div>
          <small>
            {config?.storage === "memory_volatile"
              ? "Память · локальный режим"
              : (config?.storage ?? "Локальный прототип")}
          </small>
          <small>Версия {config?.version ?? "—"}</small>
        </div>
      </aside>
      <main className="workspace">
        <header className="topbar">
          <div>
            <div className="breadcrumb">
              Рабочая область <span> / </span>
              {active.title}
            </div>
            <h1>{active.title}</h1>
            <p>{active.description}</p>
          </div>
          <div className="top-right">
            {config?.assistant_mode === "local_llamacpp" ? (
              <Badge tone="good">Локальная Qwen · без API-расходов</Badge>
            ) : config?.assistant_mode === "budgeted_simulation" ? (
              <Badge tone="warn">Симуляция · без LLM</Badge>
            ) : config?.assistant_mode === "offline_rules" ? (
              <Badge tone="warn">Offline · без LLM</Badge>
            ) : (
              <Badge tone={configError ? "danger" : "neutral"}>
                {configError ? "Backend недоступен" : config ? "Режим не определён" : "Проверяем режим…"}
              </Badge>
            )}
            {revision && (
              <Badge tone={revision.state === "SEALED" ? "good" : "neutral"}>
                {revision.state === "SEALED" ? "Ревизия закрыта" : "Черновик"}
              </Badge>
            )}
          </div>
        </header>
        <section className="context-bar">
          <div className="context-name">
            <span className="muted">Набор данных</span>
            <strong>{title || "Не выбран"}</strong>
            {revision && (
              <code className="context-id" title={revision.id}>
                {revision.id}
              </code>
            )}
          </div>
          <div className="steps" aria-label="Этапы сверки">
            {steps.map((s, i) => (
              <button
                key={s.id}
                className={
                  (s.done ? "done " : "") + (page === s.id ? "current" : "")
                }
                disabled={!!busy}
                onClick={() => navigate(s.id)}
              >
                <span>{s.done ? "✓" : i + 1}</span>
                {s.title}
              </button>
            ))}
          </div>
        </section>
        {configError && (
          <div className="notice danger">
            <strong>FastAPI недоступен.</strong> Запустите backend на
            127.0.0.1:8000.{" "}
            <button
              className="text-btn"
              disabled={!!busy}
              onClick={() =>
                void run("Подключаемся…", async () => {
                  setConfig(await api.config());
                  setConfigError(false);
                })
              }
            >
              Повторить
            </button>
          </div>
        )}
        {error && (
          <div className="notice danger" role="alert" ref={errorAlert} tabIndex={-1}>
            <div className="inline spread">
              <strong>{error.message}</strong>
              <button
                className="ghost"
                aria-label="Закрыть ошибку"
                onClick={() => setError(null)}
              >
                ✕
              </button>
            </div>
            {error.code && <small>Код: {error.code}</small>}
            {!!error.details?.length && (
              <details>
                <summary>Детали ошибки</summary>
                <pre>{JSON.stringify(error.details, null, 2)}</pre>
              </details>
            )}
          </div>
        )}
        {busy && (
          <div className="progress" role="status">
            <span className="spinner" />
            {busy}
          </div>
        )}
        {page === "import" && (
          <ImportView
            run={run}
            busy={!!busy}
            onImported={imported}
            onResume={resume}
          />
        )}
        {page === "review" && (
          <ReviewView
            key={revision?.id ?? "none"}
            revision={revision}
            contracts={contracts}
            run={run}
            busy={!!busy}
            onChange={updateRevision}
            refresh={refresh}
            open={setEvidence}
            toImport={() => navigate("import")}
            onSeal={() =>
              void run("Закрываем ревизию…", async () => {
                if (!revision) return;
                await updateRevision(
                  await api.seal(revision.id, revision.version),
                );
                setPage("report");
              })
            }
          />
        )}
        {page === "report" && (
          <ReportView
            key={revision?.id ?? "none"}
            revision={revision}
            report={report}
            date={date}
            setDate={setDate}
            busy={!!busy}
            run={run}
            onReport={acceptReport}
            open={setEvidence}
            toReview={() => navigate("review")}
            toAssistant={() => navigate("assistant")}
          />
        )}
        {page === "assistant" && (
          <AssistantView
            mode={config?.assistant_mode}
            key={report?.id ?? "none"}
            report={report}
            busy={!!busy}
            run={run}
            open={setEvidence}
            toReport={() => navigate("report")}
            history={history}
            onAnswer={(e) => setHistory((old) => [...old, e])}
          />
        )}
        {page === "documents" && (
          <DocumentsView
            semanticAvailable={config?.semantic_search_available}
            key={revision?.id ?? "none"}
            revision={revision}
            run={run}
            busy={!!busy}
            open={setEvidence}
            toImport={() => navigate("import")}
          />
        )}
        {page === "system" && <SystemView run={run} busy={!!busy} />}
        <footer>
          AI Business Analyst · локальный прототип · финансовый контроль
        </footer>
      </main>
      {evidence && revision && (
        <EvidenceDialog
          key={revision.id + evidence}
          id={evidence}
          revisionId={revision.id}
          close={() => setEvidence(null)}
        />
      )}
    </div>
  );
}
