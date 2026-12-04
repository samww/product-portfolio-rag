import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { routes } from '../routes'
import type { EvalQuestion, EvalResult, SavedResults } from '../lib/evals'

function question(id: string, type: EvalQuestion['type'], extra: Partial<EvalQuestion> = {}): EvalQuestion {
  return { id, type, question: `${id} question?`, names: [], figures: [], complete_list: false, ...extra }
}

function result(q: EvalQuestion, outcome: EvalResult['result'], extra: Partial<EvalResult> = {}): EvalResult {
  const passed = outcome === 'pass'
  return {
    id: q.id, type: q.type, question: q.question, result: outcome, error: null,
    answer: `${q.id} saved answer`,
    answer_score: { passed, found: passed ? 1 : 0, total: 1, missing: [], unexpected: [] },
    retrieval_score: q.type === 'unanswerable' ? null : { passed, met: passed ? 1 : 0, total: 1, missing: [] },
    ...extra,
  }
}

const OWNER = question('owner', 'lookup', { names: ['Platform Engineering'] })
const COST = question('cost', 'lookup', { figures: ['1200000', '1.769'] })
const DEPENDS = question('depends', 'dependency', { names: ['ReportFactory'], complete_list: true })
const OVERLAP = question('overlap', 'aggregate', {
  question: "What's overlapping & why?",
  names: [['PanelIQ', 'SegmentBuilder'], 'InsightHub'],
})
const OWNERLESS = question('ownerless', 'aggregate', { names: ['ContractVault'] })
const CHURN = question('churn', 'unanswerable')
const QUESTIONS = [OWNER, COST, DEPENDS, OVERLAP, OWNERLESS, CHURN]

const SAVED: SavedResults = {
  questions: QUESTIONS,
  baseline: {
    date: '2026-12-04',
    chat_model: 'gpt-test',
    results: [
      result(OWNER, 'pass', { answer: 'It is **Platform Engineering**.' }),
      result(COST, 'pass'),
      result(DEPENDS, 'fail', {
        answer_score: { passed: false, found: 1, total: 1, missing: [], unexpected: ['AuthService'] },
        retrieval_score: { passed: true, met: 1, total: 1, missing: [] },
      }),
      result(OVERLAP, 'known_gap', {
        answer_score: { passed: false, found: 1, total: 2, missing: ['PanelIQ / SegmentBuilder'], unexpected: [] },
        retrieval_score: { passed: false, met: 0, total: 1, missing: ['PanelIQ / SegmentBuilder'] },
      }),
      result(OWNERLESS, 'pass'),
      result(CHURN, 'pass'),
    ],
  },
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

/** Fake API whose runs stay open until the test settles them. */
function fakeApi() {
  const runs: { id: string; settle: (response: Response) => Promise<void>; fail: () => Promise<void> }[] = []
  vi.stubGlobal('fetch', vi.fn((url: string, init?: RequestInit) => {
    if (url === '/evals/results') return Promise.resolve(json(SAVED))
    const id = /^\/evals\/run\/(.+)$/.exec(url)?.[1]
    if (!id || init?.method !== 'POST') throw new Error(`Unexpected request: ${url}`)
    return new Promise<Response>((resolve, reject) => {
      runs.push({
        id,
        settle: response => act(async () => resolve(response)),
        fail: () => act(async () => reject(new TypeError('Failed to fetch'))),
      })
    })
  }))
  return runs
}

async function openPage() {
  const view = render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/evals'] })} />)
  await screen.findByRole('table')
  return view
}

const toggle = (q: EvalQuestion) => screen.getByRole('button', { name: q.question })
const row = (q: EvalQuestion) => toggle(q).closest('tr')!
const runButton = (q: EvalQuestion) => screen.getByRole('button', { name: `Run test: ${q.question}` })
const runAllButton = () => screen.getByRole('button', { name: /^Run evals/ })
const tile = (name: string) => screen.getByRole('group', { name })

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('EvalsPage — saved results', () => {
  it('is linked from the navigation bar', async () => {
    fakeApi()
    await openPage()
    expect(within(screen.getByRole('navigation')).getByRole('link', { name: 'Evals' })).toHaveAttribute('href', '/evals')
  })

  it('opens with the saved date, model, scores and grouped results, without running anything', async () => {
    const runs = fakeApi()
    await openPage()

    expect(screen.getByText('Saved results from 4 December 2026, using gpt-test.')).toBeInTheDocument()
    expect(screen.queryByText(/live/i)).not.toBeInTheDocument()
    expect(tile('Lookup')).toHaveTextContent(/Retrieval2\/2.*Answers2\/2/)
    expect(tile('Dependency')).toHaveTextContent(/Retrieval1\/1.*Answers0\/1/)
    expect(tile('Aggregate')).toHaveTextContent(/Retrieval1\/2.*Answers1\/2/)
    expect(tile('Unanswerable')).toHaveTextContent(/RetrievalNot scored.*Answers1\/1/)

    const groups = within(screen.getByRole('table')).getAllByRole('rowgroup').slice(1)
    expect(groups.map(g => within(g).getAllByRole('button', { expanded: false }).length)).toEqual([2, 1, 2, 1])
    expect(row(OVERLAP)).toHaveTextContent('1 of 2')
    expect(row(OVERLAP)).toHaveTextContent('0 of 1')
    expect(runs).toHaveLength(0)
  })

  it('shows known gaps in amber and fails in red', async () => {
    fakeApi()
    await openPage()
    expect(within(row(OVERLAP)).getByText('Known gap').className).toMatch(/amber/)
    expect(within(row(DEPENDS)).getByText('Fail').className).toMatch(/red/)
  })

  it('says so when the saved results cannot be loaded', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({ detail: 'x' }, 500)))
    render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/evals'] })} />)
    expect(await screen.findByRole('alert')).toHaveTextContent(/couldn’t load/i)
  })
})

