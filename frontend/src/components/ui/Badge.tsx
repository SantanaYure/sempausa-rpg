import type { ReactNode } from "react";

export type BadgeVariant =
  | "lilac"
  | "orange"
  | "ready"
  | "error"
  | "neutral";

interface BadgeProps {
  variant?: BadgeVariant;
  children: ReactNode;
  className?: string;
}

const VARIANT_CLASSES: Record<BadgeVariant, string> = {
  lilac: "bg-lilac-950 text-lilac-300",
  orange: "bg-orange-950 text-orange-300",
  ready: "bg-ready-bg text-ready",
  error: "bg-error-bg text-error",
  neutral: "bg-surface-2 text-ink-secondary",
};

export function Badge({
  variant = "neutral",
  children,
  className = "",
}: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${VARIANT_CLASSES[variant]} ${className}`}
    >
      {children}
    </span>
  );
}
