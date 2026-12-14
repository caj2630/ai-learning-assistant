import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from 'react'

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <section
      className={`rounded-2xl border border-slate-200/80 bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] ${className}`}
    >
      {children}
    </section>
  )
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between gap-2">
      <h2 className="text-base font-semibold text-slate-900">{children}</h2>
      {action}
    </div>
  )
}

export function Button({
  variant = 'primary',
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'ghost' | 'danger'
}) {
  const styles = {
    primary: 'bg-accent text-white hover:bg-accent-hover',
    ghost: 'bg-slate-100 text-slate-700 hover:bg-slate-200',
    danger: 'bg-red-50 text-red-600 hover:bg-red-100',
  }
  return (
    <button
      className={`shrink-0 whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${styles[variant]} ${className}`}
      {...props}
    />
  )
}

export function Input({ className = '', ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={`w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent-border/60 ${className}`}
      {...props}
    />
  )
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-sm text-slate-600">{label}</span>
      {children}
    </label>
  )
}

/**
 * Render an error as a user-facing line.
 *
 * Only errors we raised on purpose carry a message meant for users. A raw
 * `TypeError` from a failed `fetch` says `Failed to fetch`, which tells the
 * reader nothing, so anything unrecognised falls back to a generic line.
 */
export function ErrorText({ error }: { error: unknown }) {
  if (!error) return null
  const known =
    error instanceof Error &&
    (error.name === 'ApiError' || error.name === 'NetworkError')
  const message = known ? error.message : '出错了，请稍后重试'
  return <p className="text-sm text-red-600">{message}</p>
}

export function Loading({ label = '加载中…' }: { label?: string }) {
  return <p className="text-sm text-slate-500">{label}</p>
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-lg bg-slate-50 px-3 py-6 text-center text-sm text-slate-500">{children}</p>
  )
}

export function PlaceholderBadge() {
  return (
    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-500">
      即将上线
    </span>
  )
}
