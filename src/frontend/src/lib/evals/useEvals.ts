import { useEffect, useRef, useState } from 'react'
import { fetchSavedResults, runTest } from './api'
import type { EvalQuestion, EvalResult, SavedResults } from './types'

const CONCURRENT_TESTS = 4

export interface EvalRow {
  question: EvalQuestion
  /** The result from the baseline. */
  saved: EvalResult
  /** The result to show: the latest live one, or the saved one until there is one. */
  current: EvalResult
  running: boolean
}

export function useEvals() {
  const [data, setData] = useState<SavedResults | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [live, setLive] = useState<Record<string, EvalResult>>({})
  const [running, setRunning] = useState<string[]>([])
  const [fullRun, setFullRun] = useState<{ finished: number; total: number } | null>(null)
  const onPage = useRef(true)

  useEffect(() => {
    onPage.current = true
    fetchSavedResults().then(setData, () => setLoadFailed(true))
    return () => { onPage.current = false }
  }, [])

  async function run(question: EvalQuestion) {
    setRunning(ids => [...ids, question.id])
    const result = await runTest(question)
    setLive(results => ({ ...results, [question.id]: result }))
    setRunning(ids => ids.filter(id => id !== question.id))
  }

  async function runAll() {
    const waiting = [...(data?.questions ?? [])]
    setFullRun({ finished: 0, total: waiting.length })
    const runWaiting = async () => {
      while (onPage.current) {
        const next = waiting.shift()
        if (!next) return
        await run(next)
        setFullRun(r => r && { ...r, finished: r.finished + 1 })
      }
    }
    await Promise.all(Array.from({ length: CONCURRENT_TESTS }, runWaiting))
    setFullRun(null)
  }

  const savedById = new Map(data?.baseline.results.map(r => [r.id, r]))
  const rows: EvalRow[] = (data?.questions ?? []).flatMap(question => {
    const saved = savedById.get(question.id)
    if (!saved) return []
    return [{ question, saved, current: live[question.id] ?? saved, running: running.includes(question.id) }]
  })
  return { data, loadFailed, rows, fullRun, run, runAll }
}
