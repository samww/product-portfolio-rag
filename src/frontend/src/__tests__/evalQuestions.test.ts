import { GROUPS } from '../components/queryGroups'

// A glob, not an import: the Docker build type-checks this file but has no src/evals.
const files = import.meta.glob<{ question: string }[]>('../../../evals/questions.json', {
  eager: true,
  import: 'default',
})
const evalQuestions = Object.values(files).flat().map(q => q.question)

describe('eval question set', () => {
  it.each(GROUPS.flatMap(g => g.chips))('includes the suggested query "%s" word for word', chip => {
    expect(evalQuestions).toContain(chip)
  })
})
