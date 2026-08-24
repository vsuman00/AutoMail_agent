# ADR-023: Secrets providers, envelope encryption, and rotation

- **Status:** Accepted target — not implemented
- **Amends:** ADR-017
- **Defines target:** THREAT_MODEL.md §9 and DATA_MODEL §14

## Context

A single Fernet key in macOS Keychain is a useful personal baseline but lacks portable
secret custody, per-workspace isolation, key versioning and online rotation required
for enterprise self-hosting.

## Decision

1. Introduce a `SecretsProvider` abstraction supporting OS keychain, mounted
   Docker/Kubernetes secret files, and Vault/KMS-compatible providers.
2. Plain environment secrets are development/test only.
3. Use versioned envelope encryption: installation/external KEK wraps per-workspace
   DEKs; records/blobs identify key version.
4. Separate keys/purposes for field/blob encryption, deterministic HMAC lookup,
   OAuth state, sessions and backups.
5. Rotation supports active/decrypt-only/retired versions, dual-read/new-write, bounded
   backfill, verification and audit.
6. Database rows store secret references/metadata, not provider credentials.
7. No secret value appears in logs, traces, metrics, errors, support bundles or config
   output.
8. Backups and key custody are separated; loss/compromise/revocation procedures are
   documented and tested.
9. Cryptographic algorithms/formats are versioned and replaceable behind the crypto
   service; application code does not construct ad hoc ciphers.

## Consequences

- Existing Fernet ciphertext needs a staged migration path.
- Self-hosted operators retain responsibility for KEK and backup-key availability.
- Rotation becomes an operational workflow with progress and failure handling.
- Deterministic hashes need workspace/key-version semantics.

## Rejected alternatives

- **One global application key forever:** unacceptable blast radius/rotation story.
- **Secrets in database or image:** compromise and distribution risk.
- **Encrypt everything with one key/purpose:** prevents safe separation and rotation.

## Exit criteria

Supported secret providers pass contract tests; online rotation and restore work;
workspace ciphertext isolation is verified; old key retirement is auditable; and
secret-leak regression tests cover every telemetry/support path.