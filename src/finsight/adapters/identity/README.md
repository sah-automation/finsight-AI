# Identity Adapters

Adapters for the identity ports used by the self-scoped Profile API (issue #409).

**Implements:**
- `finsight.domain.ports.identity_directory.IdentityDirectory`
- `finsight.domain.ports.verification_code_sender.VerificationCodeSender`

**Belongs here:**
- `CognitoIdentityDirectory` - real adapter over the provider's admin API;
  client, user pool id, clock, TTL and code sender are injected by composition.
- `DevelopmentIdentityDirectory` - development-only in-memory fake.
- `DevelopmentUserProvisioningRecorder` - development-only recording provisioning fake
  for invitations and onboarding.
- `SesVerificationCodeSender` - real one-time-code and invitation delivery through injected SES.
- `DevelopmentVerificationCodeSender` - development-only recording fake for both.

**Does not belong here:**
- HTTP routing or validation copy (entrypoints).
- Storage of photos (object_storage) or profile rows (user repository).
- Direct environment reads or adapter selection (composition).

The directory adapters are exercised by
`tests/contract/test_identity_directory_contract.py`; the senders by
`tests/contract/test_verification_code_sender_contract.py`.
