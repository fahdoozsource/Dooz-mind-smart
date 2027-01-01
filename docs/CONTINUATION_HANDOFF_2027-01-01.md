# ZiMiL — continuation handoff (2027-01-01)

## Repository
- Repository: fahdoozsource/Dooz-mind-smart
- Work branch: work/final-integration-review-2027-01-01
- Do not modify main, merge, publish a release, or claim green without a
  successful GitHub Actions run for the exact final commit.
- Last previously reported work-branch commit: bf928207dd6e0d74919e382ea03f2b9ca3614d62.
- GitHub branch search can find the branch, but a prior fetch-by-branch-name
  returned 404. Fetch-by-commit worked. Reconfirm current branch HEAD before
  any subsequent edit; never assume the old SHA is still HEAD.

## User's requested outcome
Implement in coherent batches, not scattered patches. Preserve existing
features, map dependencies, replace old implementations only after migration
and regression tests, and keep all work isolated on the work branch.

Universal policy applies to code, UI, services, agents, tools, commands,
skills, rules, lessons, research, exams, training, libraries, memory, and
collected information. Each change needs owner, scope/interface, dependencies,
duplicate/conflict review, migration/preservation plan, tests, and rollback.

Knowledge memory should retain reusable, useful, source-backed material from
research and tasks so repeated questions can be answered faster. Candidate
material must not be presented as verified. Store provenance, evidence,
capture/review times, access classification, and conflicts. Reuse verified
material only after freshness, access, and conflict checks. Do not indiscriminately
store private user conversations or licensed/sensitive material.

Five audit rounds must be distinct and evidence-based. Separate audit
completion from factual reliability. "Unresolved" is required when evidence
is insufficient. A short owner-facing takeaway should summarize the complete
record without hiding uncertainty.

Owner authorization: require explicit approval for privileged or out-of-routine
actions, and do not self-expand permissions or execute unrequested side effects.
Owner approval does not override law, platform rules, or technical authorization.
Offer lawful/authorized alternatives when blocked.

Personality: one natural-language owner-editable personality description,
separate from security and authorization policy. The default personality may
be customized for general users; provide an owner-specific interaction profile
so the owner can choose a different tone/behavior without weakening policy.

## Previous verified state (not a claim about current HEAD)
- Earlier reported CI run #1279 (run 53105733601) was green on
  bf928207dd6e0d74919e382ea03f2b9ca3614d62.
- That green run does not cover later commits unless Actions confirms it.
- Piper fallback, Commons metadata handling, voice manifest duration checks,
  authentication hardening, Android lifecycle changes, and HQ V4 existed in
  prior work; see earlier chat summary for exact limits.
- No independent Egyptian voice model was trained.
- No robust VAD/speech segmentation pipeline was completed.
- No confirmed durable 6h research + 6h sandbox scheduler was completed.
- HQ V4 is not a cinematic rigged human with complete facial/lip sync.
- Security sentinel is not an antivirus or full CVE scanner.
- Do not claim these limitations have been resolved without new tests/evidence.

## Next work, in two batches
Batch 1: establish exact branch HEAD; review all audit5 consumers; replace
heuristic accuracy/confidence with evidence-backed status while preserving
compatibility; add tests; add universal change/knowledge policy and integrate
it into real admission/change paths; run full CI.
Batch 2: implement retrieval/reuse with freshness and access checks; free
image/video skill/tool assessment and safe integration; then continue VAD,
scheduler, security/dependency scanning, UI dependency map and coherent UI/HQ
replacement. Every item requires tests and exact-commit CI.

## Do not redo without reason
Do not repeat the already-green #1279 checks on the same exact SHA. Do rerun
checks for any new commit. Do not re-audit old claims as complete merely
because this handoff mentions them; use their recorded evidence and only
reopen when code changed, evidence is stale, or a regression appears.
