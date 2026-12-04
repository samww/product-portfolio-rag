import type { EvalQuestion, EvalResult, SavedResults } from './types'

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init)
  if (!res.ok) throw new Error(`The server returned ${res.status}`)
  return await res.json() as T
}

export const fetchSavedResults = () => requestJson<SavedResults>('/evals/results')

/** Runs one test. A request that fails becomes an error result, so it never stops the others. */
export async function runTest({ id, type, question }: EvalQuestion): Promise<EvalResult> {
  try {
    return await requestJson<EvalResult>(`/evals/run/${id}`, { method: 'POST' })
  } catch (cause) {
    const error = cause instanceof Error ? cause.message : 'The request failed'
    return { id, type, question, result: 'error', error, answer: null, answer_score: null, retrieval_score: null }
  }
}
