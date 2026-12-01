import { useSyncExternalStore } from 'react'
import { dismissToast, getToasts, subscribeToasts } from '../lib/toast'

const tones = {
  info: 'border-zinc-300',
  success: 'border-emerald-300',
  error: 'border-red-300',
}

export function Toaster() {
  const toasts = useSyncExternalStore(subscribeToasts, getToasts)
  return (
    <div aria-live="polite" className="fixed right-4 bottom-4 z-50 flex w-80 flex-col gap-2">
      {toasts.map((item) => (
        <div
          key={item.id}
          className={`flex items-start gap-3 rounded-lg border border-l-4 bg-white px-3 py-2.5 shadow-lg ${tones[item.tone]}`}
        >
          <p className="flex-1 whitespace-pre-line">{item.message}</p>
          <button
            type="button"
            onClick={() => dismissToast(item.id)}
            aria-label="Dismiss notification"
            className="rounded px-1 text-zinc-400 hover:text-zinc-700"
          >
            ×
          </button>
        </div>
      ))}
    </div>
  )
}
