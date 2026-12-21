# Change explanations

Resolve an MR or PR against its actual base and head. For a branch use the merge base with its upstream base branch. For a single commit compare with its parent. Honor an explicit range or path restriction. For staged changes use `--diff-args=--cached`. For all tracked local changes since HEAD use `--diff-args HEAD`. Identify any untracked files outside the diff. If a requested diff is empty, say so and clarify the target before explaining a different scope.

## Measure before reading

Use the playbook interpreter and scripts directory defined in `shared/skills/qexplain/SKILL.md`.

```
<python> <scripts>/measure-change.py --repo <dir> --diff-args "<git diff arguments>" [--exclude <glob>]...
```

For several repositories use one `--target "<label>=<repo>::<git diff arguments>"` per repo in place of `--repo` and `--diff-args`. For a fetched unified diff use `--diff-file <file>`. The script reports paths, counts and setting names without contents. Re-measure after changing exclusions.

1. Inspect every `FILE` path before reading. Add `--exclude` for sensitive or restricted files, including configuration that may hold credentials. Correct unmatched patterns. Do not read a `LEFT-OUT` file or its diff. `SETTING` reports names without values for those files.
2. For a `CREDENTIAL` match, skip the flagged line and exclude configuration files. For a needed file mask each match via `--mask-credential <path>:<side>:<line>` including any repo label. Report real or uncertain matches to the user by location only. State redactions in verification. Use `--allow-credential` with the same argument only for a clear fixture explicitly flagged `made-up-test-value=yes`. The heuristic can err. When in doubt mask the match. Use `--user-confirmed-credential` only if the user confirms that specific match is safe. Never copy a secret into explanatory material. The scan can miss values containing spaces or `@` and key bodies whose headers are outside the diff.
3. **`HEAVY`** warns about reading cost. Tell the user and group dense material by subsystem within one page.
4. **`SUBSYSTEMS`** lists production areas. **`D2`** reports support for D2 diagrams. Use the interactive model for explorable architecture, dependencies and data flow. D2 and Mermaid remain available for specialized views.
5. **`PLAN`** identifies supporting project files. When available, check their intent, decisions, divergences, verification and follow-ups against the actual implementation. If unavailable, label gaps instead of guessing.

Read from the same revisions you measured, including staged versions for an index comparison. Check the diff, affected production code, relevant tests, callers, data ownership, precedent and deployment impact. Recheck mutable sources before delivery and rebuild if they drifted. Explain what happened before, why it mattered, what works differently and the consequences of reverting. Distinguish recorded intent from inference. For each included file record why it changed and the role it serves.

## Build inputs

A change build includes the brief, summary and diff by default. The builder adds views for supplied inputs. Use `--parts` only to narrow this selection. For an interactive model add `--model model.json` and matching snapshots per `shared/skills/qexplain/references/model.md`. Use `INDEX` for evidence from staged changes and `WORKTREE` for tracked working files. Use `maps` only for separate D2 or Mermaid map views.

| File | Part | Contains |
|---|---|---|
| `brief.html` | Brief (always) | The brief fragment, below |
| `walkthrough.html` | Walkthrough | Deep background, intuition, code walkthrough |
| `maps.json` | Maps | The views and their tours |
| `diagrams/<name>.d2` or `.mmd` | any | One diagram per file |
| `rationales.json` | Required for every change build | `{"<path as in the diff>": "<why this file changed>"}` for every included file |
| `roles.json` | Summary | Same shape with each file’s role (optional) |
| `notes.json` | Diff (optional) | Notes on lines of the diff, below |

```
<python> <scripts>/build-explanation.py --out <path> --title "<title>" \
  --repo <dir> --diff-args "<the git diff arguments that resolve the target>" \
  --brief <dir>/brief.html --walkthrough <dir>/walkthrough.html \
  --maps <dir>/maps.json --diagrams <dir>/diagrams --rationales <dir>/rationales.json --roles <dir>/roles.json [--notes <dir>/notes.json] [--shots <dir>/shots] [--lang <code>] [--replies <dir>/replies.json] [--comments-from <page>] \
  [--ticket <text>]... [--link <label>=<url>]... [--exclude <glob>]... [--mask-credential <path>:<side>:<line>]... [--allow-credential <path>:<side>:<line>]... [--user-confirmed-credential <path>:<side>:<line>]...
```