describe('EvalsPage — expanded row', () => {
  async function expand(q: EvalQuestion) {
    const user = userEvent.setup()
    fakeApi()
    await openPage()
    await user.click(toggle(q))
    expect(toggle(q)).toHaveAttribute('aria-expanded', 'true')
    return within(screen.getByRole('region', { name: `Details: ${q.question}` }))
  }
  const section = (details: ReturnType<typeof within>, heading: string) =>
    details.getByRole('heading', { name: heading }).parentElement!

  it('shows the expected answer, the actual answer and what was missing', async () => {
    const details = await expand(OVERLAP)
    expect(section(details, 'Expected answer')).toHaveTextContent('PanelIQ and SegmentBuilder')
    expect(section(details, 'Expected answer')).toHaveTextContent('InsightHub')
    expect(section(details, 'Expected answer')).not.toHaveTextContent(/complete list/i)
    expect(section(details, 'Actual answer')).toHaveTextContent('overlap saved answer')
    expect(section(details, 'Missing from the answer')).toHaveTextContent('PanelIQ and SegmentBuilder')
    expect(section(details, 'Records not retrieved')).toHaveTextContent('PanelIQ or SegmentBuilder')
  })

  it('renders the answer as Markdown', async () => {
    const details = await expand(OWNER)
    expect(within(section(details, 'Actual answer')).getByText('Platform Engineering').tagName).toBe('STRONG')
    expect(details.queryByRole('heading', { name: 'Missing from the answer' })).not.toBeInTheDocument()
    expect(details.queryByRole('heading', { name: 'Records not retrieved' })).not.toBeInTheDocument()
  })

  it('formats expected figures as dollars or ratios', async () => {
    const details = await expand(COST)
    expect(section(details, 'Expected answer')).toHaveTextContent('$1,200,000')
    expect(within(section(details, 'Expected answer')).getByText('1.769')).toBeInTheDocument()
  })

  it('explains a complete list and shows names that should not be there', async () => {
    const details = await expand(DEPENDS)
    expect(section(details, 'Expected answer')).toHaveTextContent(
      'This is a complete list. Naming any other record of the same kind fails the test, unless the question names it.',
    )
    expect(section(details, 'Named but not expected')).toHaveTextContent('AuthService')
  })

  it('says chat should not be able to answer an unanswerable question', async () => {
    const details = await expand(CHURN)
    expect(section(details, 'Expected answer')).toHaveTextContent('chat should say it can’t determine the answer')
  })

  it('links to the question on the Embeddings page in a new tab, so live results are kept', async () => {
    const details = await expand(OVERLAP)
    const link = details.getByRole('link', { name: /Embeddings page.*click Ask/ })
    const url = new URL(link.getAttribute('href')!, 'http://x')
    expect(url.pathname).toBe('/embeddings')
    expect([...url.searchParams]).toEqual([['q', OVERLAP.question]])
    expect(link).toHaveAttribute('target', '_blank')
  })
})

