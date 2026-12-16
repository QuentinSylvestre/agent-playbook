# Compare memory-loading strategies

From the repository root, use a private directory outside version control. These commands make zero provider calls.

```sh
out=$(mktemp -d)
python -I evals/loading_eval.py offline --output "$out" --repeat 2 --seed 7
python -I evals/loading_eval.py report --output "$out"
python -I evals/loading_eval.py plan --model SIMULATED --repeat 2 --seed 7
```

Expect one informational group with five arms, empty coverage exceptions and more reads in selective than full. Offline uses an oracle with the answer key. It checks delivery, grading and pairing. Its success and timing say nothing about model behavior. The dry plan estimates trials and maximum calls for one pass, excluding retries. It grants no approval.

## What reaches the model

Full sends every note. Project indexes only project notes. Hybrid indexes project and higher-order notes. Selective indexes all tiers. Empty withholds all notes as a negative control. An index exposes headings and IDs. A model can request one ID per turn, up to four reads. Each turn starts in a fresh temporary directory and resends the task, initial context and all notes opened so far. The grader holds back the rubric and records delivered evidence independently of answer correctness. A delivered note does not prove it influenced the answer.

Use repeated `--case NAME` flags to select cases, or omit for all. Vary noise with `--distractors N` (default 10). Mark handpicked regressions with `--diagnostic`. For private replay use `--fixtures FILE` with the reviewed JSON mapping in [loading_tasks.py](loading_tasks.py). Verify sanitization manually. Use only evidence available before the task, withhold later outcomes and keep raw transcripts off this path. Review task and note text for disclosure to the chosen provider.

## Direct Responses with Sign in with ChatGPT is blocked

The 2026-12-16 review stopped at public documentation and synthetic checks. Keep this route offline. Do not register an app, sign in, access credentials, fetch models or send tasks. The laptop stages below apply only to existing CLI routes. A manual allowance, launcher pin or call limit cannot unlock direct Responses.

| Control | Public evidence | Evidence still required before sending |
| --- | --- | --- |
| Request | [Inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) uses an account-specific model slug and `POST https://api.openai.com/v1/responses`. | An independent client must verify the exact model, effort and tool-free body before attaching authentication. Forbid redirects, retries and fallback. Require provider evidence of the effective route and settings. |
| Identity | [Sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) binds a registration to a workspace. The [session guide](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions) describes shared usage across apps. | Verify which workspace and shared pool the actual credential charges across registrations. Neither a subject nor a client ID alone proves this. |
| Spending | [Plan controls](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites) allow credits under some settings. Weekly app caps reserve no balance. The [preview](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) excludes `max_output_tokens`. | Require enforced credit exclusion, trusted balances and reset times for every window, and a worst-case charge reserved before each send. Another app can consume headroom during a request. The reviewed sources establish no such reservation. |
| Isolation | The request contract provides no host confinement. | Independently enforce Windows restrictions on profile and file access, child processes and network destinations. Reconcile prior spending and outstanding grants. Prove exclusive control of the study pool and checkpoint across all routes, including older senders. |

Only after these controls are established, seek separate consent to verify account eligibility, workspace policy, credit settings, app cap, models, effort and applicable windows. Account checks grant no trial approval.

## Laptop stages

1. Verify installed CLI versions, exact model IDs, effort, subscription route and isolation on the laptop. Sol and Astra are operator labels. Confirm the chosen ID actually matches the label. Codex requires an independently audited isolating launcher and a pinned digest as specified in [loading_provider.py](loading_provider.py). Set the reviewed launcher pin before planning. Changing the pin or the Kiro driver invalidates the corresponding approval. Stock read-only access is insufficient. Separately probe native injection with unique markers per tier, an isolated store and restricted fixture tools. Log markers delivered and actual reads separately. Keep native probes outside these mediated comparisons.
2. Run `plan` with the verified `--model ID --effort LEVEL` and chosen case options. Use `--stage pilot --profile sol`, then separately `--stage expanded --profile sol` for all arms. Calibrate sample size and repeats from pilot cost and precision. For validation choose one finalist and use `--stage validation --candidate hybrid` (or project or selective) with one of `--profile astra`, `--profile claude` or `--profile sonnet-4.6`. Each compares that finalist with full. Keep the same finalist across providers. Kiro Sonnet 4.6 is informational only.
3. Obtain explicit approval for each campaign and its limits before running. Copy the dry plan's **approval_fields object** into a private JSON file. Add a unique string `id`, stable shared quota `pool`, integer `max_calls` and Unix timestamp `expires_at`. Allow more than 480 seconds before expiry and resets. Include every applicable window using the `windows` example in [loading_budget.py](loading_budget.py). Estimate conservative per-call usage and agree a share of remaining capacity per provider at this stage. Refresh a local JSON snapshot matching that module's telemetry example using atomic replacement. The runner rereads it before each call. Stale, missing or reset windows stop the campaign. If estimates are unavailable, agree a separate absolute allowance with `"manual": true`, omitting windows and telemetry. Manual approval only limits calls and time unless a measured cost cap is included.
4. Replace `plan` with `live`, keeping all plan options. Append `--output PRIVATE_DIR --approval FILE --approve-id ID --telemetry SNAPSHOT` (omit telemetry for manual mode). Use a new directory per campaign. Never reuse a simulated model ID.

## Stops and interpretation

Exit 2 indicates a stopped campaign or invalid configuration. Inspect `report --output PRIVATE_DIR` when a checkpoint exists. Keep the entire private directory including hidden files and loading.sqlite. Rerun with identical options, code, revision and cases to skip completed trials. A failed or interrupted trial restarts from scratch. Reservations remain charged under `~/.agent-playbook/loading-eval/usage.sqlite` across outputs. Keep the same local account and ledger. A changed allowance requires fresh approval and a new ID. Shared measured windows retain prior consumption. Retried trials after a started call have unknown usage and timing.

Review coverage exceptions before interpreting any comparison. Reports weight tasks equally after averaging repeats. Check critical failures, repeated errors, unnecessary clarification, memory-dependent success, retrieval precision and recall. Compare input including cache, output, wall time and measured effective cost separately. API-equivalent prices and credits are separate measures. Null means missing or undefined. A pilot cannot establish equivalence. Review the reported uncertainty assumptions and confirm any promising result on independent representative cases. No result changes production policy automatically.
