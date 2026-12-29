import { useState } from "react";
import type { ChangeEvent, FormEvent } from "react";
import { api } from "./api";
import { demoFiles } from "./demo";
import type { Revision } from "./types";
import type { Run } from "./components";
import { Panel } from "./components";
import { today } from "./format";
type Files = {
  invoices: File | null;
  payments: File | null;
  contracts: File[];
};
const empty: Files = { invoices: null, payments: null, contracts: [] };
const mib = 1024 * 1024;
export function ImportView({
  run,
  busy,
  onImported,
  onResume,
}: {
  run: Run;
  busy: boolean;
  onImported: (r: Revision, name: string, date: string) => Promise<void>;
  onResume: (id: string) => Promise<void>;
}) {
  const [name, setName] = useState(""),
    [files, setFiles] = useState<Files>(empty),
    [demo, setDemo] = useState(false),
    [resume, setResume] = useState(""),
    [dataset, setDataset] = useState<{ id: string; name: string } | null>(null),
    [localError, setLocalError] = useState("");
  const all = [files.invoices, files.payments, ...files.contracts].filter(
    (f): f is File => !!f,
  );
  const total = all.reduce((sum, f) => sum + f.size, 0);
  const valid =
    files.invoices &&
    files.payments &&
    files.contracts.length <= 20 &&
    total <= 50 * mib &&
    all.every((f) => f.size > 0 && f.size <= 10 * mib);
  function change(which: keyof Files, event: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(event.target.files ?? []);
    setDemo(false);
    setLocalError("");
    setFiles((old) => ({
      ...old,
      [which]: which === "contracts" ? selected : (selected[0] ?? null),
    }));
  }
  async function loadDemo() {
    await run("Загружаем учебные файлы…", async () => {
      setFiles(await demoFiles());
      setName("Учебная сверка · декабрь 2026");
      setDemo(true);
      setLocalError("");
    });
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!valid || !name.trim()) {
      setLocalError("Заполните название и выберите допустимые файлы.");
      return;
    }
    setLocalError("");
    await run("Импортируем и проверяем документы…", async () => {
      const selected =
        dataset?.name === name.trim()
          ? dataset
          : await api.createDataset(name.trim());
      setDataset(selected);
      const body = new FormData();
      body.append("invoices_file", files.invoices!);
      body.append("payments_file", files.payments!);
      files.contracts.forEach((f) => body.append("contracts", f));
      const revision = await api.upload(selected.id, body);
      await onImported(revision, selected.name, demo ? "2026-12-28" : today());
    });
  }
  return (
    <div className="page-layout">
      <div className="intro-banner">
        <div>
          <h2>Новая финансовая сверка</h2>
          <p>
            Сопоставим реестры счетов и оплат с подтверждёнными условиями
            договоров. Расчёт выполняется по исходным данным, не нейросетью.
          </p>
        </div>
        <button className="btn light" disabled={busy} onClick={loadDemo}>
          Попробовать учебный набор ↗
        </button>
      </div>
      <form onSubmit={submit}>
        <fieldset disabled={busy} className="bare">
          <Panel
            title="Документы"
            subtitle="CSV / XLSX по шаблону, договоры PDF с текстовым слоем."
          >
            <label className="field">
              Название набора
              <input
                required
                maxLength={120}
                placeholder="Например, Сверка поставщиков за декабрь"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <div className="file-grid">
              {(["invoices", "payments", "contracts"] as const).map((kind) => (
                <label className="upload-box" key={kind}>
                  <span className="file-icon">
                    {kind === "contracts" ? "PDF" : "XLS"}
                  </span>
                  <strong>
                    {kind === "invoices"
                      ? "Реестр счетов"
                      : kind === "payments"
                        ? "Реестр платежей"
                        : "Договоры"}
                  </strong>
                  <span className="muted">
                    {kind === "contracts"
                      ? "До 20 PDF · необязательно"
                      : "Один CSV или XLSX · обязательно"}
                  </span>
                  <span className="file-select">
                    {(
                      kind === "contracts"
                        ? files.contracts.length
                        : files[kind]
                    )
                      ? "Заменить файлы"
                      : "Выбрать файлы"}
                  </span>
                  <input
                    className="file-input"
                    aria-label={
                      kind === "invoices"
                        ? "Файл счетов"
                        : kind === "payments"
                          ? "Файл платежей"
                          : "Файлы договоров"
                    }
                    type="file"
                    accept={kind === "contracts" ? ".pdf" : ".csv,.xlsx"}
                    multiple={kind === "contracts"}
                    onChange={(e) => change(kind, e)}
                  />
                  <div className="selected-files">
                    {(kind === "contracts" ? files.contracts : [files[kind]])
                      .filter((f): f is File => !!f)
                      .map((f) => (
                        <span key={f.name}>
                          {f.name} · {(f.size / 1024).toFixed(1)} КБ
                        </span>
                      ))}
                  </div>
                </label>
              ))}
            </div>
            <div className="form-foot">
              <span className="muted">
                {all.length} файлов · {(total / mib).toFixed(2)} МБ из 50 МБ ·
                до 10 МБ на файл
              </span>
              <button
                className="btn primary"
                disabled={!valid || !name.trim()}
                type="submit"
              >
                Загрузить и проверить →
              </button>
            </div>
            {localError && (
              <p role="alert" className="notice danger">
                {localError}
              </p>
            )}
            {demo && (
              <p className="notice good">
                Выбран синтетический пример. Документы не имеют юридической
                силы; условия нужно подтвердить вручную.
              </p>
            )}
          </Panel>
        </fieldset>
      </form>
      <Panel
        title="Открыть существующую ревизию"
        subtitle="Если страница была перезагружена, используйте идентификатор из предыдущего сеанса."
      >
        <form
          className="inline wrap"
          onSubmit={(e) => {
            e.preventDefault();
            void run("Открываем ревизию…", () => onResume(resume.trim()));
          }}
        >
          <input
            aria-label="UUID ревизии"
            className="grow"
            placeholder="UUID ревизии"
            value={resume}
            onChange={(e) => setResume(e.target.value)}
            disabled={busy}
          />
          <button
            type="submit"
            className="btn secondary"
            disabled={busy || !resume.trim()}
          >
            Открыть
          </button>
        </form>
      </Panel>
      <p className="muted note">
        Локальный прототип. Поддерживаются учебные данные и ограниченные форматы
        документов, без OCR и без подключения внешней LLM.
      </p>
    </div>
  );
}
