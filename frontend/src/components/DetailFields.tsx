import type { ReactNode } from "react";

import { shortId } from "@/utils/format";

export function DetailRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="break-words text-xs text-slate-700">{children}</dd>
    </div>
  );
}

export function formatFieldValue(value: unknown): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

export function IdValue({ id }: { id: string | null }) {
  if (!id) {
    return <>—</>;
  }
  return (
    <span title={id} className="font-mono">
      {shortId(id)}
    </span>
  );
}
