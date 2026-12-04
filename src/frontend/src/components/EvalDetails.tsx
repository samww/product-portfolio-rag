import type { ReactNode } from 'react'
import Markdown from 'react-markdown'
import { Link } from 'react-router-dom'
import type { EvalRow } from '../lib/evals'

function formatFigure(figure: string) {
  return Number(figure) >= 1000 ? `$${Number(figure).toLocaleString('en-US')}` : figure
}

function Section({ heading, children }: { heading: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="text-xs font-semibold text-slate-400 mb-1">{heading}</h3>
      {children}
    </div>
  )
}

function List({ items }: { items: string[] }) {
  return (
    <ul className="list-disc pl-5 space-y-0.5">
      {items.map(item => <li key={item}>{item}</li>)}
    </ul>
  )
}

/** The scorer joins a nested list with a slash, which means "all" in an answer and "any" in retrieval. */
const joined = (entries: string[], word: 'and' | 'or') => entries.map(e => e.replaceAll(' / ', ` ${word} `))

export function EvalDetails({ row }: { row: EvalRow }) {
  const { question, current } = row
  const expected = [
    ...question.names.map(n => (typeof n === 'string' ? n : n.join(' and '))),
    ...question.figures.map(formatFigure),
  ]
  const missing = current.answer_score?.missing ?? []
  const unexpected = current.answer_score?.unexpected ?? []
  const notRetrieved = current.retrieval_score?.missing ?? []

  return (
    <section
      aria-label={`Details: ${question.question}`}
      className="grid md:grid-cols-2 gap-x-8 gap-y-4 text-sm text-slate-200 break-words"
    >
      <div className="space-y-4 min-w-0">
        <Section heading="Expected answer">
          {question.type === 'unanswerable' ? (
            <p>The data doesn’t contain this, so chat should say it can’t determine the answer.</p>
          ) : (
            <>
              <List items={expected} />
              {question.complete_list && (
                <p className="mt-1 text-slate-400">
                  This is a complete list. Naming any other record of the same kind fails the test, unless the
                  question names it.
                </p>
              )}
            </>
          )}
        </Section>
        {missing.length > 0 && question.type !== 'unanswerable' && (
          <Section heading="Missing from the answer"><List items={joined(missing, 'and')} /></Section>
        )}
        {unexpected.length > 0 && (
          <Section heading="Named but not expected"><List items={unexpected} /></Section>
        )}
        {notRetrieved.length > 0 && (
          <Section heading="Records not retrieved"><List items={joined(notRetrieved, 'or')} /></Section>
        )}
      </div>
      <div className="min-w-0">
        {current.answer && (
          <Section heading="Actual answer">
            <div className="prose prose-invert prose-sm max-w-none text-slate-200 prose-p:my-2 prose-ul:my-2 prose-ol:my-2 prose-li:my-0.5">
              <Markdown>{current.answer}</Markdown>
            </div>
          </Section>
        )}
      </div>
      <p className="md:col-span-2">
        <Link
          to={`/embeddings?q=${encodeURIComponent(question.question)}`}
          target="_blank" // leaving this page would stop a run and lose its results
          rel="noreferrer"
          className="text-violet-300 underline underline-offset-2 hover:text-violet-200"
        >
          Open this question on the Embeddings page, then click Ask to see which records were retrieved
        </Link>
      </p>
    </section>
  )
}