Omit flags for unused parts. For an externally fetched patch pass `--diff-file <unified diff> --base <text> --head <text>` in place of `--diff-args`. Otherwise Git supplies provenance. Keep the exact targets and exclusions measured above and use the same labelled paths in the JSON. Supply known ticket IDs and plain links without logins or signatures. Diff arguments can include revisions, paths, `--cached`, `--staged`, `--merge-base` and `-U<n>`. Use the equals form for a value starting with a dash.

Fix warnings or account for them explicitly. Resolve each refusal before retrying. The builder checks credential-shaped values in the diff and author inputs including diagram sources, tickets and links. Reword flagged prose without quoting sensitive values.

### Write so the reader can answer back

The reader comments on the page block by block, and you rebuild from those comments. Write for that.

- **Answer first.** The first sentence of `intent` says what the change does and why, in words a reader could repeat. The first sentence of every later section carries that section's point. A reader who stops after any section has then seen what matters most so far.
- **One claim per block.** A paragraph, a list item or a table cell holds one claim, so a comment lands on exactly that claim. Split a paragraph that makes three points into three.
- **Use descriptive headings.** “The reporter refuses a batch with no listener ID” tells the reader what changed.
- **Mark what you inferred.** A claim taken from a ticket, a plan, a test or a command stands as written. Cite direct observations precisely and label deductions, especially motives. Where you could not settle why something was done, write it as a question the reviewer can answer. This is a question about what the change means, never about whether it is good.
- **Use words alongside color.** Name what is new, changed or removed, including in tour captions.
- **Close on what you left out.** `verified` already lists the files left out. Add what you chose not to explain (generated files, mechanical renames, an area you did not read) and where the reader looks for it.

### The Brief

Use one fragment with the following heading IDs in order.

| id | Required | Content |
|---|---|---|
| `intent` | yes | Why the change exists, in a few sentences, from the ticket, plan or commit messages |
| `context` | yes | The mechanism the change touches and its state just before. End on the problem. A diagram goes here when it shows a structure |
| `change-<name>` | yes, one or more | Group changes by subsystem in execution order. Name related files with `<h2 id="change-reporter" data-files="path/a.go, path/b.go">` using comma-separated diff paths. The build links to their diff cards and lists unmentioned files |
| `decisions` | optional | Choices made and why, with the alternative rejected, when the plan or code records them |
| `precedent` | optional | Where the codebase already does this, and where this differs |
| `deploy` | optional | Migrations, settings, re-runs, other hosts or repos affected |
| `surface` | optional | Table of visible names, kinds, defaults and changes |
| `verified` | yes | Identify tests, checks, reviews, environments, exclusions and gaps. Distinguish recorded results from checks you ran. List which files you read in full or only as diffs. If several plans informed the explanation, state each contribution |
| `open-items` | yes | Mark the two list headings with `data-open="before-production"` and `data-open="backlog"`. When nothing is open use a line marked `data-open="none"` |

Use `<h2 id="...">` headings. Keep the brief readable in minutes. Show old and new behavior with toy data.

### The Walkthrough

Provide the background a new reader needs. Then trace the implementation in execution order with short excerpts. Group several subsystems using `<section data-subsystem="Name">...</section>` for sub-tabs.

The deep background and the Maps `system` view should make sense as project documentation independent of the diff. Put version differences in the Brief, code walkthrough and other views. The Show changes switch can turn off change classes on the system map.

### Screenshots

Place `<figure data-shot="orders.png">caption</figure>` where the text explains the screen in the Brief or Walkthrough. Add `data-before="orders-before.png"` for comparison. Give each image a distinct caption about what changed. Pass the image directory as `--shots`.

Use only authorized screenshots. Crop or compress oversized images (2 MiB maximum each). Name any missing screens and why they could not be captured in `verified`.

### D2 and Mermaid diagrams

Insert `<div data-diagram="name"></div>` in prose or name the diagram using the `diagram` field in `maps.json`. The build resolves `name` against `<name>.d2` or `<name>.mmd` in `--diagrams`.

| Kind | D2 found | No D2 |
|---|---|---|
| Architecture, pipeline, data flow, state machine | D2 | Mermaid `flowchart` or `stateDiagram-v2` |
| Sequence | D2 with `shape: sequence_diagram` | Mermaid `sequenceDiagram` |
| Timeline | Mermaid `gantt` | same |

**D2.** Write structure and classes only. The build renders four variants covering sketch and classic styles in light and dark themes.

