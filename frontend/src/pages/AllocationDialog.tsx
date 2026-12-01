import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { approveRow, errorMessage, listCandidates } from '../api/client'
import type { Candidate, Money, ShortfallAction, StatementRow } from '../api/types'
import { Button } from '../components/Button'
import { Dialog } from '../components/Dialog'
import { ErrorState, InlineError, Loading } from '../components/Feedback'
import { inputClass, labelClass } from '../components/styles'
import { formatDate, formatMoney, fromMinor, toMinor } from '../lib/format'

interface Line {
  invoiceNumber: string
  customerName: string
  balanceDue: Money
  amount: string // what the person typed
  action: ShortfallAction | null
  /** The shortfall (minor units) that the evidence says is TDS, if any. */
  tdsShortfall: number | null
}

interface Props {
  row: StatementRow
  /** "approve" starts from the suggestion; "choose" starts empty with the candidate list. */
  mode: 'approve' | 'choose'
  onClose: () => void
  onApproved: (row: StatementRow) => void
}

function fromSuggestion(row: StatementRow): Line[] {
  const suggestion = row.suggestion
  if (!suggestion) return []
  return suggestion.allocations.map((a) => ({
    invoiceNumber: a.invoice_number,
    customerName: suggestion.customer_name,
    balanceDue: a.balance_due,
    amount: fromMinor(toMinor(a.amount)),
    action: a.shortfall_action,
    tdsShortfall: row.kind === 'tds' ? toMinor(a.shortfall) : null,
  }))
}

