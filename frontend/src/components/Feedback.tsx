import type { ReactNode } from 'react'
import { errorMessage } from '../api/client'
import { Button } from './Button'

/** Skeleton lines shown while a page's first request is in flight. */
export function Loading({ label = 'Loading', rows = 5 }: { label?: string; rows?: number }) {
  return (
    <div role="status" className="space-y-3 rounded-lg border border-zinc-200 bg-white p-4">
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-4 animate-pulse rounded bg-zinc-100" style={{ width: `${90 - i * 9}%` }} />
      ))}
    </div>
  )
}

export function EmptyState({
  title,
  children,
  action,
}: {
  title: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="rounded-lg border border-dashed border-zinc-300 bg-white px-6 py-10 text-center">
      <p className="font-medium text-zinc-900">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-md text-zinc-500">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3">
      <p className="font-medium text-red-800">Could not load this</p>
      <p className="mt-0.5 text-red-700">{errorMessage(error)}</p>
      {onRetry && (
        <Button size="sm" className="mt-3" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

/** One-line inline error for forms and dialogs. */
export function InlineError({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="text-xs text-red-700">
      {children}
    </p>
  )
}
