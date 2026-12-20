# Trust and authorization

Hash passwords with pwdlib Argon2. Issue short-lived signed JWTs with pinned algorithm, issuer, audience, expiry and session ID. Keep the access token in memory. Resolve employee, active status, shop, branch, registered device, shift and permissions from database state on every call. Revoke sessions on deactivation or role change. Rate-limit login and verification. Bootstrap the first owner only inside creation of a new shop. Keep a last-active-owner invariant.

## Cedar policy contract

Store versioned schema and separate .cedar files under backend/policies. Employee belongs to Role and Branch, Branch to Shop. Device belongs to Branch. Product, Inventory, Bill, Purchase and Report carry shop and branch scope where applicable. Bill references creator and shift. Declare typed action applicability and required context per action. Use integer paise and integer discount basis points.

~~~mermaid
flowchart TD
 A[Session and scoped resource lookup] --> B{Complete trusted context?}
 B -->|No| D[Deny and audit]
 B -->|Yes| C[Local cedarpy]
 C -->|Deny or diagnostics or exception| D
 C -->|Clean Allow| E[Validate domain rules]
 E --> F[Audit and return or commit]
~~~

Build context solely from server state. Forbid inactive users, tenant mismatch, unauthorized branches, unverified voice and missing shifts for non-owner operational actions. Permit starting a shift and managing one's own profile without an existing shift. Require registered sessions and bind voice proof to one command. Validate policies at startup and deny protected operations if evaluation is unavailable. Use the installed Strands CedarAuthorization intervention for tool checks after testing mapping and fail-closed callback handling. Always repeat enforcement at service entry.

| Principal | Grants and limits |
|---|---|
| Cashier | Read products and stock, create, edit and confirm own shift drafts, discount ≤500 bp, own shift sales |
| Manager | Cashier capabilities with ≤1500 bp, branch reports, stock and purchases, approved cancellation, additional password verification for refunds ≤500000 paise |
| Owner | Manager operations, employees and role assignment, policies via reviewed configuration, products, recipes, settings, approvals, shop reports, exports with fresh password verification |

Proposed conservative owner defaults inherit manager limits until separate policies exist. Require explicit UI confirmation for sensitive changes, including profile replacement, deletion, role edits and financial exports. Bind step-up grants to session, action, resource and expiry. Require independent owner approval for completed cancellation. Never expose unrestricted policy editing or an arbitrary recipient field. Restrict future email exports to verified allowlisted shop recipients and keep transport disabled in development.

Audit principal, shop, resource, action, channel, outcome, safe reason, policy version, UTC time and correlation ID. Commit successful mutations and audit together. Record rejection or rollback separately after releasing locks. Redact request bodies, tokens, prompts and audio from logs and SDK traces. Keep encryption keys outside SQLite. Voice cannot establish a login. See [voice threats](AI_PIPELINE.md).

## M2 enforcement

The FastAPI factory validates both Cedar files against policies/schema.json before serving requests. The deployment fingerprint covers the policy text and schema. Restart after reviewed policy changes. Every current protected service calls app.authorization.require within app.core.transaction. The lower-level decide and evaluate functions exist for policy evaluation and tests. They do not enforce or audit on their own.

Only trusted backend code may construct an Actor, Target, VoiceProof or confirmation flag. Build targets from scoped database records, including the actual persisted draft discount and shift. No general policy evaluation endpoint exists. Unknown actions, resource type mismatches, incomplete context, diagnostics and exceptions deny access. A registered device currently means a server-issued device identifier on a valid session. This provides no hardware attestation.

The role matrix covers 29 actions. Cashiers and managers need an open shift for operational work. All roles need their own current shift to change or confirm an existing draft. Draft creation starts without a discount. Managers and owners have the same 1500 bp and 500000 paise limits. Cancellation needs a different active owner as approver. Sensitive writes require explicit manual confirmation. Role checks still apply when a step-up grant exists.

Voice evidence must match the session, command ID and time window. M5–M7 must produce verification evidence, deduplicate commands and bind financial previews to trusted UI confirmation. Future tools must call the same application services. M0's isolated Strands intervention is a separate probe.

The audit ledger covers protected service decisions. Login, registration and pre-authentication validation failures are outside this ledger. The database is local and the ledger is not tamper-proof.