export function AllocationDialog({ row, mode, onClose, onApproved }: Props) {
  const [lines, setLines] = useState<Line[]>(() => (mode === 'approve' ? fromSuggestion(row) : []))
  const [search, setSearch] = useState('')
  const money = (minor: number) => formatMoney(fromMinor(minor), row.currency)

  const candidates = useQuery({
    queryKey: ['candidates', row.id],
    queryFn: () => listCandidates(row.id),
    enabled: mode === 'choose',
  })

  // Display arithmetic only: the API re-checks every rule on approve.
  const receipt = toMinor(row.amount)
  const checked = lines.map((line) => {
    const amount = toMinor(line.amount)
    const balance = toMinor(line.balanceDue)
    const error = !(amount > 0)
      ? 'Enter an amount above zero, with at most two decimals.'
      : amount > balance
        ? `More than the balance due (${money(balance)}).`
        : null
    const short = error === null && amount < balance
    return { line, amount, error, short, shortfall: balance - amount }
  })
  const total = checked.reduce((sum, c) => sum + (c.amount > 0 ? c.amount : 0), 0)
  const overReceipt = total > receipt
  const canSubmit =
    lines.length > 0 && !overReceipt && checked.every((c) => c.error === null && (!c.short || c.line.action !== null))

  const approve = useMutation({
    mutationFn: () =>
      approveRow(
        row.id,
        checked.map((c) => ({
          invoice_number: c.line.invoiceNumber,
          amount: fromMinor(c.amount),
          shortfall_action: c.short ? c.line.action : null,
        })),
      ),
    onSuccess: onApproved,
  })

  const patch = (invoiceNumber: string, change: Partial<Line>) =>
    setLines(lines.map((line) => (line.invoiceNumber === invoiceNumber ? { ...line, ...change } : line)))

  function add(candidate: Candidate) {
    const balance = toMinor(candidate.balance_due)
    const amount = Math.min(balance, Math.max(receipt - total, 0))
    const tds = candidate.tds_amount === null ? null : toMinor(candidate.tds_amount)
    setLines([
      ...lines,
      {
        invoiceNumber: candidate.invoice_number,
        customerName: candidate.customer_name,
        balanceDue: candidate.balance_due,
        amount: amount > 0 ? fromMinor(amount) : '',
        // Close only when the gap is exactly this invoice's TDS; otherwise the safe default.
        action: amount < balance ? (balance - amount === tds ? 'close_tds' : 'leave_open') : null,
        tdsShortfall: tds,
      },
    ])
  }

  const needle = search.trim().toLowerCase()
  const available = (candidates.data ?? []).filter(
    (c) =>
      !lines.some((line) => line.invoiceNumber === c.invoice_number) &&
      (c.invoice_number.toLowerCase().includes(needle) || c.customer_name.toLowerCase().includes(needle)),
  )

  return (
    <Dialog
      wide
      title={mode === 'approve' ? 'Approve match' : 'Choose invoice'}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!canSubmit} loading={approve.isPending} onClick={() => approve.mutate()}>
            Apply payment
          </Button>
        </>
      }
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 rounded-md bg-zinc-50 px-3 py-2">
        <div className="min-w-0">
          <p className="font-medium break-words">{row.narration}</p>
          <p className="text-xs text-zinc-500">
            {formatDate(row.txn_date)} · Ref {row.reference || 'none'}
          </p>
        </div>
        <p className="text-base font-semibold tabular-nums">{formatMoney(row.amount, row.currency)}</p>
      </div>

      <h3 className="mt-4 mb-2 font-semibold">Apply to</h3>
      {lines.length === 0 && <p className="text-zinc-500">No invoice selected yet. Add one from the list below.</p>}
      <ul className="space-y-3">
        {checked.map(({ line, error, short, shortfall }) => {
          const amountId = `amount-${line.invoiceNumber}`
          const unexpectedClose = short && line.action === 'close_tds' && shortfall !== line.tdsShortfall
          return (
            <li key={line.invoiceNumber} className="rounded-md border border-zinc-200 p-3">
              <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{line.invoiceNumber}</p>
                  <p className="text-xs text-zinc-500">
                    {line.customerName} · Balance due {formatMoney(line.balanceDue, row.currency)}
                  </p>
                </div>
                <div>
                  <label htmlFor={amountId} className={labelClass}>
                    Amount to apply ({row.currency})
                  </label>
                  <input
                    id={amountId}
                    inputMode="decimal"
                    value={line.amount}
                    aria-invalid={error !== null}
                    onChange={(event) => patch(line.invoiceNumber, { amount: event.target.value })}
                    className={`${inputClass} w-40 text-right tabular-nums`}
                  />
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  className="mt-5"
                  aria-label={`Remove ${line.invoiceNumber}`}
                  onClick={() => setLines(lines.filter((l) => l !== line))}
                >
                  Remove
                </Button>
              </div>
              {error && (
                <div className="mt-1.5 text-right">
                  <InlineError>{error}</InlineError>
                </div>
              )}
              {short && (
                <fieldset className="mt-3 border-t border-zinc-100 pt-3">
                  <legend className="sr-only">Shortfall on {line.invoiceNumber}</legend>
                  <p className="mb-1.5 text-xs font-medium text-zinc-600">
                    {money(shortfall)} short of the balance. Choose what happens to it:
                  </p>
                  {(
                    [
                      ['close_tds', 'Close invoice (TDS deducted)', `${money(shortfall)} recorded as TDS, balance becomes ${money(0)}, invoice marked paid`],
                      ['leave_open', 'Leave balance open', `Balance becomes ${money(shortfall)}, invoice stays open`],
                    ] as const
                  ).map(([value, label, result]) => (
                    <label key={value} className="flex items-start gap-2 py-1">
                      <input
                        type="radio"
                        required
                        name={`shortfall-${line.invoiceNumber}`}
                        className="mt-0.5 accent-teal-700"
                        checked={line.action === value}
                        onChange={() => patch(line.invoiceNumber, { action: value })}
                      />
                      <span>
                        {label}
                        <span className="block text-xs text-zinc-500 tabular-nums">{result}</span>
                      </span>
                    </label>
                  ))}
                  {line.action === null && <InlineError>Choose one to continue.</InlineError>}
                  {unexpectedClose && (
                    <p role="status" className="mt-1.5 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs text-amber-900">
                      The evidence does not identify this shortfall as TDS. Closing writes off {money(shortfall)} and
                      the customer will not be chased for it.
                    </p>
                  )}
                </fieldset>
              )}
            </li>
          )
        })}
      </ul>

      <div className="mt-3 flex flex-wrap items-baseline justify-between gap-2 border-t border-zinc-200 pt-3">
        <p className="tabular-nums">
          Allocated <span className="font-semibold">{money(total)}</span> of {money(receipt)} received
        </p>
        {overReceipt ? (
          <InlineError>Over the receipt by {money(total - receipt)}. Reduce an amount.</InlineError>
        ) : (
          total < receipt &&
          lines.length > 0 && <p className="text-xs text-zinc-500 tabular-nums">{money(receipt - total)} stays unallocated</p>
        )}
      </div>
      {approve.isError && (
        <div className="mt-2">
          <InlineError>{errorMessage(approve.error)}</InlineError>
        </div>
      )}

      {mode === 'choose' && (
        <section className="mt-5">
          <h3 className="mb-2 font-semibold">Open invoices in {row.currency}</h3>
          {candidates.isPending ? (
            <Loading rows={3} />
          ) : candidates.isError ? (
            <ErrorState error={candidates.error} onRetry={() => void candidates.refetch()} />
          ) : candidates.data.length === 0 ? (
            <p className="text-zinc-500">
              No sent invoice in {row.currency} with a balance is dated on or before this payment.
            </p>
          ) : (
            <>
              <input
                type="search"
                aria-label="Search invoices by number or customer"
                placeholder="Search by invoice number or customer"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                className={`${inputClass} mb-2 w-full`}
              />
              <ul className="max-h-56 divide-y divide-zinc-100 overflow-y-auto rounded-md border border-zinc-200">
                {available.length === 0 && <li className="px-3 py-2 text-zinc-500">No other invoice matches.</li>}
                {available.map((candidate) => (
                  <li key={candidate.invoice_number} className="flex items-center gap-3 px-3 py-1.5">
                    <div className="min-w-0 flex-1">
                      <span className="font-medium">{candidate.invoice_number}</span>
                      <span className="ml-2 text-zinc-600">{candidate.customer_name}</span>
                      <span className="block text-xs text-zinc-500">
                        Due {formatDate(candidate.due_date)}
                        {candidate.tds_amount !== null && ` · TDS ${formatMoney(candidate.tds_amount, row.currency)}`}
                      </span>
                    </div>
                    <span className="tabular-nums">{formatMoney(candidate.balance_due, row.currency)}</span>
                    <Button size="sm" aria-label={`Add ${candidate.invoice_number}`} onClick={() => add(candidate)}>
                      Add
                    </Button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}
    </Dialog>
  )
}
