import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { InvoiceStatus, Page } from "../api";

/** Input styling without a width; use with an explicit width class like w-32. */
export const fieldBase =
  "rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500";
export const field = `w-full ${fieldBase}`;

const variants = {
  primary: "bg-indigo-600 text-white hover:bg-indigo-700",
  secondary: "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50",
  danger: "bg-rose-600 text-white hover:bg-rose-700",
};

export function Button({
  variant = "primary",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof variants }) {
  return (
    <button
      className={`rounded-md px-3 py-2 text-sm font-medium disabled:opacity-50 ${variants[variant]} ${className}`}
      {...props}
    />
  );
}

export function Card({
  title,
  actions,
  children,
}: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">{title}</h2>
          <div className="flex gap-2">{actions}</div>
        </div>
      )}
      {children}
    </section>
  );
}

export function Label({ text, children }: { text: string; children: ReactNode }) {
  return (
    <label className="block space-y-1 text-sm">
      <span className="font-medium text-slate-700">{text}</span>
      {children}
    </label>
  );
}

export function ErrorText({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="text-sm text-rose-600">
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}

const badgeColors: Record<string, string> = {
  draft: "bg-slate-100 text-slate-700",
  sent: "bg-sky-100 text-sky-800",
  slip_uploaded: "bg-amber-100 text-amber-800",
  paid: "bg-emerald-100 text-emerald-800",
  overdue: "bg-rose-100 text-rose-800",
  present: "bg-emerald-100 text-emerald-800",
  late: "bg-amber-100 text-amber-800",
  absent: "bg-rose-100 text-rose-800",
};

export function StatusBadge({ status }: { status: InvoiceStatus | string }) {
  return (
    <span
      className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${badgeColors[status] ?? badgeColors.draft}`}
    >
      {status.replace("_", " ")}
    </span>
  );
}

export function Pager<T>({ page, onOffset }: { page: Page<T>; onOffset: (o: number) => void }) {
  if (page.total <= page.limit) return null;
  const last = Math.min(page.offset + page.limit, page.total);
  return (
    <div className="mt-3 flex items-center justify-between text-sm text-slate-600">
      <span>
        {page.offset + 1}–{last} of {page.total}
      </span>
      <div className="flex gap-2">
        <Button
          variant="secondary"
          disabled={page.offset === 0}
          onClick={() => onOffset(Math.max(0, page.offset - page.limit))}
        >
          Previous
        </Button>
        <Button
          variant="secondary"
          disabled={last >= page.total}
          onClick={() => onOffset(page.offset + page.limit)}
        >
          Next
        </Button>
      </div>
    </div>
  );
}

export const Loading = () => <p className="text-sm text-slate-500">Loading…</p>;

export const th = "px-2 py-2 text-left text-xs font-semibold uppercase text-slate-500";
export const td = "px-2 py-2 text-sm";
