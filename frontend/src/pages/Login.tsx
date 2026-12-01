import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { errorMessage, getToken, login } from '../api/client'
import { Button } from '../components/Button'
import { InlineError } from '../components/Feedback'
import { cardClass, inputClass, labelClass } from '../components/styles'

export default function Login() {
  const navigate = useNavigate()
  const [password, setPassword] = useState('')
  const signIn = useMutation({
    mutationFn: () => login(password),
    onSuccess: () => void navigate('/invoices', { replace: true }),
  })

  if (getToken()) return <Navigate to="/invoices" replace />

  function submit(event: FormEvent) {
    event.preventDefault()
    if (password) signIn.mutate()
  }

  return (
    <main className="grid min-h-screen lg:grid-cols-[5fr_6fr]">
      <section className="flex flex-col justify-center bg-teal-900 px-8 py-10 text-teal-50 lg:px-14">
        <p className="text-xs font-medium tracking-wide text-teal-200 uppercase">AcmeCorp Accounts</p>
        <h1 className="mt-3 max-w-md text-2xl font-semibold tracking-tight text-white">
          Collections and bank reconciliation
        </h1>
        <ul className="mt-6 max-w-md space-y-3 text-teal-100">
          <li>Chases overdue invoices by email, with every figure checked against the database.</li>
          <li>Answers routine customer replies and passes the rest to a person.</li>
          <li>Suggests an invoice for each bank receipt. Nothing is applied until you approve it.</li>
        </ul>
      </section>
      <section className="flex items-center justify-center p-6">
        <form onSubmit={submit} className={`${cardClass} w-full max-w-sm p-6`}>
          <h2 className="text-lg font-semibold tracking-tight">Sign in</h2>
          <p className="mt-1 text-zinc-500">Use the admin password.</p>
          <label htmlFor="password" className={`${labelClass} mt-5`}>
            Admin password
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            autoFocus
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            aria-invalid={signIn.isError}
            aria-describedby="password-hint"
            className={`${inputClass} w-full`}
          />
          <p id="password-hint" className="mt-1.5 text-xs text-zinc-500">
            It is the <code className="rounded bg-zinc-100 px-1 py-0.5">ADMIN_PASSWORD</code> value in{' '}
            <code className="rounded bg-zinc-100 px-1 py-0.5">.env</code>.
          </p>
          {signIn.isError && (
            <div className="mt-2">
              <InlineError>{errorMessage(signIn.error)}</InlineError>
            </div>
          )}
          <Button
            type="submit"
            variant="primary"
            loading={signIn.isPending}
            disabled={!password}
            className="mt-4 w-full"
          >
            Sign in
          </Button>
        </form>
      </section>
    </main>
  )
}
