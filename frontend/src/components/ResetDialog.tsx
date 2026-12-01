import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { errorMessage, resetDemoData } from '../api/client'
import { queryClient } from '../lib/query'
import { toast } from '../lib/toast'
import { Button } from './Button'
import { Dialog } from './Dialog'
import { InlineError } from './Feedback'

export function ResetDialog({ onClose }: { onClose: () => void }) {
  const [keepEmails, setKeepEmails] = useState(true)
  const reset = useMutation({
    mutationFn: () => resetDemoData(keepEmails),
    onSuccess: (result) => {
      void queryClient.invalidateQueries()
      toast(`Demo data reset: ${result.customers} customers, ${result.invoices} invoices.`, 'success')
      onClose()
    },
  })

  return (
    <Dialog
      title="Reset demo data"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="danger" loading={reset.isPending} onClick={() => reset.mutate()}>
            Reset demo data
          </Button>
        </>
      }
    >
      <p>This restores customers and invoices to the seed data and permanently clears:</p>
      <ul className="mt-2 list-disc space-y-0.5 pl-5 text-zinc-700">
        <li>conversations and their messages</li>
        <li>Needs attention items</li>
        <li>uploaded bank statements</li>
        <li>applied payments, promised dates and reminder history</li>
      </ul>
      <label className="mt-4 flex items-start gap-2">
        <input
          type="checkbox"
          className="mt-0.5 accent-teal-700"
          checked={keepEmails}
          onChange={(event) => setKeepEmails(event.target.checked)}
        />
        <span>
          Keep edited customer email addresses
          <span className="block text-xs text-zinc-500">
            Untick to restore the placeholder addresses from the seed file.
          </span>
        </span>
      </label>
      {reset.isError && (
        <div className="mt-3">
          <InlineError>{errorMessage(reset.error)}</InlineError>
        </div>
      )}
    </Dialog>
  )
}
