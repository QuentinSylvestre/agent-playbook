# Explorer model

The model fills the tab named Flow in detail. It follows one flow closely, down to the code, and shows at a glance what each box is, where it runs, where its data comes from and where it goes next.

## Choose the flow

Follow the flow that produces the result the work exists for, from what triggers it to what the user sees. One flow is the default. Add a second one only when it has a different trigger and a result of its own. Retries, errors and cleanup are side branches, not flows.

Before you build, tell the user which flow you chose, its trigger, its result, and what you leave out, in the same message as the output path. For an existing page, say it when the choice changes.

Then cut the flow into steps:

- Each step is one view with a short title of at most 24 characters that says what happens, such as Collect the events. Boxes in other steps repeat it in their link. The tab numbers the steps in the order of `views`, so do not write numbers.
- Keep a view to about six boxes and four rows. Past that the text gets too small to read, so split the step.
- Let two steps that follow each other share the box where one ends and the other starts. That box then says `goes to` or `comes from` with a link to the other step. Data that waits between two products is often this box.
- Mark a side branch with `"side":true`. It stands after the steps, without a number, and boxes link to it.
- Read the result as someone who has never seen the code: for each store, can you tell what it is, who fills it, who empties it and when?
 The builder embeds one registry and computes one ELK layout per view. A reader needs only the HTML. Use this for interactive architecture, dependency and data flows. Keep D2 and Mermaid where a static drawing or a sequence, state or timeline notation explains more.

## Working example

From an agent-playbook checkout containing commit `456756ba1de64a4f85eba2cff1bf43a079f1cd44`, after setup, run the following with an agreed output path. The example traces manifest parsing and link dispatch. It reads committed blobs even if the checkout has moved on.

```
<python> shared/skills/qexplain/scripts/build-explanation.py \
  --title "How setup installs links" --out "<confirmed path>" \
  --brief shared/skills/qexplain/examples/brief.html \
  --model shared/skills/qexplain/examples/model.json \
  --snapshot book=.::456756ba1de64a4f85eba2cff1bf43a079f1cd44
```

Read `shared/skills/qexplain/examples/model.json` for the complete input. For a change, add `--model` and `--snapshot` to the normal change command. No separate flag is needed for its tab.

## Records

- Use stable ASCII IDs starting with a letter, then letters, digits, underscores, dots or hyphens. Keep them across revisions so annotations can find their targets. Never reuse a retired ID for a different concept.
- Declare shared `nodes` and `edges` once. Give each an `id`, `label`, `description` and array of `evidence` IDs. Give a connection a `source` and `target` node ID and describe what crosses the boundary. Mark an inference with `"inferred":true` and explain the uncertainty. Cite evidence even for a deduction when available.
- Give every node a `where`, the product, service or storage it runs or lives in, in the words of the reader. The tab draws a band for each place, and a second one when the flow comes back to it. Give a `where` to all nodes or to none.
- Give every node a `caption`, a second line of at most 34 characters that says what it is or does in plain words, above all when the label is a class name.
- `kind` sets the shape: `step` for code that runs (the default), `store` for data that waits until something reads it (a queue, a file, a table, a buffer in memory), `outside` for a person, a device or another system. A store must have a `where` and a `caption`. Draw the store between two products even when the code calls it only an upload and a download.
- Label an arrow with what crosses it, in two or three words. The label is plain text beside the line.
- Each entry in `views` has an `id`, `title`, `nodes` and `edges`. Reference shared IDs or put a whole record inline to keep it local. Inline IDs are still unique. Include both endpoints. The builder draws the view across or down, whichever is larger on a laptop. Set `direction` to `RIGHT` or `DOWN` only to force one.
- Each `evidence` entry names an `id`, `repo` snapshot label, repository-relative `path`, and inclusive one-based `start` and `end`. The builder reads those lines. Use separate labels for different revisions, including opposite sides of a change. Prefer a full commit ID. `INDEX` reads the staged blob and `WORKTREE` reads the tracked file on disk. Recheck both mutable sources before delivery. Use the matching target label for multi-repository diff links. Check the embedded source inventory. Whole cited files require explicit `--full-files` approval. Exclude a sensitive excerpt or use a different range. Never paste secrets into prose or the model.
- Optional `tour` entries each carry an `id`, `title`, plain `text`, `view` and `target` node or edge. Link a phrase with `[[element-id|words]]`. Follow a concrete scenario across views. Leave out the tour when direct inspection suffices.
- Optional `flows` is the number of flows the views follow, when it is more than one. The tab is then named Flows in detail.

## Compare once

Omit status for unchanged elements. Use `added` and `removed` for a presence change. An edge cannot exist without both endpoints. For a redirected connection remove the old edge and add the new one. For a behavior change on the same path write the current record and only the differing fields under `before`.

```json
{
  "id": "delivery", "source": "worker", "target": "queue",
  "label": "Retry", "description": "The worker retries twice before rejecting the job.",
  "status": "changed", "evidence": ["retryNow"],
  "before": {"label": "Submit once", "description": "The first timeout ended the job.", "evidence": ["retryThen"]}
}
```

Before and After filter the union without moving surviving components. Changes shows the union. The reader can suggest labels and descriptions or adjust positions in Edit. Verify corrections independently. Preserve the original review file and close older copies before saving a migration. A changed model leaves earlier suggestions in feedback for reconciliation.

## Scope decisions

One manually invoked skill serves onboarding, self-review and MR review. Source excerpts and review state travel with the page. No workspace service, persisted repository model, automatic ranking, content tiers or mandatory tour lengths. Evaluate narration, reusable persisted models and broader diagram editing separately after trying the workflow on a real team MR.
