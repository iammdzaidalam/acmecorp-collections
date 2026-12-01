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
    <main className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className={`${cardClass} w-full max-w-sm p-6`}>
        <h1 className="text-lg font-semibold tracking-tight">AcmeCorp Accounts</h1>
        <p className="mt-1 text-zinc-500">Sign in with the admin password.</p>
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
          className={`${inputClass} w-full`}
        />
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
    </main>
  )
}
