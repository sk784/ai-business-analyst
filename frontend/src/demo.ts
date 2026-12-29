import inv from "../../data/public/inputs/invoices.xlsx?url";
import pay from "../../data/public/inputs/payments.xlsx?url";
import c1 from "../../data/public/inputs/contracts/C-001.pdf?url";
import c2 from "../../data/public/inputs/contracts/C-002.pdf?url";
import c3 from "../../data/public/inputs/contracts/C-003.pdf?url";
import c4 from "../../data/public/inputs/contracts/C-004.pdf?url";
async function file(url: string, name: string, type: string) {
  const res = await fetch(url);
  if (!res.ok) throw new Error("Не удалось загрузить пример");
  return new File([await res.blob()], name, { type });
}
export async function demoFiles() {
  const files = await Promise.all([
    file(
      inv,
      "invoices.xlsx",
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    file(
      pay,
      "payments.xlsx",
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    ...[
      [c1, "C-001.pdf"],
      [c2, "C-002.pdf"],
      [c3, "C-003.pdf"],
      [c4, "C-004.pdf"],
    ].map(([url, name]) => file(url!, name!, "application/pdf")),
  ]);
  return {
    invoices: files[0]!,
    payments: files[1]!,
    contracts: files.slice(2),
  };
}
