import { useMutation, useQuery } from '@tanstack/react-query'
import { useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage, getStatement, listStatements, rejectRow, uploadStatement } from '../api/client'
import type { RowKind, Statement, StatementRow, Suggestion } from '../api/types'
import { Badge, type Tone } from '../components/Badge'
import { Button } from '../components/Button'
import { Dialog } from '../components/Dialog'
import { EmptyState, ErrorState, InlineError, Loading } from '../components/Feedback'
import { PageHeader } from '../components/PageHeader'
import { cardClass } from '../components/styles'
import { Table, Td, Th } from '../components/Table'
import { formatDate, formatDateTime, formatMoney } from '../lib/format'
import { invalidate, queryClient } from '../lib/query'
import { toast } from '../lib/toast'
import { AllocationDialog } from './AllocationDialog'

const MAX_BYTES = 1024 * 1024

/** The Actions column stays in view when the table scrolls sideways on a narrow window. */
const STICKY = 'sticky right-0 shadow-[-1px_0_0_var(--color-zinc-200)]'

const BANDS: Record<Suggestion['band'], [string, Tone]> = {
  strong: ['Strong', 'green'],
  likely: ['Likely', 'blue'],
  weak: ['Weak', 'amber'],
}

const KIND_LABELS: Partial<Record<RowKind, string>> = {
  full: 'Full payment',
  tds: 'Net of TDS',
  partial: 'Partial payment',
  multi: 'Several invoices',
}

/** A decision changes balances, so everything derived from them is refetched. */
const afterDecision = () => invalidate('statement', 'statements', 'invoices', 'customers', 'reminder-preview')