- Use shape classes `new`, `changed`, `existing`, `removed`, `decision`, `step`, `question`, `container` and connection classes `new-edge`, `changed-edge`, `removed-edge`. Use `class: new` to support theme changes.
- No `icon:`, no `link:`, no `layers:`, `scenarios:` or `steps:`, no `d2-config`, and no `@` import of any form, quoted or not (so keep `@` out of labels too). The build refuses them and names the construct.
- The Show changes switch disables change styling and hides removed shapes in a system view.
- Keep IDs neutral. An ID containing token, secret, key or password followed by a quoted value can trigger the credential check.
- Label connections with example data.
- A sequence diagram is written in D2 only when D2 is found.

**Mermaid.** Avoid the reserved class name `end`. Mark flowcharts with `classDef` names `new`, `changed`, `removed`. For sequence diagrams use short `Note right of X` lines and avoid spanning notes, `<br/>` and `#10;`. Write `#35;` for a hash because a bare hash can truncate a message. The builder refuses bare hashes in sequence text and `#word;` elsewhere. Use one renderer per diagram.

### Maps

Include views that answer distinct questions. Retain the model's interactive diagram where another rendering would duplicate it.

| View | Key | Answers |
|---|---|---|
| System overview | `system` | What is this subsystem, independent of the change? Keep it readable independently of the diff. |
| Data flow | `dataflow` | How do state, events, requests and output move through the changed system? |
| Code dependencies | `deps` | Which changed components depend on which? |
| User actions | `actions` | What does the user do, and how does that reach the implementation? |
| Sequence | `sequence` | In what order do the participants talk, for one concrete scenario? |

Follow a concrete sequence from the first action to a visible result. For example, trace a reader commenting on a message through to the rebuilt page locating the comment.

A small `maps.json` could contain `{"views":[{"key":"system","label":"System","diagram":"orders","tour":[{"caption":"An order arrives","highlight":["api"]}]}]}`. Optional `note` adds context. Views sharing a `subsystem` share a sub-tab.

Highlight D2 objects by ID, e.g. `site.mistap`, `(site.bl -> gw.http)[0]` or `site.(a -> b)[0]` inside a container. Connections stay lit between highlighted nodes. Highlight Mermaid flowcharts by node ID and sequences by participant, message or note text fragments.

### Change summary and Diff review

The summary groups files by subsystem and links to diff cards. A reviewed mark stays valid only for an unchanged patch. Keep the same page identity on rebuild. Reserve `--id` for a distinct explanation.

Avoid repeating the word-level marks, syntax colors, changed functions, caller lists, hunk badges or before and after pictures in notes and rationales.

Know the limits before you rely on them in your prose. Functions are found by keyword and indentation, for Go, Python, Rust, Kotlin, JavaScript and TypeScript. Callers are a search for the name across the repo, so a function with the same name elsewhere is listed too, and a call through a variable is not. A page built with `--diff-file` has no callers and no pictures. The page says all of this to the reader.

Investigate each `no use found outside tests` warning. Name the actual caller in the Brief or state that no production use was found. Keep unconnected code out of live execution paths in diagrams.

For a non-obvious line explain what the diff cannot convey in `notes.json`, e.g. `[{"path":"src/api.py","line":33,"end":36,"note":"This branch also handles retries."}]`. Use `"side":"old"` for the left side. Omit `end` for one line. Stay within 600 characters per note. Recheck all ranges against the displayed diff after changes.

Browser comments travel with the page once the reader saves them to the file. Rebuild according to the feedback instructions in `shared/skills/qexplain/SKILL.md`.

### Format rules

- Use only the supplied pinned libraries. The page may need network access for Mermaid or diff syntax highlighting. Avoid module scripts on local files.
- Inline artifact data. The page refuses `fetch` and XHR.
- **No ASCII diagrams.** Use the interactive explorer, D2, Mermaid or styled HTML.
- **No emoji** in what you write. The check does not read the diff, so never leave a file out because of one.
- **Code blocks use `<pre>`.** Wide content goes in `<div class="table-wrap">`. Callouts use `<div class="callout">`.
- **Prose** follows `shared/AGENTS.md § Style & Output`, written for a cold reader. Define a technical term at first use, then use the project's own term. Give the example before the rule.

D2 is optional. The build finds `d2` on `PATH` or via the executable path in `QEXPLAIN_D2`. For installation see https://d2lang.com.
