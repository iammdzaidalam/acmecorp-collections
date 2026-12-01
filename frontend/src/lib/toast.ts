// A tiny store instead of a context: any module can call toast(), <Toaster /> renders it.
export interface ToastItem {
  id: number
  message: string
  tone: 'info' | 'success' | 'error'
}

let items: ToastItem[] = []
let nextId = 1
const listeners = new Set<() => void>()

function set(next: ToastItem[]) {
  items = next
  listeners.forEach((listener) => listener())
}

export function toast(message: string, tone: ToastItem['tone'] = 'info') {
  const id = nextId++
  set([...items, { id, message, tone }])
  setTimeout(() => dismissToast(id), tone === 'error' ? 8000 : 5000)
}

export const dismissToast = (id: number) => set(items.filter((item) => item.id !== id))
export const getToasts = () => items
export function subscribeToasts(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}
