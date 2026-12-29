import { useState } from "react";
import type { Answer, Report } from "./types";
import { api } from "./api";
import {
  Badge,
  Empty,
  EvidenceLinks,
  Panel,
  type Run,
  type OpenEvidence,
} from "./components";
import { dateLabel, label } from "./format";
export interface Exchange {
  question: string;
  answer: Answer;
}
export function AssistantView({
  report,
  mode,
  busy,
  run,
  open,
  toReport,
  history,
  onAnswer,
}: {
  report: Report | null;
  mode?: string;
  busy: boolean;
  run: Run;
  open: OpenEvidence;
  toReport: () => void;
  history: Exchange[];
  onAnswer: (e: Exchange) => void;
}) {
  const [question, setQuestion] = useState("");
  if (!report)
    return (
      <Empty
        title="Ассистенту нужен отчёт"
        action={
          <button className="btn primary" onClick={toReport}>
            Рассчитать отчёт
          </button>
        }
      >
        Инструменты не работают без выбранного зафиксированного отчёта.
      </Empty>
    );
  async function ask(text: string) {
    text = text.trim();
    if (!text || text.length > 1000 || !report) return;
    await run("Ассистент вызывает инструменты…", async () => {
      const answer = await api.ask(report.id, text, crypto.randomUUID());
      if (
        answer.report_id !== report.id ||
        answer.revision_id !== report.revision_id
      )
        throw new Error("Ответ относится к другому отчёту");
      onAnswer({ question: text, answer });
      setQuestion("");
    });
  }
  const prompts = [
    "Финансовая сводка",
    "Какая сумма просрочена?",
    "Какие расхождения выявлены?",
    "Почему I-002 просрочен и какое условие подтверждает расчёт?",
  ];
  return (
    <div className="page-layout">
      <div className="notice warn">
        <strong>{mode === "budgeted_simulation" ? "Симуляция модели · без платных запросов" : mode === "local_llamacpp" ? "Локальная Qwen · без API-расходов" : "Режим offline_rules · без LLM"}</strong>
        <p>
          {mode === "budgeted_simulation"
            ? "Транспорт возвращает тестовые решения; реальные модели не вызываются. Проверяется бюджет и работа инструментов."
            : mode === "local_llamacpp" ? "Локальная LLM выбирает разрешённые инструменты. Финансовые суммы рассчитывает Python; ответ может занять несколько минут."
            : "Ассистент распознаёт ограниченные типы вопросов и использует проверенные финансовые инструменты. Это не свободный чат с языковой моделью. Каждый запрос независим."}
        </p>
      </div>
      <Panel
        title="Ассистент по отчёту"
        subtitle={"Данные на " + dateLabel(report.as_of) + " · текущая ревизия"}
      >
        <div className="prompts">
          {prompts.map((t) => (
            <button
              className="source-chip"
              key={t}
              disabled={busy}
              onClick={() => setQuestion(t)}
            >
              {t}
            </button>
          ))}
        </div>
        <div className="chat-history" aria-live="polite">
          {!history.length && (
            <div className="chat-empty">
              <span className="empty-symbol">✦</span>
              <h3>Задайте вопрос о финансах</h3>
              <p>
                Ответ и числа будут получены из отчёта. Источники можно открыть
                напрямую.
              </p>
            </div>
          )}
          {history.map(({ question: q, answer: a }) => (
            <div className="exchange" key={a.assistant_run_id}>
              <div className="user-message">{q}</div>
              <article className="assistant-message">
                <div className="inline spread">
                  <strong>Business Analyst</strong>
                  <Badge
                    tone={a.answer_status === "ANSWERED" ? "good" : "warn"}
                  >
                    {label(a.answer_status)}
                  </Badge>
                </div>
                <div className="answer-text">{a.rendered_answer}</div>
                <EvidenceLinks
                  ids={a.blocks.flatMap((b) => b.evidence_ids)}
                  open={open}
                />
                {a.blocks.some((b) => b.evidence_truncated) && (
                  <p className="muted">
                    Часть ссылок ограничена размером ответа.
                  </p>
                )}
                <details className="trace">
                  <summary>
                    Трассировка · {a.metrics.tool_calls} вызовов ·{" "}
                    {a.metrics.duration_ms} мс
                  </summary>
                  <p>
                    Режим: {a.planner_mode} / {a.engine} · запросов модели:{" "}
                    {a.metrics.model_requests ?? "неизвестно"} · {a.reason_code}
                    {a.planner_mode === "local_llamacpp" && <> · токены: {a.metrics.input_tokens ?? "?"} вход / {a.metrics.output_tokens ?? "?"} выход</>}
                  </p>
                  {a.metrics.simulation && <p>
                    Симуляция: {a.metrics.simulation.calls} вызовов ·
                    условно использовано ${a.metrics.simulation.simulated_spent_usd} ·
                    в резерве ${a.metrics.simulation.simulated_held_usd}.
                    {!a.metrics.simulation.usage_complete && " Учёт токенов неполный."}
                  </p>}
                  {a.tool_trace.map((t, i) => (
                    <div className="trace-line" key={i}>
                      <code>{t.name}</code>
                      <Badge tone={t.status === "OK" ? "good" : "warn"}>
                        {t.status}
                      </Badge>
                      <span>
                        {t.duration_ms} мс {t.reason_code ?? ""}
                      </span>
                    </div>
                  ))}
                </details>
              </article>
            </div>
          ))}
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void ask(question);
          }}
          className="composer"
        >
          <label className="field grow">
            Ваш вопрос
            <textarea
              aria-label="Ваш вопрос"
              placeholder="Например: какой остаток по счёту I-002?"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={busy}
              rows={3}
              maxLength={1000}
            />
          </label>
          <div className="form-foot">
            <span className="muted">{question.length} / 1000</span>
            <button
              className="btn primary"
              type="submit"
              disabled={busy || !question.trim()}
            >
              Отправить →
            </button>
          </div>
        </form>
      </Panel>
    </div>
  );
}
