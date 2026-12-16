import { useQuery } from '@tanstack/react-query'
import { request } from '@/api/client'
import type { components } from '@/api/schema'

type Schemas = components['schemas']

export type UsageSummary = Schemas['UsageSummary']

export function useUsageSummary(days: number) {
  return useQuery({
    queryKey: ['admin', 'usage', days],
    queryFn: () => request<UsageSummary>(`/stats/summary?days=${days}`),
    refetchInterval: 60_000,
  })
}

export function reportVisit(visitorId: string) {
  return request('/stats/visit', {
    method: 'POST',
    body: JSON.stringify({ visitor_id: visitorId }),
  })
}
