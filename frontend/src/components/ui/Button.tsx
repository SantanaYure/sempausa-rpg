import type { ButtonHTMLAttributes } from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger-ghost";
export type ButtonSize = "sm" | "md" | "lg";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-orange-500 text-ink-on-accent font-semibold hover:bg-orange-400 active:bg-orange-600 disabled:bg-surface-3 disabled:text-ink-muted disabled:shadow-none",
  secondary:
    "bg-ink-primary/10 text-ink-primary font-medium hover:bg-ink-primary/15 disabled:opacity-50",
  ghost:
    "bg-transparent text-ink-secondary border border-transparent hover:bg-surface-2 hover:text-ink-primary disabled:opacity-40",
  "danger-ghost":
    "bg-transparent text-error border border-transparent hover:bg-error-bg hover:text-error disabled:opacity-40",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-11 sm:h-9 px-3 text-xs rounded-full gap-1.5",
  md: "h-11 px-4 text-sm rounded-full gap-2",
  lg: "h-12 px-5 text-sm rounded-full gap-2",
};

export function Button({
  variant = "primary",
  size = "md",
  className = "",
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center transition-all duration-150 cursor-pointer disabled:cursor-not-allowed ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
      {...props}
    />
  );
}