function Upload({ onUploaded }: { onUploaded: (statement: Statement) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const upload = useMutation({
    mutationFn: uploadStatement,
    onSuccess: (statement) => {
      setFile(null)
      if (input.current) input.current.value = ''
      onUploaded(statement)
    },
  })

  function choose(chosen: File | null) {
    upload.reset()
    setFile(null)
    if (!chosen) return setProblem(null)
    if (!chosen.name.toLowerCase().endsWith('.csv')) return setProblem('Choose a .csv file.')
    if (chosen.size > MAX_BYTES) return setProblem('This file is over 1 MB. Statements must be 1 MB or smaller.')
    setProblem(null)
    setFile(chosen)
  }

  return (
    <section className={`${cardClass} p-4`}>
      <h2 className="font-semibold">Upload a statement</h2>
      <p className="mt-1 text-xs text-zinc-500">
        CSV, up to 1 MB, with the columns txn_date, narration, reference, credit, debit, currency.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <input
          ref={input}
          type="file"
          accept=".csv,text/csv"
          aria-label="Bank statement CSV"
          onChange={(event) => choose(event.target.files?.[0] ?? null)}
          className="min-w-0 flex-1 rounded-md border border-zinc-300 bg-white text-sm file:mr-3 file:h-8 file:cursor-pointer file:border-0 file:border-r file:border-zinc-300 file:bg-zinc-50 file:px-3 file:text-sm file:font-medium"
        />
        <Button variant="primary" disabled={!file} loading={upload.isPending} onClick={() => file && upload.mutate(file)}>
          Upload
        </Button>
      </div>
      <div className="mt-2 whitespace-pre-line">
        {problem && <InlineError>{problem}</InlineError>}
        {upload.isError && <InlineError>{errorMessage(upload.error)}</InlineError>}
      </div>
    </section>
  )
}

function ClaimChip({ claim }: { claim: NonNullable<StatementRow['linked_claim']> }) {
  return (
    <details className="mt-1.5">
      <summary className="inline-flex list-none items-center gap-1 rounded bg-blue-50 px-1.5 py-0.5 text-xs font-medium text-blue-700 ring-1 ring-blue-200 ring-inset [&::-webkit-details-marker]:hidden">
        Customer email
      </summary>
      <div className="mt-1.5 rounded-md border border-zinc-200 bg-white p-2 text-xs text-zinc-700">
        <p className="whitespace-pre-wrap">{claim.excerpt}</p>
        <p className="mt-1.5 text-zinc-500">
          Received {formatDateTime(claim.received_at)} ·{' '}
          <Link
            to={`/collections/conversations/${claim.conversation_id}`}
            className="font-medium text-teal-700 underline-offset-2 hover:underline"
          >
            Open conversation
          </Link>
        </p>
      </div>
    </details>
  )
}

function ReviewRow({
  row,
  onOpen,
  onReject,
}: {
  row: StatementRow
  onOpen: (mode: 'approve' | 'choose') => void
  onReject: () => void
}) {
  const money = (value: string) => formatMoney(value, row.currency)
  const duplicate = row.kind === 'duplicate' && row.state !== 'approved'
  const pending = row.state === 'pending' && !duplicate
  const suggestion = pending ? row.suggestion : null

  let matched: ReactNode = <span className="text-zinc-400">{pending ? 'No suggestion' : '—'}</span>
  if (row.state === 'approved')
    matched = (
      <ul className="space-y-0.5">
        {row.applied.map((a) => (
          <li key={a.invoice_number}>
            <span className="font-medium">{a.invoice_number}</span>{' '}
            <span className="tabular-nums">{money(a.amount)}</span>
            {Number(a.tds_amount) > 0 && (
              <span className="block text-xs text-emerald-800 tabular-nums">+ {money(a.tds_amount)} TDS, closed</span>
            )}
          </li>
        ))}
      </ul>
    )
  else if (suggestion)
    matched = (
      <>
        <ul className="space-y-0.5">
          {suggestion.allocations.map((a) => (
            <li key={a.invoice_number} className="whitespace-nowrap">
              <span className="font-medium">{a.invoice_number}</span>
              {suggestion.allocations.length > 1 && <span className="ml-1.5 tabular-nums">{money(a.amount)}</span>}
            </li>
          ))}
        </ul>
        <p className="text-xs text-zinc-500">
          {suggestion.customer_name}
          {KIND_LABELS[row.kind] && ` · ${KIND_LABELS[row.kind]}`}
        </p>
      </>
    )

  let actions: ReactNode
  if (duplicate) actions = <Badge>Duplicate</Badge>
  else if (row.state === 'approved') actions = <Badge tone="green">Approved</Badge>
  else if (row.state === 'rejected') actions = <Badge>Rejected</Badge>
  else if (row.state === 'ignored')
    actions = <Badge>{row.kind === 'debit' ? 'Debit, ignored' : row.kind === 'non_customer' ? 'Not a customer receipt' : 'Ignored'}</Badge>
  else
    actions = (
      <div className="flex flex-col items-end gap-1.5 xl:min-w-48 xl:flex-row xl:flex-wrap xl:justify-end">
        {suggestion && (
          <Button size="sm" variant="primary" onClick={() => onOpen('approve')}>
            Approve
          </Button>
        )}
        <Button size="sm" onClick={() => onOpen('choose')}>
          Choose invoice
        </Button>
        <Button size="sm" variant="ghost" onClick={onReject}>
          Reject
        </Button>
      </div>
    )

  // Solid colours: the sticky Actions cell inherits the row background.
  const tint = row.state === 'approved' ? 'bg-emerald-50' : pending ? 'bg-white' : 'bg-zinc-50 text-zinc-500'
  const band = suggestion && BANDS[suggestion.band]

  return (
    <tr className={tint}>
      <Td className="whitespace-nowrap">{formatDate(row.txn_date)}</Td>
      <Td className="max-w-56">
        <div className="break-words">{row.narration}</div>
        {row.reference && <div className="text-xs break-all text-zinc-500">{row.reference}</div>}
      </Td>
      <Td num className={pending ? 'font-medium' : ''}>
        {row.direction === 'debit' && '−'}
        {money(row.amount)}
      </Td>
      <Td>{matched}</Td>
      <Td>
        {suggestion && band ? (
          <div className="flex items-center gap-1.5">
            <span className="font-semibold tabular-nums">{suggestion.score}</span>
            <Badge tone={band[1]}>{band[0]}</Badge>
          </div>
        ) : (
          <span className="text-zinc-300">—</span>
        )}
      </Td>
      <Td className="max-w-96 min-w-48">
        {row.reason}
        {row.linked_claim && <ClaimChip claim={row.linked_claim} />}
      </Td>
      <Td className={`bg-inherit text-right ${STICKY}`}>{actions}</Td>
    </tr>
  )
}

function StatementReview({ statementId }: { statementId: string }) {
  const [dialog, setDialog] = useState<{ row: StatementRow; mode: 'approve' | 'choose' } | null>(null)
  const [rejecting, setRejecting] = useState<StatementRow | null>(null)
  const query = useQuery({ queryKey: ['statement', statementId], queryFn: () => getStatement(statementId) })
  const reject = useMutation({
    mutationFn: (row: StatementRow) => rejectRow(row.id),
    onSuccess: () => {
      setRejecting(null)
      afterDecision()
    },
  })

  if (query.isPending) return <Loading rows={8} />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  const { rows, filename } = query.data
  if (rows.length === 0) return <EmptyState title="This statement has no rows" />
  const pendingCount = rows.filter((row) => row.state === 'pending' && row.kind !== 'duplicate').length

  return (
    <>
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">{filename}</h2>
        <p className="text-zinc-500">
          {pendingCount === 0 ? 'Every row is decided.' : `${pendingCount} of ${rows.length} rows waiting for a decision.`}{' '}
          Nothing is applied until you approve it.
        </p>
      </div>
      <Table caption={`Statement rows of ${filename}`}>
        <thead>
          <tr>
            <Th>Date</Th>
            <Th>Narration</Th>
            <Th right>Amount</Th>
            <Th>Suggested</Th>
            <Th>Score</Th>
            <Th>Reason</Th>
            <Th right className={STICKY}>
              Actions
            </Th>
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {rows.map((row) => (
            <ReviewRow
              key={row.id}
              row={row}
              onOpen={(mode) => setDialog({ row, mode })}
              onReject={() => {
                reject.reset()
                setRejecting(row)
              }}
            />
          ))}
        </tbody>
      </Table>

      {dialog && (
        <AllocationDialog
          row={dialog.row}
          mode={dialog.mode}
          onClose={() => setDialog(null)}
          onApproved={(approved) => {
            setDialog(null)
            afterDecision()
            toast(
              `Applied ${formatMoney(approved.amount, approved.currency)} to ${approved.applied.map((a) => a.invoice_number).join(', ')}.`,
              'success',
            )
          }}
        />
      )}
      {rejecting && (
        <Dialog
          title="Reject this row?"
          onClose={() => setRejecting(null)}
          footer={
            <>
              <Button onClick={() => setRejecting(null)}>Cancel</Button>
              <Button variant="danger" loading={reject.isPending} onClick={() => reject.mutate(rejecting)}>
                Reject row
              </Button>
            </>
          }
        >
          <p>
            <span className="font-medium">{rejecting.narration}</span> for{' '}
            <span className="tabular-nums">{formatMoney(rejecting.amount, rejecting.currency)}</span> will be marked
            rejected. No invoice changes, and the row cannot be approved afterwards.
          </p>
          {reject.isError && (
            <div className="mt-2">
              <InlineError>{errorMessage(reject.error)}</InlineError>
            </div>
          )}
        </Dialog>
      )}
    </>
  )
}

export default function Reconciliation() {
  const [chosen, setChosen] = useState<string | null>(null)
  const statements = useQuery({ queryKey: ['statements'], queryFn: listStatements })
  // Fall back to the first statement when nothing is chosen or the chosen one was reset away.
  const selectedId = statements.data?.find((s) => s.id === chosen)?.id ?? statements.data?.[0]?.id

  function onUploaded(statement: Statement) {
    queryClient.setQueryData(['statement', statement.id], statement)
    invalidate('statements')
    setChosen(statement.id)
    toast(`${statement.filename} uploaded: ${statement.rows.length} rows.`, 'success')
  }

  let list: ReactNode
  if (statements.isPending) list = <Loading rows={3} />
  else if (statements.isError)
    list = <ErrorState error={statements.error} onRetry={() => void statements.refetch()} />
  else if (statements.data.length === 0) list = <p className="text-zinc-500">No statement uploaded yet.</p>
  else
    list = (
      <ul className="max-h-40 space-y-1 overflow-y-auto">
        {statements.data.map((statement) => (
          <li key={statement.id}>
            <button
              type="button"
              aria-current={statement.id === selectedId || undefined}
              onClick={() => setChosen(statement.id)}
              className="flex w-full items-center gap-3 rounded-md px-2 py-1.5 text-left hover:bg-zinc-50 aria-[current]:bg-teal-50"
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{statement.filename}</span>
                <span className="block text-xs text-zinc-500">
                  {formatDateTime(statement.uploaded_at)} · {statement.row_count} rows
                </span>
              </span>
              {statement.pending_count > 0 ? (
                <Badge tone="amber">{statement.pending_count} pending</Badge>
              ) : (
                <Badge tone="green">Reviewed</Badge>
              )}
            </button>
          </li>
        ))}
      </ul>
    )

  return (
    <>
      <PageHeader
        title="Bank reconciliation"
        description="Each receipt gets a suggested invoice with a score and a reason, or an honest no match. You decide."
      />
      <div className="mb-6 grid gap-4 lg:grid-cols-2">
        <Upload onUploaded={onUploaded} />
        <section className={`${cardClass} p-4`}>
          <h2 className="mb-2 font-semibold">Statements</h2>
          {list}
        </section>
      </div>
      {selectedId ? (
        <StatementReview key={selectedId} statementId={selectedId} />
      ) : (
        statements.isSuccess && (
          <EmptyState title="Upload a statement to start">
            The review table appears here once a bank statement CSV is uploaded.
          </EmptyState>
        )
      )}
    </>
  )
}
