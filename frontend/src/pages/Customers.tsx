import { useMutation, useQuery } from '@tanstack/react-query'
import { useState, type FormEvent, type ReactNode } from 'react'
import { errorMessage, listCustomers, updateCustomerEmail } from '../api/client'
import type { Customer } from '../api/types'
import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import { EmptyState, ErrorState, InlineError, Loading } from '../components/Feedback'
import { PageHeader } from '../components/PageHeader'
import { inputClass } from '../components/styles'
import { Table, Td, Th } from '../components/Table'
import { formatMoney } from '../lib/format'
import { invalidate } from '../lib/query'
import { toast } from '../lib/toast'

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function EmailCell({ customer }: { customer: Customer }) {
  const [draft, setDraft] = useState<string | null>(null) // null = not editing
  const [invalid, setInvalid] = useState(false)
  const save = useMutation({
    mutationFn: (email: string) => updateCustomerEmail(customer.customer_id, email),
    onSuccess: (updated) => {
      invalidate('customers', 'reminder-preview')
      toast(`Email for ${updated.name} is now ${updated.contact_email}.`, 'success')
      setDraft(null)
    },
  })

  if (draft === null) {
    return (
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="break-all">{customer.contact_email}</span>
        {customer.email_is_placeholder && <Badge tone="amber">placeholder address</Badge>}
        {customer.email_status === 'bouncing' && <Badge tone="red">bouncing</Badge>}
        <Button
          size="sm"
          variant="ghost"
          aria-label={`Edit email for ${customer.name}`}
          onClick={() => {
            save.reset()
            setInvalid(false)
            setDraft(customer.contact_email)
          }}
        >
          Edit
        </Button>
      </div>
    )
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const email = (draft ?? '').trim().toLowerCase()
    if (!EMAIL.test(email)) return setInvalid(true)
    if (email === customer.contact_email) return setDraft(null)
    save.mutate(email)
  }

  return (
    <form onSubmit={submit} noValidate>
      <div className="flex items-center gap-1.5">
        <input
          type="email"
          autoFocus
          aria-label={`Email for ${customer.name}`}
          aria-invalid={invalid || save.isError}
          value={draft}
          onChange={(event) => {
            setDraft(event.target.value)
            setInvalid(false)
          }}
          onKeyDown={(event) => event.key === 'Escape' && setDraft(null)}
          className={`${inputClass} w-56`}
        />
        <Button type="submit" size="sm" variant="primary" loading={save.isPending}>
          Save
        </Button>
        <Button size="sm" disabled={save.isPending} onClick={() => setDraft(null)}>
          Cancel
        </Button>
      </div>
      <div className="mt-1">
        {invalid && <InlineError>Enter a valid email address, like name@company.com.</InlineError>}
        {save.isError && <InlineError>{errorMessage(save.error)}</InlineError>}
      </div>
    </form>
  )
}

export default function Customers() {
  const query = useQuery({ queryKey: ['customers'], queryFn: listCustomers })

  let body: ReactNode
  if (query.isPending) body = <Loading rows={9} />
  else if (query.isError) body = <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  else if (query.data.length === 0)
    body = <EmptyState title="No customers">Reset the demo data to load the seed customers.</EmptyState>
  else
    body = (
      <Table caption="Customers">
        <thead>
          <tr>
            <Th>Customer</Th>
            <Th>Contact</Th>
            <Th>Email</Th>
            <Th>Currency</Th>
            <Th right>Open balance</Th>
            <Th right>Overdue</Th>
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {query.data.map((customer) => (
            <tr key={customer.customer_id}>
              <Td>
                <div className="font-medium">{customer.name}</div>
                <div className="text-xs text-zinc-500">
                  {customer.customer_id} · {customer.city}, {customer.country}
                </div>
              </Td>
              <Td>
                <div>{customer.contact_name}</div>
                <div className="text-xs text-zinc-500">{customer.phone}</div>
              </Td>
              <Td>
                <EmailCell customer={customer} />
              </Td>
              <Td>{customer.currency}</Td>
              <Td num>
                <div>{formatMoney(customer.open_balance, customer.currency)}</div>
                <div className="text-xs text-zinc-500">
                  {customer.open_invoice_count} open {customer.open_invoice_count === 1 ? 'invoice' : 'invoices'}
                </div>
              </Td>
              <Td num>
                {customer.overdue_count > 0 ? (
                  <Badge tone="red">{customer.overdue_count} overdue</Badge>
                ) : (
                  <span className="text-zinc-400">0</span>
                )}
              </Td>
            </tr>
          ))}
        </tbody>
      </Table>
    )

  return (
    <>
      <PageHeader
        title="Customers"
        description="The agent emails the address shown here. Placeholder addresses are never emailed."
      />
      {body}
    </>
  )
}
