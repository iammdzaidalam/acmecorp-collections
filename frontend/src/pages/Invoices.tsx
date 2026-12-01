import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Fragment, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { listCustomers, listInvoices, listNeedsAttention } from '../api/client'
import type { Invoice, InvoiceFilters, InvoiceStatus } from '../api/types'
import { Badge } from '../components/Badge'
import { EmptyState, ErrorState, Loading } from '../components/Feedback'
import { PageHeader } from '../components/PageHeader'
import { cardClass, inputClass, labelClass } from '../components/styles'
import { Table, Td, Th } from '../components/Table'
import { formatDate, formatDateTime, formatMoney, fromMinor, toMinor } from '../lib/format'

const COLUMNS = 9

function StatusBadge({ invoice }: { invoice: Invoice }) {
  if (invoice.is_overdue)
    return (
      <Badge tone="red">
        Overdue · {invoice.days_overdue} {invoice.days_overdue === 1 ? 'day' : 'days'}
      </Badge>
    )
  if (invoice.status === 'paid') return <Badge tone="green">Paid</Badge>
  if (invoice.status === 'sent') return <Badge tone="blue">Due</Badge>
  return <Badge>Draft</Badge>
}

function InvoiceDetail({ invoice }: { invoice: Invoice }) {
  const money = (value: string) => formatMoney(value, invoice.currency)
  const totals: [string, string, boolean?][] = [
    ['Subtotal', money(invoice.subtotal)],
    ['Discount', money(invoice.discount)],
    [invoice.tax_name || 'Tax', money(invoice.tax)],
    ['Total', money(invoice.total), true],
    ['Paid', money(invoice.amount_paid)],
    ['TDS deducted', money(invoice.tds_deducted)],
    ['Balance due', money(invoice.balance_due), true],
  ]
  return (
    // Pinned to the visible width of the table, so it reads whole when the table scrolls sideways.
    <div className="sticky left-0 grid w-[100cqw] gap-6 bg-zinc-50 px-4 py-4 lg:grid-cols-[1fr_16rem]">
      <div>
        <table className="w-full text-left">
          <caption className="sr-only">Line items of {invoice.invoice_number}</caption>
          <thead>
            <tr className="text-xs text-zinc-500">
              <th scope="col" className="pb-1.5 font-medium">Description</th>
              <th scope="col" className="pb-1.5 text-right font-medium">Qty</th>
              <th scope="col" className="pb-1.5 text-right font-medium">Unit price</th>
              <th scope="col" className="pb-1.5 text-right font-medium">Amount</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-200 border-y border-zinc-200">
            {invoice.line_items.map((item, index) => (
              <tr key={index}>
                <td className="py-1.5 pr-3">{item.description}</td>
                <td className="py-1.5 text-right tabular-nums">{item.quantity}</td>
                <td className="py-1.5 pl-3 text-right tabular-nums">{money(item.unit_price)}</td>
                <td className="py-1.5 pl-3 text-right tabular-nums">{money(item.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-3 text-xs text-zinc-500">
          {invoice.po_number ? `PO ${invoice.po_number} · ` : ''}
          {invoice.payment_terms}
          {invoice.last_reminder_at && ` · Last reminder ${formatDateTime(invoice.last_reminder_at)}`}
        </p>
      </div>
      <dl className="space-y-1 self-start">
        {totals.map(([term, value, strong]) => (
          <div
            key={term}
            className={`flex justify-between gap-4 ${strong ? 'border-t border-zinc-200 pt-1 font-semibold' : ''}`}
          >
            <dt className={strong ? '' : 'text-zinc-500'}>{term}</dt>
            <dd className="tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

/** Balances added up per currency, formatted. Currencies are never converted or mixed. */
function balances(invoices: Invoice[]): string[] {
  const minor = new Map<string, number>()
  for (const invoice of invoices)
    minor.set(invoice.currency, (minor.get(invoice.currency) ?? 0) + toMinor(invoice.balance_due))
  return [...minor].map(([currency, total]) => formatMoney(fromMinor(total), currency))
}

function Stat({ label, amounts, note }: { label: string; amounts: string[]; note: ReactNode }) {
  return (
    <div className={`${cardClass} px-4 py-3`}>
      <p className="text-xs font-medium text-zinc-500">{label}</p>
      <p className="mt-1 text-lg font-semibold tracking-tight tabular-nums">{amounts[0] ?? '—'}</p>
      {amounts.length > 1 && <p className="text-xs text-zinc-600 tabular-nums">{amounts.slice(1).join(' · ')}</p>}
      <p className="mt-1 text-xs text-zinc-500">{note}</p>
    </div>
  )
}

/** Totals over all invoices, whatever the filters below show. Sums only; the rules are the API's. */
function Summary() {
  const all = useQuery({ queryKey: ['invoices', {}], queryFn: () => listInvoices() })
  const attention = useQuery({ queryKey: ['needs-attention'], queryFn: listNeedsAttention })
  if (!all.data) return null
  const open = all.data.filter((invoice) => invoice.status === 'sent' && Number(invoice.balance_due) > 0)
  const overdue = all.data.filter((invoice) => invoice.is_overdue)
  const waiting = attention.data?.length
  return (
    <div className="mb-5 grid gap-3 sm:grid-cols-3">
      <Stat label="Outstanding" amounts={balances(open)} note={`${open.length} sent invoices with a balance`} />
      <Stat label="Overdue" amounts={balances(overdue)} note={`${overdue.length} invoices past their due date`} />
      <div className={`${cardClass} px-4 py-3`}>
        <p className="text-xs font-medium text-zinc-500">Needs attention</p>
        <p className="mt-1 text-lg font-semibold tracking-tight tabular-nums">{waiting ?? '—'}</p>
        <p className="mt-1 text-xs text-zinc-500">
          {waiting === 0 ? (
            'No customer email is waiting for a person'
          ) : (
            <Link to="/collections?tab=attention" className="text-teal-700 hover:underline">
              Review customer emails
            </Link>
          )}
        </p>
      </div>
    </div>
  )
}

export default function Invoices() {
  const [filters, setFilters] = useState<InvoiceFilters>({})
  const [expanded, setExpanded] = useState<string | null>(null)
  const customers = useQuery({ queryKey: ['customers'], queryFn: listCustomers })
  const query = useQuery({
    queryKey: ['invoices', filters],
    queryFn: () => listInvoices(filters),
    placeholderData: keepPreviousData,
  })
  const filtered = Boolean(filters.customer_id || filters.status || filters.overdue)

  let body: ReactNode
  if (query.isPending) body = <Loading rows={8} />
  else if (query.isError) body = <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  else if (query.data.length === 0)
    body = (
      <EmptyState title={filtered ? 'No invoices match these filters' : 'No invoices'}>
        {filtered ? 'Clear a filter to see more.' : 'Reset the demo data to load the seed invoices.'}
      </EmptyState>
    )
  else
    body = (
      <div className={query.isPlaceholderData ? 'opacity-60' : ''}>
        <Table caption="Invoices">
          <thead>
            <tr>
              <Th>Number</Th>
              <Th>Customer</Th>
              <Th>Invoice date</Th>
              <Th>Due date</Th>
              <Th right>Total</Th>
              <Th right>Paid</Th>
              <Th right>Balance</Th>
              <Th>Status</Th>
              <Th>Promised</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {query.data.map((invoice) => {
              const open = expanded === invoice.invoice_number
              const money = (value: string) => formatMoney(value, invoice.currency)
              return (
                <Fragment key={invoice.invoice_number}>
                  <tr
                    onClick={() => setExpanded(open ? null : invoice.invoice_number)}
                    className="cursor-pointer hover:bg-zinc-50"
                  >
                    <Td>
                      <button
                        type="button"
                        aria-expanded={open}
                        className="flex items-center gap-1.5 font-medium whitespace-nowrap"
                      >
                        <span aria-hidden="true" className={`text-zinc-400 transition-transform ${open ? 'rotate-90' : ''}`}>
                          ›
                        </span>
                        {invoice.invoice_number}
                      </button>
                    </Td>
                    <Td>{invoice.customer_name}</Td>
                    <Td className="whitespace-nowrap">{formatDate(invoice.invoice_date)}</Td>
                    <Td className="whitespace-nowrap">{formatDate(invoice.due_date)}</Td>
                    <Td num>{money(invoice.total)}</Td>
                    <Td num>{money(invoice.amount_paid)}</Td>
                    <Td num className="font-medium">
                      {/* A draft has not been sent, so nothing is owed on it yet. */}
                      {invoice.status === 'draft' ? <span className="text-zinc-300">—</span> : money(invoice.balance_due)}
                    </Td>
                    <Td>
                      <StatusBadge invoice={invoice} />
                    </Td>
                    <Td className="whitespace-nowrap">
                      {invoice.promised_date ? formatDate(invoice.promised_date) : <span className="text-zinc-300">—</span>}
                    </Td>
                  </tr>
                  {open && (
                    <tr>
                      <td colSpan={COLUMNS} className="p-0">
                        <InvoiceDetail invoice={invoice} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              )
            })}
          </tbody>
        </Table>
        <p className="mt-2 text-xs text-zinc-500">
          {query.data.length} {query.data.length === 1 ? 'invoice' : 'invoices'}
        </p>
      </div>
    )

  return (
    <>
      <PageHeader title="Invoices" description="Overdue means sent, a balance above zero, and the due date has passed." />
      <Summary />
      <div className="mb-4 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="filter-customer" className={labelClass}>
            Customer
          </label>
          <select
            id="filter-customer"
            value={filters.customer_id ?? ''}
            onChange={(event) => setFilters({ ...filters, customer_id: event.target.value || undefined })}
            className={`${inputClass} w-56`}
          >
            <option value="">All customers</option>
            {customers.data?.map((customer) => (
              <option key={customer.customer_id} value={customer.customer_id}>
                {customer.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="filter-status" className={labelClass}>
            Status
          </label>
          <select
            id="filter-status"
            value={filters.status ?? ''}
            onChange={(event) =>
              setFilters({ ...filters, status: (event.target.value || undefined) as InvoiceStatus | undefined })
            }
            className={`${inputClass} w-36`}
          >
            <option value="">All statuses</option>
            <option value="draft">Draft</option>
            <option value="sent">Sent</option>
            <option value="paid">Paid</option>
          </select>
        </div>
        <label className="flex h-8 items-center gap-2">
          <input
            type="checkbox"
            className="accent-teal-700"
            checked={filters.overdue ?? false}
            onChange={(event) => setFilters({ ...filters, overdue: event.target.checked || undefined })}
          />
          Overdue only
        </label>
      </div>
      {body}
    </>
  )
}
