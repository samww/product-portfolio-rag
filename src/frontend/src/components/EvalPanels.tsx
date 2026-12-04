const ADR_URL =
  'https://github.com/samww/product-portfolio-rag/blob/main/docs/overview/decisions.md#adr-8-semantic-top-k-retained-for-chat-despite-incomplete-aggregate-answers'

const PANEL = 'bg-slate-900 border border-slate-700 rounded-lg p-5 text-sm leading-relaxed text-slate-300'

export function EvalPanels() {
  return (
    <div className="grid md:grid-cols-2 gap-3">
      <section className={PANEL}>
        <h2 className="font-semibold text-white mb-2">Why aggregate questions fail</h2>
        <p>
          Chat sends the model the 8 applications and 8 products most similar to the question. That works for
          "who owns AuthService?" but not "which products have the highest ROI?", because similarity search can't
          rank by a number. DataLicensing leads at 2.90 but is never retrieved, so the answer is confident and
          wrong. This gap is deliberate: it shows where basic RAG breaks down.{' '}
          <a
            href={ADR_URL}
            target="_blank"
            rel="noreferrer"
            className="text-violet-300 underline underline-offset-2 hover:text-violet-200"
          >
            Read ADR 8
          </a>
        </p>
      </section>
      <section className={PANEL}>
        <h2 className="font-semibold text-white mb-2">How this would be fixed at scale</h2>
        <p>Sending all 44 documents would work here, but not with 100,000. Instead:</p>
        <ol className="list-decimal pl-5 mt-2 space-y-1">
          <li>
            <strong className="text-white">Plan:</strong> the model turns the question into a structured query, such
            as "products, sorted by ROI, top 5".
          </li>
          <li>
            <strong className="text-white">Run:</strong> code validates the query and runs it in a database over every
            record, including any totals.
          </li>
          <li>
            <strong className="text-white">Answer:</strong> the model writes the answer from those results, with
            similarity search still used for explanatory questions.
          </li>
        </ol>
      </section>
    </div>
  )
}
