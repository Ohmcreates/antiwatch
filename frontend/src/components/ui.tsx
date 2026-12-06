import React from "react";
import { AlertCircle, Inbox, Loader2 } from "lucide-react";

type ButtonVariant = "primary" | "secondary" | "emerald" | "ghost";
type ButtonSize = "sm" | "md" | "lg";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "bg-[#101827] text-white border border-[#101827] hover:bg-[#172235] shadow-sm",
  secondary:
    "bg-white text-[#101827] border border-[#cfc9be] hover:bg-[#f1f0ea] hover:border-[#101827]",
  emerald:
    "bg-[#40A982] text-[#101827] border border-[#40A982] hover:bg-[#359470] font-semibold",
  ghost:
    "bg-transparent text-[#475569] border border-transparent hover:bg-[#f1f0ea] hover:text-[#101827]",
};

const BUTTON_SIZES: Record<ButtonSize, string> = {
  sm: "px-3 py-1.5 text-xs",
  md: "px-4 py-2 text-sm",
  lg: "px-6 py-3 text-sm",
};

export function Button({
  variant = "primary",
  size = "md",
  className = "",
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 rounded-full font-medium transition-colors disabled:opacity-55 disabled:cursor-not-allowed cursor-pointer ${BUTTON_VARIANTS[variant]} ${BUTTON_SIZES[size]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  dark?: boolean;
  interactive?: boolean;
}

export function Card({
  dark = false,
  interactive = false,
  className = "",
  children,
  ...props
}: CardProps) {
  const base = dark
    ? "bg-[#172235] border border-white/10 text-[#F7F7F2]"
    : "bg-white border border-[#e4e2da] text-[#101827]";
  const hover = interactive
    ? "transition-all duration-150 hover:-translate-y-0.5 hover:shadow-md hover:border-[#cfc9be]"
    : "";
  return (
    <div className={`rounded-xl ${base} ${hover} ${className}`} {...props}>
      {children}
    </div>
  );
}

type BadgeTone = "neutral" | "emerald" | "amber" | "red" | "navy";

const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: "bg-[#f1f0ea] text-[#475569] border-[#e4e2da]",
  emerald: "bg-[#40A982]/12 text-[#1f6f52] border-[#40A982]/35",
  amber: "bg-[#E6A84A]/15 text-[#92580a] border-[#E6A84A]/40",
  red: "bg-[#D65A5A]/12 text-[#9b2c2c] border-[#D65A5A]/35",
  navy: "bg-[#101827] text-[#F7F7F2] border-[#101827]",
};

export function Badge({
  tone = "neutral",
  className = "",
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${BADGE_TONES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function PageHeader({
  eyebrow,
  title,
  subtitle,
  actions,
}: {
  eyebrow?: string;
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  return (
    <header className="flex flex-col gap-3 border-b border-[#e4e2da] pb-5 sm:flex-row sm:items-end sm:justify-between">
      <div>
        {eyebrow && (
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#40A982]">
            {eyebrow}
          </p>
        )}
        <h1 className="mt-1 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-1.5 max-w-2xl text-sm text-[#475569] leading-relaxed">
            {subtitle}
          </p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function DataTable({
  headers,
  children,
}: {
  headers: string[];
  children: React.ReactNode;
}) {
  return (
    <div className="overflow-x-auto rounded-xl border border-[#e4e2da] bg-white">
      <table className="pw-table">
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function LoadingState({ label = "Loading intelligence..." }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2.5 rounded-xl border border-[#e4e2da] bg-white px-6 py-10 text-sm text-[#475569]">
      <Loader2 className="h-4 w-4 animate-spin text-[#40A982]" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#cfc9be] bg-white/70 px-6 py-12 text-center">
      <Inbox className="h-7 w-7 text-[#929CAB]" />
      <h3 className="mt-3 text-base font-semibold text-[#101827]">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-[#475569]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl border border-[#D65A5A]/40 bg-[#D65A5A]/8 px-5 py-4 text-sm text-[#7f1d1d]">
      <div className="flex items-center gap-2.5">
        <AlertCircle className="h-4 w-4 shrink-0 text-[#D65A5A]" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  );
}
