# Audit loop

An audit is a fresh session that tries to break a piece of work before it is committed. It is **one round** by default. It looks for false claims, wrong figures, lost test coverage and needless complexity, and ends with a short report and a handback to the implementer. The owner runs it with the three prompts below.

## Prompts (owner)

Each prompt returns another prompt to paste into the session that does the next step.

1. **Work done.** Give this to the implementer, then run the result in a **fresh** session:

   ```
   /handoff so another agent can audit the work you have done, per docs/agent/audit.md. the audit agent should also review for opportunities to simplify what is being proposed (and can interview me if necessary). list your own doubts for it to test first. keep handoff docs in scratch\audit. give me the prompt i should give the agent in plaintext
   ```

2. **Audit done**, after round 1 or round 2. Answer the auditor's questions first, then give it this and paste the result into the implementer's session:

   ```
   /handoff back to the implementing agent with the fixes and owner rulings from this audit, per docs/agent/audit.md. unless a fix is marked re-check, this is also its finish instruction. keep handoff docs in scratch\audit. give me the prompt i should give the agent in plaintext
   ```

3. **Only if a fix is marked re-check**, once the fixes are made. Give this to the implementer, run the result in a **fresh** session, then use prompt 2 again:

   ```
   /handoff back to the audit agent to re-check only the fixes marked re-check, per docs/agent/audit.md. this is the last round. keep handoff docs in scratch\audit. give me the prompt i should give the agent in plaintext
   ```

## What to audit

Audit where a defect would go unnoticed:

- a PRD or plan, before it is sliced or built
- retrieval, prompt, ingestion, scoring or financial calculation code, and hand-written expected answers
- changes that delete or weaken tests
- changes to auth, deployment, secrets or handling of untrusted input

Small docs, styling and dependency changes can skip it.

## Rules for both agents

- `scratch/` is gitignored and stays local. Never commit it or link to it from tracked files, issues or PRs.
- Work is normally **uncommitted** during an audit, so git cannot restore it. The auditor never edits the working tree, and never runs `git stash`, `git checkout`, `git restore`, `git reset` or `git clean` on it. To try a mutation, copy the repo's source to a temporary directory and change the copy.
- Ask the owner before anything that spends OpenAI credit, re-ingests data, deploys, or writes to GitHub.
- Neither agent commits, pushes or closes an issue as part of this loop (see [Finishing](#finishing-implementer)).

## Commissioning handoff (implementer)

Give the auditor:

- the subject: issue or PRD number, branch, base SHA, and either the head SHA or "uncommitted", listing any untracked files
- the owner's decisions so far, and where each is recorded. Write out any that exist only in the conversation
- **My doubts: test these first.** The claims you are least sure of, and why
- what you ran, with results, and what you did not verify
- the report path: `scratch/audit/<subject>-audit-r1.md`

Do not argue that the work is correct. The auditor is usually the same model as the implementer and shares its blind spots, so reasoning it can simply agree with weakens the audit.

## Auditing (auditor)

1. **Test the premise.** Check the central claims against the source, the portfolio data, the issue's acceptance criteria and the ADRs, not against the handoff. Start with the implementer's doubts. Run something wherever you can: recompute figures from `data/*.json` yourself before looking at the implementer's method.
2. **Hunt for defects.** Look for the blocking classes below. For test coverage, write your own mutations, because the implementer's tests pass by construction. For a PRD, flag anything that goes beyond what the owner agreed.
3. **Look for simplifications.** Ask what could be deleted, merged or replaced by something already in the repo. Report each as *cut X; what we lose is Y*, or say that nothing can be cut. Do not propose undoing a deliberate decision, such as ADR 8, as a simplification.
4. **Ask the owner.** Put the questions only the owner can decide in one batch, each with your recommendation. If the design itself is in doubt, interview the owner one question at a time instead. Record the answers verbatim; a ruling closes its finding.
5. **Write the report**, then wait for prompt 2.

You are done when every doubt and central claim has a verdict based on evidence you gathered. Say which ones you could not run.

## Findings

**Blocking** means one of:

- an unmet acceptance criterion, or a defect in the changed code
- a false claim about the code, data or a figure
- a behaviour change the work does not declare
- a breach of `CLAUDE.md`, an ADR or an agent doc
- an owner decision misrecorded or exceeded
- lost test coverage

Each blocking finding has:

- **Outcome:** one sentence saying what must be true. The implementer decides how.
- **Check:** something that fails if the fix is undone, such as a command with its expected output or a mutation that a named test must catch.
- **Re-check:** `yes` if the fix needs new design or rests on behaviour you did not run, otherwise `no`.
- **Withdraw if:** the evidence that would show the finding is wrong.

**Advisory** is everything else, including simplifications that fix no defect: at most 5, ranked, one or two lines each. Advisory findings are never re-checked. A simplification the owner rules in becomes an owner ruling, and the implementer must apply it.

"Pass with no changes" is a valid verdict. Do not invent findings to fill the report.

## Report

Write `scratch/audit/<subject>-audit-r<N>.md`, under about 150 lines before the appendix:

1. **Verdict**, on the first line:

   `Verdict: <PASS | FIXES | RE-CHECK> · <subject> · r<N> · blocking <n> (re-check <n>) · advisory <n> · owner <n>`

   `FIXES` means there is something to apply but nothing to re-check. `RE-CHECK` means at least one fix is marked re-check.
2. **Summary**, at most 5 lines, including how you tested the premise.
3. **Blocking findings**: location, what is wrong, the deciding evidence, then the four fields.
4. **Owner rulings**: question, recommendation, answer.
5. **Advisory findings**, including simplifications.
6. **Appendix**: commands run and their results.

## Responding (implementer)

Write `scratch/audit/<subject>-response-r<N>.md`:

- **Blocking:** make the fix, run its check and record the output. If the evidence meets "Withdraw if", challenge the finding instead, using evidence gathered a different way from the auditor's.
- **Owner rulings:** apply each one.
- **Advisory:** one line each, applied or skipped and why.

A challenge the auditor has not accepted goes to the owner to decide. Then finish, unless a fix is marked re-check; in that case stop and tell the owner to use prompt 3.

## Round 2

Round 2 checks only the fixes marked re-check, using the round 1 report and the response. It may add a blocking finding that the fixes introduced, and nothing else. It is the last round: anything still open goes to the owner with a recommendation.

## Finishing (implementer)

1. Run the tests, lint and build that cover the change.
2. Update only the docs the change made stale.
3. Tell the owner what changed since the audit, what to verify by hand, and any finding left open.
4. **Stop.** The audit does not replace the owner's verification. The owner commits, pushes and closes the issue with `/close`, or asks for it explicitly.
