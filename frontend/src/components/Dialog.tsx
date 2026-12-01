import { useEffect, useId, useRef, type ReactNode } from 'react'

interface Props {
  title: string
  onClose: () => void
  children: ReactNode
  footer: ReactNode
  wide?: boolean
}

/**
 * Native modal <dialog>: the browser traps focus, makes the page inert and
 * restores focus on close. Mount it to open it, unmount it to close it.
 */
export function Dialog({ title, onClose, children, footer, wide }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault() // Escape: let the parent unmount us
        onClose()
      }}
      onClick={(event) => {
        if (event.target === ref.current) onClose() // click on the backdrop
      }}
      className={`m-auto w-[calc(100vw-2rem)] rounded-lg bg-white p-0 text-sm text-zinc-900 shadow-xl backdrop:bg-zinc-900/40 ${
        wide ? 'max-w-3xl' : 'max-w-md'
      }`}
    >
      <div className="flex max-h-[calc(100vh-4rem)] flex-col">
        <h2 id={titleId} className="border-b border-zinc-200 px-5 py-3.5 text-base font-semibold">
          {title}
        </h2>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
        <div className="flex justify-end gap-2 border-t border-zinc-200 bg-zinc-50 px-5 py-3">
          {footer}
        </div>
      </div>
    </dialog>
  )
}
