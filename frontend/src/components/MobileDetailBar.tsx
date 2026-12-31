import { ArrowLeft } from "lucide-react";

interface MobileDetailBarProps {
  title: string;
  onBack: () => void;
}

export function MobileDetailBar({ title, onBack }: MobileDetailBarProps) {
  return (
    <div className="flex shrink-0 items-center gap-2 border-b border-slate-200 bg-white px-2 py-1.5 lg:hidden">
      <button
        type="button"
        onClick={onBack}
        className="inline-flex min-h-9 items-center gap-1 rounded-lg px-2 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100"
      >
        <ArrowLeft size={16} />
        Back
      </button>
      <span className="truncate text-sm font-semibold text-slate-800">{title}</span>
    </div>
  );
}
