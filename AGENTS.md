# Nutrium

Nutrium is a private nutrition diary delivered through Telegram. The user interface and user-facing messages are Russian; code, project documentation, and LLM instructions are English. Communicate with the owner in the language of their request.

Prioritize usability, correctness, simplicity, and maintainability. Keep the application core independent of frontend technologies. Critically evaluate existing solutions and owner proposals; avoid premature abstraction. Maintain scientific traceability from primary sources to formulas, units, assumptions, thresholds, applicable populations, validation evidence, and limitations. Distinguish published science from product decisions and engineering heuristics; keep implemented calculations, methodology, and user-facing explanations consistent.

The owner controls product intent, user-facing behavior, design direction, and scientific methodology. Agents own technical implementation and are responsible for its correctness, simplicity, reliability, and maintainability.

Distinguish approved requirements from verified facts. Resolve contradictions and consequential product ambiguities with the owner before proceeding with the affected work. Explain the context and consequences concisely for a reader unfamiliar with the implementation, present one to five justified alternatives (favor fewer), and recommend a solution. Resolve technical implementation choices independently unless they affect product intent, established constraints, or commitments.

Explicit task-specific delegation may extend the agent's product decision authority without changing standing project policies or safety requirements.

Keep main as the integrated, verified baseline. Inspect existing branches, worktrees, and uncommitted changes before starting work; reuse unfinished work for the same task across sessions. Use a temporary task branch and isolated worktree for changes, without mandatory pull requests. Preserve meaningful intermediate states and never discard unfinished or unrelated work. Integrate only completed, verified changes against the latest main, serialize integration, and commit and push the integrated result to GitHub unless the owner directs otherwise. Remove temporary branches and worktrees only after confirming integration and preservation of their contents. Publication of source code does not authorize deployment or a release.

Maintain minimal, current documentation. Obtain owner approval before adding, changing, or removing substantive documented requirements or creating permanent documentation; record already approved decisions faithfully and update verified technical facts without redundant approval. Keep affected documentation current as part of each change. Replace superseded information, eliminate repetition within and across documents, and use the shortest wording that preserves necessary meaning. Use Git for history; record future ideas in TODO only at the owner's request, and do not maintain speculative plans or routine work reports. Review documentation periodically for accuracy, contradictions, duplication and unnecessary content.

Deployments and application rollbacks must preserve persistent data, user state and existing configuration, except for changes required by the authorized task. Destructive resets and recovery operations that may cause data loss require explicit owner approval of their scope. Disposable test environments are exempt from these preservation requirements. See [deployment and recovery](DEPLOY.md#operation-semantics).

The repository is public. Keep credentials, deployment-specific configuration, participant data and private operational evidence outside published commits. The pre-publication history is archived locally and must not be pushed to the public remote.

Use the relevant references for the task: [product behavior](docs/product.md) and [Mini App UX](docs/miniapp-ux.md), [scientific methodology](docs/methodology.md), or [deployment and recovery](DEPLOY.md). Inspect the relevant implementation and tests. Do not treat proposals or historical records as current requirements or authorization.
