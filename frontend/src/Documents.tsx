import { useState } from "react";
import { api, download } from "./api";
import type {
  BudgetStatus,
  DocumentMeta,
  EvidenceMeta,
  Metrics,
  Revision,
  SearchResult,
} from "./types";
import {
  Badge,
  Empty,
  EvidenceLinks,
  FileSummary,
  Panel,
  evidenceLabel,
  type Run,
  type OpenEvidence,
} from "./components";
export function DocumentsView({
  revision,
  run,
  busy,
  open,
  toImport,
  semanticAvailable = false,
}: {
  revision: Revision | null;
  run: Run;
  busy: boolean;
  open: OpenEvidence;
  toImport: () => void;
  semanticAvailable?: boolean;
}) {
  const [doc, setDoc] = useState<DocumentMeta | null>(null),
    [pages, setPages] = useState<EvidenceMeta[]>([]),
    [query, setQuery] = useState(""),
    [search, setSearch] = useState<SearchResult | null>(null),
    [mode, setMode] = useState<"lexical" | "semantic" | "hybrid">("lexical"),
    [indexed, setIndexed] = useState<Record<string, string>>({});
  if (!revision)
    return (
      <Empty
        title="Нет документов"
        action={
          <button className="btn primary" onClick={toImport}>
            Загрузить файлы
          </button>
        }
      >
        Источники появятся после импорта.
      </Empty>
    );
  const rid = revision.id;
  return (
    <div className="page-layout">
      <Panel
        title="Загруженные документы"
        subtitle={
          revision.documents.length + " файлов · версия " + revision.version
        }
      >
        <div className="document-list">
          {revision.documents.map((d) => (
            <div className="doc-row" key={d.id}>
              <FileSummary file={d} />
              <Badge>{d.parse_state}</Badge>
              <div className="inline wrap">
                <button
                  className="btn secondary"
                  disabled={busy}
                  onClick={() =>
                    void run("Читаем оглавление источника…", async () => {
                      setPages((await api.documentEvidence(rid, d.id)).items);
                      setDoc(d);
                    })
                  }
                >
                  Посмотреть содержимое
                </button>
                {semanticAvailable && d.role === "CONTRACT" && <button className="btn secondary" disabled={busy}
                  onClick={() => void run("Вычисляем локальные embeddings…", async () => {
                    const result = await api.indexDocument(rid, d.id);
                    setIndexed(old => ({...old, [d.id]: result.new_chunks + result.cached_chunks + " · " + result.dimensions + " изм."}));
                  })}> {indexed[d.id] ? "Индекс: " + indexed[d.id] : "Индексировать"} </button>}
                <a className="text-btn" href={download(rid, d.id)} download>
                  Скачать ↓
                </a>
              </div>
            </div>
          ))}
        </div>
      </Panel>
      {doc && (
        <Panel title={doc.name} subtitle={pages.length + " страниц / строк"}>
          <div className="inline wrap">
            {pages.map((p) => (
              <button
                key={p.id}
                className="source-chip"
                onClick={() => open(p.id)}
              >
                {evidenceLabel(p)} ↗
              </button>
            ))}
          </div>
        </Panel>
      )}
      <Panel
        title="Поиск по договорам"
        subtitle={semanticAvailable ? "Семантический и гибридный поиск требуют индексации всех договоров в выбранной области." : "Лексический поиск по фрагментам PDF, без embeddings и генерации."}
      >
        <form
          className="inline wrap"
          onSubmit={(e) => {
            e.preventDefault();
            void run("Ищем фрагменты…", async () => {
              setSearch(null);
              const s = await api.search(rid, query.trim(), mode);
              if (s.revision_id !== rid)
                throw new Error("Поиск вне текущей ревизии");
              setSearch(s);
            });
          }}
        >
          {semanticAvailable && <select aria-label="Режим поиска" disabled={busy} value={mode}
            onChange={e => {setMode(e.target.value === "hybrid" ? "hybrid" : e.target.value === "semantic" ? "semantic" : "lexical"); setSearch(null);}}>
            <option value="lexical">Лексический</option><option value="semantic">Семантический (локальный)</option><option value="hybrid">Гибридный (ключевые слова + смысл)</option>
          </select>}
          <input
            aria-label="Поиск по договорам"
            className="grow"
            placeholder="Срок оплаты C-002"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            maxLength={500}
            disabled={busy}
          />
          <button
            className="btn primary"
            type="submit"
            disabled={busy || !query.trim()}
          >
            Найти
          </button>
        </form>
        {search && (
          <div className="search-results">
            <p role="status" className="muted">
              {search.hits.length
                ? search.hits.length +
                  " фрагментов, " +
                  search.elapsed_ms +
                  " мс"
                : "Подходящих источников нет. " + (search.reason ?? "")}
            </p>
            {search.hits.map((h) => (
              <article key={h.chunk_id} className="search-hit">
                <div className="inline wrap">
                  <strong>
                    {h.file_name} · стр. {h.page}
                  </strong>
                  <Badge>
                    {h.document_binding === "VERIFIED"
                      ? "Подтверждён"
                      : "Не подтверждён"}
                  </Badge>
                </div>
                <p>{h.text}</p>
                <EvidenceLinks ids={[h.evidence_id]} open={open} />
              </article>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}
export function SystemView({ run, busy }: { run: Run; busy: boolean }) {
  const [m, setM] = useState<Metrics | null>(null);
  const [budget, setBudget] = useState<BudgetStatus | null>(null);
  return (
    <div className="page-layout">
      <Panel
        title="Метрики backend"
        subtitle="Наблюдения одного процесса; задержки последних 128 измерений, не SLA."
        action={
          <button
            className="btn secondary"
            disabled={busy}
            onClick={() =>
              void run("Получаем метрики…", async () =>
                setM(await api.metrics()),
              )
            }
          >
            Обновить метрики
          </button>
        }
      >
        {m ? (
          <>
            <div className="summary-strip">
              <div>
                <span>Ответов</span>
                <strong>{m.assistant.count}</strong>
              </div>
              <div>
                <span>Ошибок</span>
                <strong>{m.assistant.errors}</strong>
              </div>
              <div>
                <span>Повторов</span>
                <strong>{m.assistant.replays}</strong>
              </div>
              <div>
                <span>p95, мс</span>
                <strong>{m.assistant.p95_ms ?? "—"}</strong>
              </div>
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Инструмент</th>
                    <th>Вызовов</th>
                    <th>Ошибок</th>
                    <th>p50, мс</th>
                    <th>p95, мс</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(m.tools).map(([name, v]) => (
                    <tr key={name}>
                      <td>
                        <code>{name}</code>
                      </td>
                      <td>{v.count}</td>
                      <td>{v.errors}</td>
                      <td>{v.p50_ms ?? "—"}</td>
                      <td>{v.p95_ms ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <p className="muted">
            Нажмите «Обновить метрики» для актуальных счётчиков.
          </p>
        )}
      </Panel>
      <Panel title="Бюджет AI" subtitle="Реальные списания запрещены. Тестовый бюджет — условный."
        action={<button className="btn secondary" disabled={busy}
          onClick={() => void run("Проверяем бюджет…", async () => setBudget(await api.budget()))}>
          Проверить бюджет
        </button>}>
        {budget ? <>
          <div className="inline spread">
            <Badge tone={budget.blocked ? "warn" : "good"}>
              {budget.mode === "closed" ? "Live API отключён" : budget.blocked ? "Тестовый бюджет заблокирован" : "Тестовый бюджет активен"}
            </Badge>
            <strong>Фактические расходы: ${budget.actual_spend_usd}</strong>
          </div>
          {budget.mode === "simulation" && <div className="summary-strip">
            <div><span>Условный лимит, USD</span><strong>{budget.simulated_limit_usd}</strong></div>
            <div><span>Условно использовано, USD</span><strong>{budget.simulated_spent_usd}</strong></div>
            <div><span>В резерве, USD</span><strong>{budget.simulated_held_usd}</strong></div>
            <div><span>Остаток, USD</span><strong>{budget.simulated_available_usd}</strong></div>
          </div>}
        </> : <p className="muted">Получите актуальный статус разрешения и бюджета.</p>}
      </Panel>
      <p className="notice">
        MCP — отдельный локальный stdio-процесс. Метрики сбрасываются при
        перезапуске. Live LLM пока не подключена.
      </p>
    </div>
  );
}
