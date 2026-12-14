# Nutrium

Nutrium is a private nutrition diary delivered as a Telegram Mini App. The bot launches the app and sends notifications; it has no separate diary interface. The user interface and user-facing messages are Russian; code, project documentation, and LLM instructions are English. Communicate with the owner in the language of their request.

Prioritize usability, correctness, simplicity and maintainability. Critically assess existing solutions and proposals; avoid premature abstraction. Keep the core independent of frontend technology.

The owner controls product intent, observable behavior, design and scientific methodology; agents own technical implementation. Resolve consequential product ambiguities and conflicting approved requirements with the owner before affected work: explain consequences, offer one to five justified alternatives (favor fewer), and recommend one. Resolve technical choices independently within established constraints. Explicit task-specific delegation may extend product authority, not standing policies or safety requirements. Obtain approval for destructive operations, material costs or commitments, and consequential changes involving user data.

Keep `main` the integrated, verified baseline. Inspect branches, worktrees and uncommitted changes before starting. Work sequentially in one checkout on temporary `task/` branches; parallel work requires owner direction. Resume the branch for unfinished tasks, preserve meaningful intermediate states before switching, and never discard unfinished or unrelated work. Integrate completed, verified work against current `main`, push to GitHub unless directed otherwise, and remove temporary branches only after confirming preservation and integration.

When code, tests and current documentation cannot preserve unfinished task context, use `.nutrium-private/tasks/<task-name>.md` (matching the branch). Read on resumption; update goals, approved decisions, unresolved questions and current state as decisions occur. Remove when unnecessary; never publish or keep session logs.

Verify actual outcomes, including running UI and affected user journeys. Keep tests proportionate to risk and maintenance cost; protect meaningful behavior rather than implementation details. Add lasting regression coverage where useful; remove redundancy without weakening guarantees. Check integrated GitHub Actions results and address failures. Report verification gaps, distinguishing automated, browser and physical-device evidence.

Publication does not authorize deployment. Release accumulated changes only at the owner's direction, following [DEPLOY.md](DEPLOY.md). Updates and compatible application rollbacks preserve persistent data, unfinished work, credentials, configuration and unrelated infrastructure except as authorized. Data-loss recovery and destructive resets require current scoped approval; isolated disposable tests are exempt. Follow product-oriented versioning starting at `0.1.0`; major milestones require approval.

Read [README.md](README.md) for entry points and task-relevant references: [product requirements](docs/product.md), [scientific methodology](docs/methodology.md), and [operations](DEPLOY.md). Inspect implementation and tests; distinguish approved requirements from verified facts. Maintain traceability from primary scientific sources to formulas, units, assumptions, thresholds, populations, validation and limitations; distinguish science, product decisions and heuristics. Keep calculations, methodology and user-facing explanations consistent.

Keep affected documentation current with each change. Retain non-obvious requirements and knowledge whose loss risks significant mistakes or costly rediscovery. Prefer code and tests for discoverable behavior, Git for history. Record approved decisions and correct verified facts autonomously; obtain approval for adding, changing or removing substantive requirements or creating permanent documents. Replace superseded text and avoid duplication. Specialist references require independent value. Add, change or remove TODO reminders only at the owner's explicit request. Keep them brief unless the owner wants to preserve more detailed thoughts; do not invent scope or implementation plans. Brainstorming and past plans neither authorize work nor establish requirements. No roadmaps or routine reports.

At task start, if the last full documentation review is missing or at least 14 days old, explicitly notify the owner and initiate a review with them. Review all active documentation for accuracy, consistency, relevance and brevity. Update the date below only after completing the full review, even if no changes were needed; leave it unchanged if deferred.

Last full documentation review: 2026-12-14.

Keep credentials, private configuration, participant data and operational evidence outside public commits. Never publish pre-publication history.