describe('EvalsPage — running one test', () => {
  it('updates only its own row and the tiles', async () => {
    const user = userEvent.setup()
    const runs = fakeApi()
    await openPage()
    const others = QUESTIONS.filter(q => q !== OVERLAP)
    const before = others.map(q => row(q).textContent)

    await user.click(runButton(OVERLAP))
    expect(runs.map(r => r.id)).toEqual(['overlap'])
    expect(runButton(OVERLAP)).toBeDisabled()
    expect(runButton(OVERLAP)).toHaveTextContent('Running…')
    expect(runButton(OWNER)).toBeEnabled()
    expect(runAllButton()).toBeDisabled()
    expect(row(OVERLAP)).toHaveTextContent('Known gap')

    await runs[0].settle(json(result(OVERLAP, 'pass', { answer: 'A new live answer' })))
    expect(within(row(OVERLAP)).getByText('Pass')).toBeInTheDocument()
    expect(runButton(OVERLAP)).toBeEnabled()
    expect(runAllButton()).toBeEnabled()
    expect(tile('Aggregate')).toHaveTextContent(/Retrieval2\/2.*Answers2\/2/)
    expect(others.map(q => row(q).textContent)).toEqual(before)

    await user.click(toggle(OVERLAP))
    expect(screen.getByText('A new live answer')).toBeInTheDocument()
  })

  it.each([
    ['a closed gap', OVERLAP, 'pass', 'Saved result: Known gap'],
    ['a known gap that becomes a fail', OVERLAP, 'fail', 'Saved result: Known gap'],
    ['a regression', OWNER, 'fail', 'Saved result: Pass'],
  ] as const)('marks %s as different from the baseline', async (_, q, outcome, label) => {
    const user = userEvent.setup()
    const runs = fakeApi()
    await openPage()
    expect(screen.queryByText(/Saved result:/)).not.toBeInTheDocument()

    await user.click(runButton(q))
    await runs[0].settle(json(result(q, outcome)))
    expect(within(row(q)).getByText(label)).toBeInTheDocument()
  })

  it('does not mark a result that matches the baseline', async () => {
    const user = userEvent.setup()
    const runs = fakeApi()
    await openPage()
    await user.click(runButton(OWNER))
    await runs[0].settle(json(result(OWNER, 'pass')))
    expect(runButton(OWNER)).toBeEnabled()
    expect(screen.queryByText(/Saved result:/)).not.toBeInTheDocument()
  })
})

