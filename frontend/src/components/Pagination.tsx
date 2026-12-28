import { ChevronLeft, ChevronRight } from "lucide-react";

interface PaginationProps {
  page: number;
  pageSize: number;
  total: number;
  loading: boolean;
  itemLabel: string;
  onPageChange: (page: number) => void;
}

const BUTTON_CLASS =
  "inline-flex items-center gap-0.5 rounded-md border border-slate-200 px-2 py-1 font-medium text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40";

export function Pagination({
  page,
  pageSize,
  total,
  loading,
  itemLabel,
  onPageChange,
}: PaginationProps) {
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(total, page * pageSize);
  return (
    <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2 text-[11px] text-slate-500">
      <span>{total === 0 ? `0 ${itemLabel}` : `Showing ${start}–${end} of ${total}`}</span>
      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={() => onPageChange(Math.max(1, page - 1))}
          disabled={page <= 1 || loading}
          className={BUTTON_CLASS}
        >
          <ChevronLeft size={13} />
          Previous
        </button>
        <button
          type="button"
          onClick={() => onPageChange(page + 1)}
          disabled={end >= total || loading}
          className={BUTTON_CLASS}
        >
          Next
          <ChevronRight size={13} />
        </button>
      </div>
    </div>
  );
}
