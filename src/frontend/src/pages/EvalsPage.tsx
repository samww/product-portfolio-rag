import { EvalPanels } from '../components/EvalPanels'
import { EvalTable } from '../components/EvalTable'
import { EvalTiles } from '../components/EvalTiles'
import { useEvals } from '../lib/evals'
import type { EvalRow, SavedResults } from '../lib/evals'

function formatDate(isoDate: string) {
  return new Date(isoDate).toLocaleDateString('en-GB', { dateStyle: 'long', timeZone: 'UTC' })
}

/** Says where the results shown came from. A test that couldn't run still counts as live. */
function describeSource(rows: EvalRow[], { date, chat_model }: SavedResults['baseline']) {
  const saved = `${formatDate(date)}, using ${chat_model}.`
  const live = rows.filter(r => r.current !== r.saved).length
  if (live === 0) return `Saved results from ${saved}`
  const count = `Live results: ${live} of ${rows.length}.`
  return live === rows.length ? count : `${count} The rest were saved on ${saved}`
}

export function EvalsPage() {
  const { data, loadFailed, rows, fullRun, run, runAll } = useEvals()

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 py-8 sm:py-12">
      <header className="mb-8">
        <h1 className="text-3xl font-bold text-white tracking-tight mb-2">Evals</h1>
        <p className="text-slate-400 text-sm">
          Fixed questions run through the same pipeline as chat, with retrieval and answers scored separately.
        </p>
      </header>

      <main className="space-y-6">
        {loadFailed && (
          <p role="alert" className="text-sm text-red-300">
            Couldn’t load the saved results. Reload the page to try again.
          </p>
        )}
        {data && (
          <>
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="text-sm text-slate-300">
                <p>{describeSource(rows, data.baseline)}</p>
                <p role="status" className="text-slate-400">
                  {fullRun
                    ? `Running: ${fullRun.finished} of ${fullRun.total} finished.`
                    : 'Run them again to replace what’s shown here. The saved results don’t change.'}
                </p>
              </div>
              <button
                disabled={fullRun !== null || rows.some(r => r.running)}
                onClick={runAll}
                className="px-4 py-2 bg-violet-600 hover:bg-violet-500 disabled:opacity-50 rounded-lg text-sm font-semibold text-white transition-colors cursor-pointer disabled:cursor-default"
              >
                Run evals
              </button>
            </div>
            <EvalTiles rows={rows} />
            <EvalPanels />
            <EvalTable rows={rows} runDisabled={fullRun !== null} onRun={run} />
          </>
        )}
      </main>
    </div>
  )
}
