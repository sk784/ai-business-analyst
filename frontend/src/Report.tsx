import { useState } from "react";
import { api } from "./api";
import type { Report, Revision } from "./types";
import {
  Badge,
  Empty,
  EvidenceLinks,
  Panel,
  type OpenEvidence,
  type Run,
} from "./components";
import {
  dateLabel,
  filterInvoices,
  label,
  money,
  type InvoiceFilter,
} from "./format";
export function ReportView({
  revision,
  report,
  date,
  setDate,
  busy,
  run,
  onReport,
  open,
  toReview,
  toAssistant,
}: {
  revision: Revision | null;
  report: Report | null;
  date: string;
  setDate: (x: string) => void;
  busy: boolean;
  run: Run;
  onReport: (r: Report) => void;
  open: OpenEvidence;
  toReview: () => void;
  toAssistant: () => void;
}) {
  const [complete, setComplete] = useState(
      report?.completeness_declared ?? false,
    ),
    [filter, setFilter] = useState<InvoiceFilter>("all"),
    [query, setQuery] = useState("");
  if (!revision || revision.state !== "SEALED")
    return (
      <Empty
        title="Сначала закройте ревизию"
        action={
          <button className="btn primary" onClick={toReview}>
            Проверить договоры
          </button>
        }
      >
        Отчёт создаётся только из зафиксированных данных.
      </Empty>
    );
  const r = report?.result;
  const rows = r ? filterInvoices(r.invoices, filter, query) : [];
  return (
    <div className="page-layout">
      <Panel
        title="Параметры отчёта"
        subtitle="Дата отсечения влияет на классификацию платежей и задолженности."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void run("Рассчитываем отчёт…", async () =>
              onReport(await api.report(revision.id, date, complete)),
            );
          }}
        >
          <fieldset disabled={busy} className="bare inline report-form wrap">
            <label className="field">
              На дату
              <input
                aria-label="Дата отчёта"
                type="date"
                required
                value={date}
                onChange={(e) => setDate(e.target.value)}
              />
            </label>
            <label className="check grow">
              <input
                type="checkbox"
                checked={complete}
                onChange={(e) => setComplete(e.target.checked)}
              />
              Подтверждаю полноту предоставленных данных
            </label>
            <button className="btn primary" type="submit">
              Рассчитать отчёт
            </button>
            <button
              className="btn secondary"
              type="button"
              onClick={() =>
                void run("Получаем сохранённые отчёты…", async () => {
                  const res = await api.reports(revision.id);
                  if (!res.items.length)
                    throw new Error("У этой ревизии пока нет отчётов");
                  const last = res.items.at(-1)!;
                  onReport(await api.getReport(last.id));
                  setDate(last.as_of);
                  setComplete(last.completeness_declared);
                })
              }
            >
              Открыть последний отчёт
            </button>
          </fieldset>
        </form>
      </Panel>
      {report && r ? (
        <>
          <div className="report-heading">
            <div>
              <div className="inline wrap">
                <h2>Финансовая сводка</h2>
                <Badge tone={r.preliminary ? "warn" : "good"}>
                  {r.preliminary ? "Предварительный" : "Полнота заявлена"}
                </Badge>
              </div>
              <p>
                На {dateLabel(report.as_of)} · рубли · правила{" "}
                {report.rule_version}
              </p>
            </div>
            <button className="btn secondary" onClick={toAssistant}>
              Объяснить с ассистентом →
            </button>
          </div>
          <div className="kpi-grid">
            {[
              {
                name: "Подтверждено к оплате",
                amount: r.summary.total_confirmed_invoices,
                caption: "Сумма подтверждённых счетов",
                tone: "neutral",
              },
              {
                name: "Сопоставлено оплат",
                amount: r.summary.total_linked_paid,
                caption: "Включая переплаты",
                tone: "neutral",
              },
              {
                name: "Остаток обязательств",
                amount: r.summary.total_outstanding,
                caption: "По предоставленным счетам",
                tone: "neutral",
              },
              {
                name: "Известная просрочка",
                amount: r.summary.total_overdue,
                caption: "Без неизвестных сроков",
                tone: "danger",
              },
            ].map((item) => (
              <div className={"kpi " + item.tone} key={item.name}>
                <span>{item.name}</span>
                <strong>{money(item.amount)}</strong>
                <small>{item.caption}</small>
              </div>
            ))}
          </div>
          <div className="detail-grid">
            <Panel
              title="Структура остатка"
              subtitle="Сроки по данным на выбранную дату"
            >
              <dl className="metric-list">
                {[
                  ["Известная просрочка", r.summary.total_overdue],
                  ["Срок сегодня", r.summary.total_due_today],
                  ["Срок не наступил", r.summary.total_not_due],
                  ["Неизвестный срок", r.summary.total_unknown_due],
                ].map(([n, v]) => (
                  <div key={n}>
                    <dt>{n}</dt>
                    <dd>{money(v)}</dd>
                  </div>
                ))}
              </dl>
            </Panel>
            <Panel
              title="Требует проверки"
              subtitle="Показатели могут пересекаться; это не суммарный убыток."
            >
              <dl className="metric-list">
                <div>
                  <dt>Переплаты</dt>
                  <dd>{money(r.summary.total_excess)}</dd>
                </div>
                <div>
                  <dt>Несопоставленные платежи</dt>
                  <dd>{money(r.summary.total_unallocated)}</dd>
                </div>
                <div>
                  <dt>Неподтверждённые счета</dt>
                  <dd>{money(r.summary.total_unconfirmed_invoices)}</dd>
                </div>
                <div>
                  <dt>Выявленных расхождений</dt>
                  <dd>{r.summary.finding_count}</dd>
                </div>
              </dl>
            </Panel>
          </div>
          {r.limitations.length > 0 && (
            <div className="notice warn">
              <strong>Ограничения расчёта</strong>
              <ul>
                {r.limitations.map((v) => (
                  <li key={v}>{label(v)}</li>
                ))}
              </ul>
            </div>
          )}
          <Panel
            title="Реестр счетов"
            subtitle={rows.length + " из " + r.invoices.length + " счетов"}
            action={<span className="muted">Значения из backend</span>}
          >
            <div className="table-controls">
              <div className="segment" role="group" aria-label="Фильтр счетов">
                {(
                  [
                    { v: "all", t: "Все" },
                    { v: "overdue", t: "Просроченные" },
                    { v: "review", t: "На проверку" },
                  ] as const
                ).map((x) => (
                  <button
                    key={x.v}
                    className={filter === x.v ? "selected" : ""}
                    aria-pressed={filter === x.v}
                    onClick={() => setFilter(x.v)}
                  >
                    {x.t}
                  </button>
                ))}
              </div>
              <input
                className="search"
                aria-label="Поиск счета"
                placeholder="Счёт / договор / поставщик"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Счёт / договор</th>
                    <th>Сумма</th>
                    <th>Оплачено</th>
                    <th>Остаток</th>
                    <th>Срок / статус</th>
                    <th>Доказательства</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((i) => (
                    <tr key={i.invoice_id}>
                      <td>
                        <strong>{i.invoice_id}</strong>
                        <small>
                          {i.contract_id} · {i.supplier_id}
                        </small>
                      </td>
                      <td>{money(i.invoice_amount)}</td>
                      <td>{money(i.paid_amount)}</td>
                      <td>{money(i.outstanding_amount)}</td>
                      <td>
                        <span>{dateLabel(i.due_on)}</span>
                        <small>
                          <Badge
                            tone={
                              i.due_status === "OVERDUE"
                                ? "danger"
                                : i.requires_review
                                  ? "warn"
                                  : "neutral"
                            }
                          >
                            {label(
                              i.scope_status === "IN_SCOPE"
                                ? i.due_status
                                : i.scope_status,
                            )}
                          </Badge>
                        </small>
                      </td>
                      <td>
                        <EvidenceLinks ids={i.evidence_ids} open={open} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!rows.length && (
                <p className="muted padded">Нет счетов по этому фильтру.</p>
              )}
            </div>
          </Panel>
          <Panel
            title="Выявленные расхождения"
            subtitle="Каждое расхождение связано с исходными строками или страницами."
          >
            {r.findings.length ? (
              <div className="finding-list">
                {r.findings.map((f, index) => (
                  <article key={f.type + index} className="finding">
                    <div>
                      <strong>{label(f.type)}</strong>
                      <p className="muted">{f.subjects.join(" · ")}</p>
                      <small>
                        {f.reason_code} · {f.rule_id}
                      </small>
                    </div>
                    <div className="finding-money">
                      <strong>
                        {f.amount === null
                          ? "Сумма не определена"
                          : money(f.amount)}
                      </strong>
                      <EvidenceLinks ids={f.evidence_ids} open={open} />
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <p className="muted">Расхождений по правилам не выявлено.</p>
            )}
          </Panel>
          <details className="panel technical">
            <summary>Идентификаторы и версия отчёта</summary>
            <dl className="values">
              <div>
                <dt>Отчёт</dt>
                <dd>{report.id}</dd>
              </div>
              <div>
                <dt>Ревизия</dt>
                <dd>{report.revision_id}</dd>
              </div>
            </dl>
          </details>
        </>
      ) : (
        <Empty title="Отчёт ещё не рассчитан">
          Укажите дату и полноту данных, затем запустите расчёт.
        </Empty>
      )}
    </div>
  );
}