describe('EvalsPage — live results in the header', () => {
  it('counts each live result once, including errors, and says the rest are saved', async () => {
    const user = userEvent.setup()
    const runs = fakeApi()
    await openPage()

    await user.click(runButton(OWNER))
    expect(screen.queryByText(/Live results/)).not.toBeInTheDocument()
    await runs[0].settle(json(result(OWNER, 'pass')))
    expect(screen.getByText('Live results: 1 of 6. The rest were saved on 4 December 2026, using gpt-test.')).toBeInTheDocument()

    await user.click(runButton(OWNER))
    await runs[1].settle(json(result(OWNER, 'pass')))
    expect(screen.getByText(/Live results: 1 of 6/)).toBeInTheDocument()

    await user.click(runButton(COST))
    await runs[2].fail()
    expect(screen.getByText(/Live results: 2 of 6/)).toBeInTheDocument()
  })
})

describe('EvalsPage — full run', () => {
  it('sends every test once, four at a time, and disables the Run buttons until the end', async () => {
    const user = userEvent.setup()
    const runs = fakeApi()
    await openPage()
    const allDisabled = () => {
      expect(runAllButton()).toBeDisabled()
      QUESTIONS.forEach(q => expect(runButton(q)).toBeDisabled())
    }

    await user.click(runAllButton())
    expect(runs).toHaveLength(4)
    allDisabled()
    expect(screen.getByRole('status')).toHaveTextContent('0 of 6 finished')

    await runs[2].settle(json(result(DEPENDS, 'pass')))
    expect(runs).toHaveLength(5)
    expect(within(row(DEPENDS)).getByText('Pass')).toBeInTheDocument()
    expect(within(row(OVERLAP)).getByText('Known gap')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('1 of 6 finished')
    allDisabled()

    for (let i = 0; i < 6; i++) {
      if (i === 2) continue
      await runs[i].settle(json(result(QUESTIONS[i], 'pass')))
      if (i < 5) allDisabled()
    }
    expect(runs.map(r => r.id)).toEqual(QUESTIONS.map(q => q.id))
    expect(screen.getByText('Live results: 6 of 6.')).toBeInTheDocument()
    expect(runAllButton()).toBeEnabled()
    QUESTIONS.forEach(q => expect(runButton(q)).toBeEnabled())
    expect(tile('Aggregate')).toHaveTextContent(/Answers2\/2/)
  })

  it('shows tests that could not run as errors while the others continue', async () => {
    const user = userEvent.setup()
    const runs = fakeApi()
    await openPage()
    await user.click(runAllButton())

    await runs[0].settle(json({ detail: 'x' }, 503))
    await runs[1].fail()
    await runs[2].settle(json(result(DEPENDS, 'error', {
      answer: null, answer_score: null, retrieval_score: null, error: 'RateLimitError',
    })))
    await runs[3].settle(new Response('<html>not JSON</html>'))
    expect(runs).toHaveLength(6)
    await runs[4].settle(json(result(OWNERLESS, 'pass')))
    await runs[5].settle(json(result(CHURN, 'pass')))

    for (const q of [OWNER, COST, DEPENDS, OVERLAP]) {
      expect(within(row(q)).getByText('Error')).toBeInTheDocument()
    }
    expect(row(OWNER)).toHaveTextContent('503')
    expect(row(DEPENDS)).toHaveTextContent('RateLimitError')
    expect(row(OWNER)).toHaveTextContent('Saved result: Pass')
    expect(within(row(CHURN)).getByText('Pass')).toBeInTheDocument()
    expect(tile('Lookup')).toHaveTextContent(/Retrieval0\/2.*Answers0\/2/)
    expect(runAllButton()).toBeEnabled()
  })

  it('sends no more tests after the visitor leaves the page', async () => {
    const user = userEvent.setup()
    const runs = fakeApi()
    await openPage()
    await user.click(runAllButton())
    expect(runs).toHaveLength(4)

    await user.click(screen.getByRole('link', { name: 'Query' }))
    await waitFor(() => expect(screen.queryByRole('table')).not.toBeInTheDocument())
    for (const i of [0, 1, 2, 3]) await runs[i].settle(json(result(QUESTIONS[i], 'pass')))
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 20)) })
    expect(runs).toHaveLength(4)
  })
})
