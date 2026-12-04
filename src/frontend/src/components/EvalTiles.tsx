import { QUESTION_TYPES } from '../lib/evals'
import type { EvalRow } from '../lib/evals'

function Score({ label, passed, total }: { label: string; passed: number; total: number }) {
  return (
    <div className="flex items-baseline justify-between gap-2">
      <dt className="text-xs text-slate-400">{label}</dt>
      <dd className="text-lg font-semibold tabular-nums text-white">{passed}/{total}</dd>
    </div>
  )
}

export function EvalTiles({ rows }: { rows: EvalRow[] }) {
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
      {QUESTION_TYPES.map(({ type, label, description }) => {
        const results = rows.filter(r => r.question.type === type).map(r => r.current)
        return (
          <div
            key={type}
            role="group"
            aria-label={label}
            className="flex flex-col bg-slate-900 border border-slate-700 rounded-lg p-4"
          >
            <h2 className="text-sm font-semibold text-white">{label}</h2>
            <p className="text-xs text-slate-400 mt-0.5 mb-3">{description}</p>
            <dl className="mt-auto space-y-1">
              {type === 'unanswerable' ? (
                <div className="flex items-baseline justify-between gap-2">
                  <dt className="text-xs text-slate-400">Retrieval</dt>
                  <dd className="text-xs leading-7 text-slate-400">Not scored</dd>
                </div>
              ) : (
                <Score
                  label="Retrieval"
                  passed={results.filter(r => r.retrieval_score?.passed).length}
                  total={results.length}
                />
              )}
              <Score label="Answers" passed={results.filter(r => r.result === 'pass').length} total={results.length} />
            </dl>
          </div>
        )
      })}
    </div>
  )
}
