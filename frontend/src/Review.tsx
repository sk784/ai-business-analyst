import { useState } from "react";
import type { FormEvent } from "react";
import { api } from "./api";
import type {
  Confirmation,
  Contract,
  Evidence,
  EvidenceMeta,
  Identity,
  Revision,
  Term,
} from "./types";
import {
  Badge,
  Empty,
  EvidenceContent,
  EvidenceLinks,
  Panel,
  evidenceLabel,
  type Run,
  type OpenEvidence,
} from "./components";
import { label } from "./format";

function ContractEditor({
  c,
  revision,
  run,
  busy,
  onChange,
  open,
}: {
  c: Contract;
  revision: Revision;
  run: Run;
  busy: boolean;
  onChange: (r: Revision) => Promise<void>;
  open: OpenEvidence;
}) {
  const [identity, setIdentity] = useState<Identity>(c.identity_status);
  const [term, setTerm] = useState<Term>(c.term_type);
  const [doc, setDoc] = useState(c.source_doc_id ?? ""),
    [pages, setPages] = useState<EvidenceMeta[]>([]);
  const [ev, setEv] = useState<Evidence | null>(null),
    [evidenceId, setEvidenceId] = useState(c.evidence_ids[0] ?? "");
  const [quote, setQuote] = useState(c.quote ?? ""),
    [days, setDays] = useState(c.calendar_days?.toString() ?? ""),
    [fixed, setFixed] = useState(c.fixed_due_date ?? "");
  const verified = identity === "VERIFIED",
    sealed = revision.state === "SEALED";
  const pdfs = revision.documents.filter(
    (d) => d.role === "CONTRACT" && d.parse_state === "PARSED",
  );
  const choices = pdfs.sort(
    (a, b) =>
      Number(c.candidate_document_ids.includes(b.id)) -
      Number(c.candidate_document_ids.includes(a.id)),
  );
  const valid =
    !verified ||
    (!!doc &&
      !!evidenceId &&
      !!quote.trim() &&
      (term !== "CALENDAR_DAYS_AFTER_APPROVAL" ||
        (/^\d+$/.test(days) && Number(days) <= 365)) &&
      (term !== "FIXED_DATE" || !!fixed));
  async function loadPages(d: string) {
    setDoc(d);
    setPages([]);
    setEv(null);
    setEvidenceId("");
    setQuote("");
    if (d)
      await run("Получаем страницы…", async () =>
        setPages((await api.documentEvidence(revision.id, d)).items),
      );
  }
  async function loadEvidence(id: string) {
    setEvidenceId("");
    setEv(null);
    setQuote("");
    if (id)
      await run("Получаем текст страницы…", async () => {
        const e = await api.evidence(revision.id, id);
        if (e.document.id !== doc || e.revision_id !== revision.id)
          throw new Error("Источник вне выбранного договора");
        setEvidenceId(id);
        setEv(e);
      });
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!valid || sealed) return;
    const body: Confirmation = {
      expected_version: revision.version,
      identity_status: identity,
      term_type: verified ? term : "UNKNOWN",
      source_doc_id: verified ? doc : null,
      evidence_id: verified ? evidenceId : null,
      quote: verified ? quote.trim() : null,
      calendar_days:
        verified && term === "CALENDAR_DAYS_AFTER_APPROVAL"
          ? Number(days)
          : null,
      fixed_due_date: verified && term === "FIXED_DATE" ? fixed : null,
    };
    await run("Сохраняем подтверждение…", async () =>
      onChange(await api.confirm(revision.id, c.contract_id, body)),
    );
  }
  return (
    <Panel
      title={c.contract_id + " · " + c.supplier_id}
      subtitle="Сопоставление договора и условия оплаты подтверждает человек. Имя файла — только подсказка."
    >
      {sealed ? (
        <>
          <div className="inline">
            <Badge tone={c.identity_status === "VERIFIED" ? "good" : "warn"}>
              {label(c.identity_status)}
            </Badge>
            <Badge>{label(c.term_type)}</Badge>
          </div>
          <p>{c.quote ?? "Условие не подтверждено."}</p>
          <EvidenceLinks ids={c.evidence_ids} open={open} />
        </>
      ) : (
        <form onSubmit={save}>
          <fieldset disabled={busy} className="bare">
            <label className="field">
              PDF договора
              <select
                aria-label="PDF договора"
                value={doc}
                onChange={(e) => void loadPages(e.target.value)}
              >
                <option value="">Выберите документ</option>
                {choices.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                    {c.candidate_document_ids.includes(d.id)
                      ? " · совпадение имени"
                      : ""}
                  </option>
                ))}
              </select>
            </label>
            {doc && (
              <div className="inline wrap">
                <button
                  type="button"
                  className="btn secondary"
                  onClick={() => void loadPages(doc)}
                >
                  Загрузить страницы
                </button>
                {pages.length > 0 && (
                  <label className="field grow">
                    Страница источника
                    <select
                      aria-label="Страница источника"
                      value={evidenceId}
                      onChange={(e) => void loadEvidence(e.target.value)}
                    >
                      <option value="">Выберите страницу</option>
                      {pages.map((p) => (
                        <option key={p.id} value={p.id}>
                          {evidenceLabel(p)}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
            )}
            {ev && (
              <div className="reader">
                <div className="inline spread">
                  <Badge>{evidenceLabel(ev)}</Badge>
                  <button
                    type="button"
                    className="text-btn"
                    onClick={() => open(ev.id)}
                  >
                    Открыть источник ↗
                  </button>
                </div>
                <EvidenceContent e={ev} />
              </div>
            )}
            <label className="field">
              Идентичность договора
              <select
                aria-label="Идентичность договора"
                value={identity}
                onChange={(e) => {
                  setIdentity(e.target.value as Identity);
                  if (e.target.value !== "VERIFIED") setTerm("UNKNOWN");
                }}
              >
                <option value="UNKNOWN">Не подтверждена</option>
                <option value="VERIFIED">
                  Подтверждаю договор и поставщика
                </option>
                <option value="CONFLICT">Обнаружен конфликт</option>
              </select>
            </label>
            {verified && (
              <>
                <label className="field">
                  Точная цитата из выбранной страницы
                  <textarea
                    aria-label="Точная цитата"
                    required
                    maxLength={2000}
                    rows={3}
                    value={quote}
                    onChange={(e) => setQuote(e.target.value)}
                    placeholder="Скопируйте предложение, подтверждающее установленный срок или его отсутствие."
                  />
                </label>
                {ev?.text && ev.text.length <= 2000 && (
                  <button
                    className="text-btn"
                    type="button"
                    onClick={() => setQuote(ev.text ?? "")}
                  >
                    Вставить полный текст выбранной страницы
                  </button>
                )}
                <label className="field">
                  Тип условия
                  <select
                    aria-label="Тип условия"
                    value={term}
                    onChange={(e) => setTerm(e.target.value as Term)}
                  >
                    <option value="UNKNOWN">Неизвестно</option>
                    <option value="CALENDAR_DAYS_AFTER_APPROVAL">
                      Календарные дни с даты подтверждения
                    </option>
                    <option value="FIXED_DATE">Фиксированная дата</option>
                    <option value="UNSUPPORTED">
                      Другое / неподдерживаемое условие
                    </option>
                  </select>
                </label>
                {term === "CALENDAR_DAYS_AFTER_APPROVAL" && (
                  <label className="field">
                    Количество календарных дней
                    <input
                      aria-label="Календарные дни"
                      type="number"
                      min={0}
                      max={365}
                      step={1}
                      required
                      value={days}
                      onChange={(e) => setDays(e.target.value)}
                    />
                  </label>
                )}
                {term === "FIXED_DATE" && (
                  <label className="field">
                    Фиксированный срок
                    <input
                      aria-label="Фиксированный срок"
                      type="date"
                      required
                      value={fixed}
                      onChange={(e) => setFixed(e.target.value)}
                    />
                  </label>
                )}
                {term === "UNSUPPORTED" && (
                  <p className="notice warn">
                    Срок останется неизвестным. Банковские и рабочие дни не
                    подменяются календарными.
                  </p>
                )}
              </>
            )}
            <div className="form-foot">
              <span className="muted">Версия ревизии {revision.version}</span>
              <button className="btn primary" type="submit" disabled={!valid}>
                Сохранить подтверждение
              </button>
            </div>
          </fieldset>
        </form>
      )}
    </Panel>
  );
}
export function ReviewView({
  revision,
  contracts,
  run,
  busy,
  onChange,
  onSeal,
  open,
  refresh,
  toImport,
}: {
  revision: Revision | null;
  contracts: Contract[];
  run: Run;
  busy: boolean;
  onChange: (r: Revision) => Promise<void>;
  onSeal: () => void;
  open: OpenEvidence;
  refresh: () => Promise<void>;
  toImport: () => void;
}) {
  const [picked, setPicked] = useState(""),
    [agree, setAgree] = useState(false);
  if (!revision)
    return (
      <Empty
        title="Нет загруженной ревизии"
        action={
          <button className="btn primary" onClick={toImport}>
            Загрузить документы
          </button>
        }
      >
        Начните с импорта документов.
      </Empty>
    );
  const current =
    contracts.find((c) => c.contract_id === picked) ?? contracts[0];
  return (
    <div className="page-layout">
      <div className="summary-strip">
        <div>
          <span>Документов</span>
          <strong>{revision.documents.length}</strong>
        </div>
        <div>
          <span>Счетов</span>
          <strong>{revision.counts.invoice_unique}</strong>
        </div>
        <div>
          <span>Платежей</span>
          <strong>{revision.counts.payment_unique}</strong>
        </div>
        <div>
          <span>Идентичности договоров</span>
          <strong>
            {revision.counts.confirmed_identities} / {revision.counts.contracts}
          </strong>
        </div>
        <button
          className="btn secondary"
          disabled={busy}
          onClick={() => void run("Обновляем ревизию…", refresh)}
        >
          Обновить
        </button>
      </div>
      {revision.warnings.length > 0 && (
        <div className="notice warn">
          <strong>Предупреждения импорта</strong>
          <ul>
            {revision.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="review-layout">
        <Panel title="Договоры" subtitle="Выберите для проверки">
          <div className="contract-list">
            {contracts.map((c) => (
              <button
                disabled={busy}
                key={c.contract_id}
                className={
                  "contract-item " +
                  (current?.contract_id === c.contract_id ? "active" : "")
                }
                onClick={() => setPicked(c.contract_id)}
              >
                <div>
                  <strong>{c.contract_id}</strong>
                  <small>{c.supplier_id}</small>
                </div>
                <Badge tone={c.term_status === "VERIFIED" ? "good" : "warn"}>
                  {c.term_status === "VERIFIED"
                    ? "Готов"
                    : c.identity_status === "VERIFIED"
                      ? "Срок неизвестен"
                      : "Проверить"}
                </Badge>
              </button>
            ))}
          </div>
          {contracts.length === 0 && (
            <p className="muted">
              Договоры не найдены. Обновите ревизию или проверьте ввод.
            </p>
          )}
        </Panel>
        {current && (
          <ContractEditor
            key={revision.id + revision.version + current.contract_id}
            c={current}
            revision={revision}
            run={run}
            busy={busy}
            onChange={onChange}
            open={open}
          />
        )}
      </div>
      <Panel
        title={
          revision.state === "DRAFT" ? "Закрытие ревизии" : "Ревизия закрыта"
        }
        subtitle={
          revision.state === "DRAFT"
            ? "После закрытия изменить документы и подтверждённые условия этой ревизии нельзя. Неизвестные условия останутся неизвестными."
            : "Документы и утверждённые условия зафиксированы."
        }
      >
        {revision.state === "DRAFT" ? (
          <>
            <label className="check">
              <input
                type="checkbox"
                checked={agree}
                onChange={(e) => setAgree(e.target.checked)}
                disabled={busy}
              />
              Я проверил условия; непроверенные данные допускаются только как
              неизвестные.
            </label>
            <div className="form-foot">
              <Badge tone="warn">Черновик</Badge>
              <button
                className="btn primary"
                disabled={busy || !agree}
                onClick={onSeal}
              >
                Закрыть ревизию →
              </button>
            </div>
          </>
        ) : (
          <Badge tone="good">Закрыта</Badge>
        )}
      </Panel>
    </div>
  );
}
