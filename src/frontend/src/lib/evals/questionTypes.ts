import type { QuestionType } from './types'

/** In the order the page shows them. */
export const QUESTION_TYPES: { type: QuestionType; label: string; description: string }[] = [
  { type: 'lookup', label: 'Lookup', description: 'One fact about one record' },
  { type: 'dependency', label: 'Dependency', description: 'How records rely on each other' },
  { type: 'aggregate', label: 'Aggregate', description: 'Needs every matching record' },
  { type: 'unanswerable', label: 'Unanswerable', description: 'Not in the data, so chat should say so' },
]
