# Design decisions

Short records of the choices that shaped the system: what was decided, what was weighed,
and what it costs. Newest decisions are at the bottom.

## 1. Fellegi-Sunter scoring, not a trained model

**Decision.** Pair scores come from Fellegi-Sunter field weights (`config/fs_params.yml`),
not a learned classifier.

**Why.** Identity resolution in a regulated domain needs every merge to be explainable:
each field's agreement or disagreement contributes a known number of points, so a steward
can see exactly why a pair scored 16.2. There is also no labeled training set at the start
of a real deployment, and the weights can be estimated without one (`fs_estimation.py`).

**Cost.** It can't learn interactions between fields (for example, a DOB mismatch matters
less when the SSN matches). The steward feedback loop and threshold re-tuning recover some
of that at the decision boundary rather than inside the score.

## 2. Two thresholds, three outcomes

**Decision.** `threshold_upper` auto-matches, `threshold_lower` rejects, and the band
between them goes to a human.

**Why.** A false merge combines two people's medical records, and a false split scatters
one person's history. They don't cost the same, so one cutoff would silently assume they do.
The band is where human attention is spent, and it is under 1% of scored pairs on the dev
tier.

**Cost.** Two numbers to tune and defend instead of one. See `threshold-derivation.md`.

## 3. Gold is a Job, not a pipeline dataset

**Decision.** Bronze, silver and matching are Lakeflow Declarative Pipeline datasets. The
gold crosswalk (`jobs/resolve_identities.py`) is a Python job task chained after the pipeline.

**Why.** The crosswalk is stateful: member IDs must stay stable across runs, and merges and
splits are recorded as events. A declarative dataset recomputes from its inputs, which is
the wrong model for an ID that must outlive any single run.

**Cost.** Two orchestration surfaces (pipeline and job), tied together by the job's task
dependencies.

## 4. A steward's merge is applied; a split is only recorded

**Decision.** A confirmed `merge` unions the two clusters on the next run, overriding the
cluster size and density guard. `split` and `defer` are logged but not enforced as hard
constraints.

**Why.** The guards exist to stop the algorithm from merging on weak evidence, not to
overrule a person who looked at both records. Enforcing a split against future transitive
edges needs a graph cut, which was left out rather than built halfway.

**Cost.** A split can in principle be undone by a later, unrelated edge. This is a known limit.

## 5. Threshold changes need a human approval and a redeploy

**Decision.** Threshold re-tuning only recommends. A steward approves or rejects the
recommendation in the workbench, `scripts/apply_approved_thresholds.py` edits
`databricks.yml`, and the change takes effect through a normal commit and deploy.

**Why.** Changing the thresholds changes the outcome for every future pair, which is a
much wider blast radius than one steward confirming one pair. It should leave a reviewable
diff in git.

**Cost.** Slower than applying a recommendation automatically. That is intended.

## 6. Quality gates stop the gold layer, not the matching

**Decision.** `jobs/quality_gate.py` runs between the pipeline and `resolve_identities`.
Hard failures (duplicate source keys, empty output, a very high quarantine rate) stop the
job. Softer problems warn and are recorded in `gold.quality_results`.

**Why.** Gold is the layer people trust and the crosswalk is stateful, so the cheapest
place to refuse a bad feed is before it overwrites either. Matching lives inside the
pipeline, so the gate cannot sit in front of it without splitting the pipeline.

**Cost.** Bad input still reaches silver and the matching tables; it just doesn't reach gold.

## 7. Auto-arbitration is narrow, versioned, and never counts as a human label

**Decision.** Two rules settle only the clearest gray-zone pairs (see
`src/mdm/arbitration.py`). Their decisions are logged as `auto-arbitration:v1`, and threshold
re-tuning excludes them.

**Why.** If rule output were treated as human ground truth, re-tuning would learn from its
own rules and drift. Keeping the decider distinct keeps the audit trail honest and makes
the rules easy to reverse.

**Cost.** The rules are conservative by design, so they settle a minority of the queue.

## 8. Household logic is built, but not run on the generated data

**Decision.** `src/mdm/household.py` derives dated households from shared addresses. It is
not wired into the job.

**Why.** The synthetic generator gives every pharmacy and lab record its own random address,
so no two members ever share one and the output would be empty. Wiring it in now would
produce a table that looks built and says nothing. The generator needs to emit households
first.
