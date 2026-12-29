import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api, download } from "./api";
import type { DocumentMeta, Evidence, EvidenceMeta } from "./types";
import { label } from "./format";

export type Run = <T>(
  message: string,
  task: () => Promise<T>,
) => Promise<T | undefined>;
export type OpenEvidence = (id: string) => void;
export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "good" | "warn" | "danger";
}) {
  return <span className={"badge " + tone}>{children}</span>;
}
export function Empty({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="panel empty">
      <span className="empty-symbol" aria-hidden="true">
        ⌑
      </span>
      <h2>{title}</h2>
      <p>{children}</p>
      {action}
    </div>
  );
}
export function Panel({
  title,
  subtitle,
  action,
  children,
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
export function EvidenceLinks({
  ids,
  open,
}: {
  ids: string[];
  open: OpenEvidence;
}) {
  const unique = [...new Set(ids)];
  return (
    <div className="evidence-links">
      {unique.length ? (
        unique.map((id, index) => (
          <button
            type="button"
            key={id}
            className="source-chip"
            onClick={() => open(id)}
            title={id}
          >
            Источник {index + 1} ↗
          </button>
        ))
      ) : (
        <span className="muted">Нет источников</span>
      )}
    </div>
  );
}
export function evidenceLabel(e: EvidenceMeta) {
  return e.kind === "PDF"
    ? "Страница " + e.page
    : [e.sheet, e.row != null ? "Строка " + e.row : null, e.record]
        .filter(Boolean)
        .join(" · ");
}
export function EvidenceContent({ e }: { e: Evidence }) {
  return (
    <div className="evidence-content">
      {e.text !== null && <div className="quote-text">{e.text}</div>}
      {!!Object.keys(e.values).length && (
        <dl className="values">
          {Object.entries(e.values).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>
                {v == null
                  ? "Неизвестно"
                  : typeof v === "object"
                    ? JSON.stringify(v)
                    : String(v)}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
export function EvidenceDialog({
  revisionId,
  id,
  close,
}: {
  revisionId: string;
  id: string;
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [e, setE] = useState<Evidence | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
    const controller = new AbortController();
    api
      .evidence(revisionId, id, controller.signal)
      .then((result) => {
        if (result.revision_id !== revisionId || result.id !== id)
          throw new Error("Источник не соответствует выбранной ревизии");
        setE(result);
      })
      .catch((err) => {
        if (!controller.signal.aborted)
          setError(err instanceof Error ? err.message : "Источник недоступен");
      });
    return () => controller.abort();
  }, [revisionId, id]);
  return (
    <dialog
      ref={dialog}
      className="source-dialog"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (event.target === dialog.current) close();
      }}
    >
      <div className="source-dialog-inner">
        <div className="panel-head">
          <div>
            <div className="eyebrow">Первоисточник · текущая ревизия</div>
            <h2>{e?.document.name ?? "Доказательство"}</h2>
          </div>
          <button
            aria-label="Закрыть источник"
            className="ghost"
            onClick={close}
          >
            ✕
          </button>
        </div>
        {error ? (
          <p role="alert" className="notice danger">
            {error}
          </p>
        ) : e ? (
          <>
            <div className="inline">
              <Badge>{evidenceLabel(e)}</Badge>
              <a
                className="btn secondary"
                href={download(revisionId, e.document.id)}
                download
              >
                Скачать оригинал ↓
              </a>
            </div>
            <EvidenceContent e={e} />
            <details>
              <summary>Контрольная сумма SHA-256 и ID</summary>
              <code className="hash">{e.document.sha256}</code>
              <code className="hash">{e.id}</code>
            </details>
          </>
        ) : (
          <p role="status">Загружаем источник…</p>
        )}
      </div>
    </dialog>
  );
}
export function FileSummary({ file }: { file: DocumentMeta }) {
  return (
    <div className="file-summary">
      <span className="file-icon">
        {file.role === "CONTRACT" ? "PDF" : "XLS"}
      </span>
      <div>
        <strong>{file.name}</strong>
        <small>
          {label(file.role)} · {(file.byte_size / 1024).toFixed(1)} КБ
        </small>
      </div>
    </div>
  );
}
