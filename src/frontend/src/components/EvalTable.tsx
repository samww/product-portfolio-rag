import { useState } from 'react'
import { EvalDetails } from './EvalDetails'
import { QUESTION_TYPES } from '../lib/evals'
import type { EvalQuestion, EvalResult, EvalRow } from '../lib/evals'

const RESULT: Record<EvalResult['result'], { label: string; className: string }> = {
  pass: { label: 'Pass', className: 'bg-emerald-500/15 text-emerald-300 border-emerald-600' },
  known_gap: { label: 'Known gap', className: 'bg-amber-500/15 text-amber-300 border-amber-500' },
  fail: { label: 'Fail', className: 'bg-red-500/20 text-red-300 border-red-500' },
  error: { label: 'Error', className: 'bg-slate-700 text-slate-200 border-slate-500' },
}

function ResultPill({ result }: { result: EvalResult['result'] }) {
  const { label, className } = RESULT[result]
  return (
    <span className={`inline-block whitespace-nowrap px-2 py-0.5 rounded-full text-xs font-semibold border ${className}`}>
      {label}
    </span>
  )
}

/** On a phone each row stacks into a card, so counts carry their own label there. */
function CountCell({ label, children }: { label: string; children: string }) {
  return (
    <td className="inline-block md:table-cell pr-3 md:pr-4 pb-3 md:py-3 align-top whitespace-nowrap tabular-nums text-xs leading-6 md:text-sm text-slate-300">
      <span className="md:hidden text-slate-400">{label}: </span>
      {children}
    </td>
  )
}

interface RowProps {
  row: EvalRow
  runDisabled: boolean
  onRun: (question: EvalQuestion) => void
}

function Row({ row, runDisabled, onRun }: RowProps) {
  const [expanded, setExpanded] = useState(false)
  const { question, saved, current, running } = row
  const { answer_score: answer, retrieval_score: retrieval } = current

  return (
    <>
      <tr className="block md:table-row border-t border-slate-800 px-4 md:px-0">
        <td className="block md:table-cell pt-3 pb-2 md:py-3 md:pl-4 pr-4 align-top">
          <button
            aria-expanded={expanded}
            onClick={() => setExpanded(e => !e)}
            className="flex items-start gap-2 text-left text-slate-100 hover:text-white cursor-pointer"
          >
            <span aria-hidden="true" className={`text-slate-400 transition-transform ${expanded ? 'rotate-90' : ''}`}>›</span>
            {question.question}
          </button>
          {current.error && (
            <p className="mt-1 ml-3 text-xs text-slate-300">This test couldn’t run: {current.error}</p>
          )}
        </td>
        <td className="inline-block md:table-cell pr-3 md:pr-4 pb-3 md:py-3 align-top">
          <ResultPill result={current.result} />
          {current.result !== saved.result && (
            <span className="block mt-1 whitespace-nowrap text-xs text-slate-300">Saved result: {RESULT[saved.result].label}</span>
          )}
        </td>
        <CountCell label="Retrieval">{retrieval ? `${retrieval.met} of ${retrieval.total}` : '–'}</CountCell>
        <CountCell label="Answer">{answer ? `${answer.found} of ${answer.total}` : '–'}</CountCell>
        <td className="block md:table-cell px-0 pb-4 md:py-2 md:pr-4 align-top md:text-right">
          <button
            aria-label={`Run test: ${question.question}`}
            disabled={running || runDisabled}
            onClick={() => onRun(question)}
            className="w-full md:w-24 px-3 py-1.5 rounded-md border border-slate-600 text-xs font-semibold text-slate-200 hover:bg-slate-700 disabled:opacity-50 disabled:hover:bg-transparent transition-colors cursor-pointer disabled:cursor-default"
          >
            {running ? 'Running…' : 'Run'}
          </button>
        </td>
      </tr>
      {expanded && (
        <tr className="block md:table-row">
          <td colSpan={5} className="block md:table-cell px-4 pt-1 pb-5 md:pl-7">
            <EvalDetails row={row} />
          </td>
        </tr>
      )}
    </>
  )
}

interface Props {
  rows: EvalRow[]
  runDisabled: boolean
  onRun: (question: EvalQuestion) => void
}

export function EvalTable({ rows, runDisabled, onRun }: Props) {
  return (
    <div className="bg-slate-900 border border-slate-700 rounded-lg overflow-hidden">
      <table className="block md:table w-full text-sm">
        <thead className="hidden md:table-header-group">
          <tr className="text-left text-xs text-slate-400">
            <th className="py-3 pl-4 pr-4 font-medium">Question</th>
            <th className="w-44 py-3 pr-4 font-medium">Result</th>
            <th className="py-3 pr-4 font-medium">Retrieval</th>
            <th className="py-3 pr-4 font-medium">Answer</th>
            <th className="py-3 pr-4"><span className="sr-only">Run</span></th>
          </tr>
        </thead>
        {QUESTION_TYPES.map(({ type, label }) => (
          <tbody key={type} className="block md:table-row-group">
            <tr className="block md:table-row bg-slate-800 border-t border-slate-700">
              <th scope="rowgroup" colSpan={5} className="block md:table-cell px-4 py-2 text-left font-semibold text-white">
                {label}
              </th>
            </tr>
            {rows.filter(r => r.question.type === type).map(r => <Row key={r.question.id} row={r} runDisabled={runDisabled} onRun={onRun} />)}
          </tbody>
        ))}
      </table>
    </div>
  )
}
