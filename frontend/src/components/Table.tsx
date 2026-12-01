import type { ReactNode, TdHTMLAttributes } from 'react'

export function Table({ caption, children }: { caption: string; children: ReactNode }) {
  return (
    <div className="@container overflow-x-auto rounded-lg border border-zinc-200 bg-white">
      <table className="w-full border-collapse text-left">
        <caption className="sr-only">{caption}</caption>
        {children}
      </table>
    </div>
  )
}

export function Th({
  right,
  className = '',
  children,
}: {
  right?: boolean
  className?: string
  children?: ReactNode
}) {
  return (
    <th
      scope="col"
      className={`border-b border-zinc-200 bg-zinc-50 px-3 py-2 text-xs font-medium whitespace-nowrap text-zinc-500 ${
        right ? 'text-right' : ''
      } ${className}`}
    >
      {children}
    </th>
  )
}

interface TdProps extends TdHTMLAttributes<HTMLTableCellElement> {
  /** Right-aligned with tabular figures: every money and count column. */
  num?: boolean
}

export function Td({ num, className = '', ...rest }: TdProps) {
  return (
    <td
      {...rest}
      className={`px-3 py-2 align-top ${num ? 'text-right whitespace-nowrap tabular-nums' : ''} ${className}`}
    />
  )
}
