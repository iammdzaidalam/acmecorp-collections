import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { getOrganization } from '../api/client'
import { Badge } from '../components/Badge'
import { ErrorState, Loading } from '../components/Feedback'
import { PageHeader } from '../components/PageHeader'
import { cardClass } from '../components/styles'

/** "swift_code" → "Swift code". Keys come from the organization document. */
const label = (key: string) => {
  const text = key.replaceAll('_', ' ')
  const sentence = text.charAt(0).toUpperCase() + text.slice(1)
  return sentence.replace(/\b(ifsc|tds|swift)\b/gi, (word) => word.toUpperCase())
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={`${cardClass} p-4`}>
      <h2 className="mb-3 font-semibold">{title}</h2>
      {children}
    </section>
  )
}

function Fields({ rows, mono }: { rows: [string, ReactNode][]; mono?: boolean }) {
  return (
    <dl className="grid grid-cols-[9rem_1fr] gap-x-4 gap-y-2">
      {rows.map(([term, value]) => (
        <div key={term} className="contents">
          <dt className="text-zinc-500">{term}</dt>
          <dd className={mono ? 'font-mono text-[13px]' : ''}>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

export default function Organization() {
  const query = useQuery({ queryKey: ['organization'], queryFn: getOrganization })

  let body: ReactNode
  if (query.isPending) body = <Loading />
  else if (query.isError) body = <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  else {
    const org = query.data
    body = (
      <div className="grid gap-4 xl:grid-cols-2">
        <Section title="Details">
          <Fields
            rows={[
              ['Name', org.name],
              ['Address', org.address],
              ['Accounts contact', org.accounts_contact_name],
              ['Accounts email', org.accounts_email],
              ['Phone', org.phone],
              ['Default currency', org.default_currency],
              ['Accepted currencies', org.accepted_currencies.join(', ')],
            ]}
          />
        </Section>
        <Section title="Bank details">
          <Fields mono rows={Object.entries(org.bank_details).map(([key, value]) => [label(key), value])} />
        </Section>
        <Section title="Payment methods">
          <p className="mb-3 text-zinc-700">{org.payment_terms}</p>
          <ul className="flex flex-wrap gap-1.5">
            {org.payment_methods.map((method) => (
              <li key={method}>
                <Badge>{method}</Badge>
              </li>
            ))}
          </ul>
        </Section>
        <Section title="Policies">
          <Fields rows={Object.entries(org.policies).map(([key, value]) => [label(key), value])} />
        </Section>
      </div>
    )
  }

  return (
    <>
      <PageHeader title="Organization" description="Who the agent writes as, and the facts it may quote." />
      {body}
    </>
  )
}
