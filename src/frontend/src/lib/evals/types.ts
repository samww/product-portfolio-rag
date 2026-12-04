export type QuestionType = 'lookup' | 'dependency' | 'aggregate' | 'unanswerable'

export interface EvalQuestion {
  id: string
  type: QuestionType
  question: string
  /** The answer must contain every entry, and every name in a nested list. */
  names: (string | string[])[]
  /** Whole dollars or ratios, sent as strings to keep their exact value. */
  figures: string[]
  complete_list: boolean
}

export interface EvalResult {
  id: string
  type: QuestionType
  question: string
  result: 'pass' | 'known_gap' | 'fail' | 'error'
  answer_score: { passed: boolean; found: number; total: number; missing: string[]; unexpected: string[] } | null
  retrieval_score: { passed: boolean; met: number; total: number; missing: string[] } | null
  answer: string | null
  error: string | null
}

export interface SavedResults {
  questions: EvalQuestion[]
  baseline: { date: string; chat_model: string; results: EvalResult[] }
}
