# Identity Directory Adapters

Adapters for the `IdentityDirectory` port used by the self-scoped Profile API
(issue #409).

**Implements:** `finsight.domain.ports.identity_directory.IdentityDirectory`

**Belongs here:**
- `CognitoIdentityDirectory` - real adapter over the provider's admin API;
  client, user pool id and TTL are injected by composition.
- `DevelopmentIdentityDirectory` - development-only in-memory fake.

**Does not belong here:**
- HTTP routing or validation copy (entrypoints).
- Storage of photos (object_storage) or profile rows (user repository).
- Direct environment reads or adapter selection (composition).

Both adapters are exercised by `tests/contract/test_identity_directory_contract.py`.
