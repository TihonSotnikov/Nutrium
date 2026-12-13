# Nutrium

Deployments and application rollbacks must preserve persistent data, user state and existing configuration, except for changes required by the authorized task. Destructive resets and recovery operations that may cause data loss require explicit owner approval of their scope. Disposable test environments are exempt from these preservation requirements. See [deployment and recovery](DEPLOY.md#operation-semantics).

The repository is public. Keep credentials, deployment-specific configuration, participant data and private operational evidence outside published commits. The pre-publication history is archived locally and must not be pushed to the public remote.
