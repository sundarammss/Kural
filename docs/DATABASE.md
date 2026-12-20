# Relational plan

Use Alembic and SQLAlchemy 2.0 style sessions. Enable SQLite foreign keys on every connection, configure bounded busy timeout and test WAL locally. Store UTC timestamps, compute reporting days in Asia/Kolkata and scope identifiers with composite tenant foreign keys. Index branch/time, employee/session, bill status, movement ingredient/time and pending expiry.

~~~mermaid
erDiagram
 SHOP ||--o{ BRANCH : owns
 BRANCH ||--o{ EMPLOYEE : assigns
 ROLE ||--o{ EMPLOYEE : grants
 EMPLOYEE ||--o{ SESSION : opens
 DEVICE ||--o{ SESSION : binds
 SESSION ||--o{ SHIFT : starts
 EMPLOYEE ||--o| VOICE_PROFILE : enrolls
 SHIFT ||--o{ BILL : records
 BILL ||--|{ BILL_ITEM : contains
 PRODUCT ||--o{ BILL_ITEM : snapshots
 PRODUCT ||--o{ ALIAS : matches
 PRODUCT ||--o{ RECIPE_ITEM : consumes
 INGREDIENT ||--o{ RECIPE_ITEM : measures
 INGREDIENT ||--o{ BALANCE : stocks
 BALANCE ||--o{ MOVEMENT : changes
 PURCHASE ||--|{ PURCHASE_ITEM : receives
 INGREDIENT ||--o{ PURCHASE_ITEM : supplies
 BILL ||--o| PAYMENT : records
 BILL ||--o{ REFUND : reverses
 SESSION ||--o{ PENDING_ACTION : proposes
 EMPLOYEE ||--o{ AUDIT_LOG : acts
~~~

One role per employee initially. One active shift per employee via partial unique index. Owner POS also opens a shift. Drafts start with at least one line and may be cleared by abandoning them. Products reference categories. Normalize unique aliases per product and language, allowing collisions across products to trigger clarification. Use unique product/ingredient recipe lines. Stock uses integer ml, g or pieces. Convert litres and kg by 1000 using Decimal, reject dimension mismatch or fractional base units. Check nonnegative balances and prices, positive sales quantities and unique branch/ingredient balances.

## Confirmation sequence

~~~mermaid
sequenceDiagram
 participant UI
 participant S as Billing
 participant DB as SQLite
 UI->>S: Action ID and idempotency key
 S->>DB: BEGIN IMMEDIATE
 S->>DB: Reload session, action, draft and receipt key
 S->>S: Cedar and validate immutable preview
 S->>DB: Conditional draft version transition and stock updates
 S->>DB: Snapshots, movements, payment, audit, consume action, key
 alt All checks pass
 DB-->>S: Commit
 S-->>UI: Stable invoice ID
 else Conflict or error
 S->>DB: Rollback
 S-->>UI: Refresh draft or stock
 end
~~~

Pending actions store random ID, shop, employee, session, origin, validated parameters, draft version, preview digest, expiry and status. Preserve verified command provenance for voice proposals. Recompute from active products, recipe versions, discount, tax and tender. Changed preview requires fresh review. Round half up to paise on subtotal discount then discounted tax. Persist line names, quantities, unit prices, applied rates and totals for historical accuracy.

Unique session/operation/key with request digest returns the existing authorized result on matching retry. Reject differing payloads, consumed actions under new keys and stale versions. Guard each decrement with balance ≥ need and require one affected row. Enforce one payment per bill and unique sale movement per bill/ingredient after aggregation. On lock contention return retryable conflict. Render invoice from committed snapshots so a print failure never repeats checkout. Refunds reference original payment, cap cumulative refunds, and reverse only approved restockable quantities using original movement data. Keep immutable compensating entries.

## M2 migration f98e9b2c2a0b

audit_logs links shop and employee, indexes request ID and (shop, UTC epoch microseconds, event ID), and constrains outcomes to ALLOW, DENY and ROLLED_BACK. step_up_grants references the originating employee session and records the action, resource ID, UTC expiry in seconds and consumption flag. Use the normal migration command before starting the API.

## M3 revision f218331b945e

Nine tables implement the checkout path. Products have a category label and separate product_aliases. Each branch-specific ingredients row holds one base-unit balance and minimum. recipe_items, bill_items and inventory_movements use composite branch foreign keys. Opening movements have a null bill reference. Sale movements aggregate per bill and ingredient.

Bills hold creator, shop, branch, shift, version, pricing snapshots and UTC timestamps. Pending_actions references its bill and session, deriving employee and shop through those foreign keys. The digest binds version, price snapshots, recipe contents, rates and tender. Payments enforce unique bill, unique action and unique (session, key). The confirmation body is fixed, so action ID identifies the request payload. No separate idempotency table is needed for this operation.

## Speech revision 71972414d75a

voice_profiles has one encrypted aggregate per employee plus model, key version and creation time. Replacement deletes and inserts atomically with a fresh ID. voice_commands keeps unique session and command ID pairs across restarts for duplicate rejection. These identifiers currently persist for the database lifetime. Neither table stores recordings or transcripts. Job results expire from process memory after four minutes or on restart.

## Credit entries

Revision bce014ac9221 extends the SQLite tender checks on payments and pending_actions and binds optional customer text to a preview. credit_entries records signed paise by branch and normalized customer label. A unique optional bill reference prevents repeat posting. Session and key uniqueness guards retries. Balance is the sum of committed entries. The migration refuses a downgrade that would lose credit records or previews.
