import { QueryClient } from '@tanstack/react-query'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: false, staleTime: 10_000 },
  },
})

/** Refetch every query whose key starts with one of these names. */
export function invalidate(...names: string[]) {
  for (const name of names) void queryClient.invalidateQueries({ queryKey: [name] })
}
