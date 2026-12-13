# Nutrium

The owner controls product intent, user-facing behavior, design direction, and scientific methodology. Agents own technical implementation and are responsible for its correctness, simplicity, reliability, and maintainability.

Distinguish approved requirements from verified facts. Resolve contradictions and consequential product ambiguities with the owner before proceeding with the affected work. Explain the context and consequences concisely for a reader unfamiliar with the implementation, present one to five justified alternatives (favor fewer), and recommend a solution. Resolve technical implementation choices independently unless they affect product intent, established constraints, or commitments.

Explicit task-specific delegation may extend the agent's product decision authority without changing standing project policies or safety requirements.

Maintain minimal, current documentation. Obtain owner approval before adding, changing, or removing substantive documented requirements or creating permanent documentation; record already approved decisions faithfully and update verified technical facts without redundant approval. Keep affected documentation current as part of each change. Replace superseded information, eliminate repetition within and across documents, and use the shortest wording that preserves necessary meaning. Use Git for history; record future ideas in TODO only at the owner's request, and do not maintain speculative plans or routine work reports. Review documentation periodically for accuracy, contradictions, duplication and unnecessary content.

Deployments and application rollbacks must preserve persistent data, user state and existing configuration, except for changes required by the authorized task. Destructive resets and recovery operations that may cause data loss require explicit owner approval of their scope. Disposable test environments are exempt from these preservation requirements. See [deployment and recovery](DEPLOY.md#operation-semantics).

The repository is public. Keep credentials, deployment-specific configuration, participant data and private operational evidence outside published commits. The pre-publication history is archived locally and must not be pushed to the public remote.
