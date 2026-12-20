# Product scope

The cashier needs to finish a sale even when a provider is slow. The owner needs evidence of who changed inventory and why. Managers handle branch operations. Tea stalls come first, followed by grocery, bakery, restaurant and retail use cases.

## Essential demo

- Register shop and owner, create employees, log in, start/end shifts, revoke access, manage roles and enroll or replace/delete one's own encrypted voice profile after password verification.
- Manual POS and verified multilingual order entry share one editable draft. Search categories and aliases, change quantities, remove items, resolve ambiguities and correct the last item. Show price, discount, configured tax and cash/UPI/card selection before a distinct confirmation.
- Persist one receipt, movement ledger, ingredient balances, audit history and scoped sales summary. Demonstrate independent speaker rejection and cashier export denial. Unsupported operations stay denied.
- Seed Kural Tea Stall once with labeled synthetic owner, manager, cashier, aliases, recipes, historical bills, purchases, movements and low stock. Prices in rupees are Tea 12, Coffee 20, Ginger Tea 15, Black Tea 10, Milk 15, Vadai 10, Samosa 15, Bajji 10, Bun Butter Jam 25 and Biscuits 10. No synthetic biometric successes.

## Interaction

Start with employee selection inside a known shop, password and shift status. Default to POS. Use neutral surfaces, deep teal primary actions, readable type, Lucide icons and 44 px minimum touch targets. Place categories and product grid beside a persistent bill, with a mobile bill drawer and sticky total. Provide visible focus, search shortcut, Escape to cancel recording and an accessible status region. Require a deliberate review click for checkout. Never trigger payment via speech or a global shortcut.

Use TanStack Router for screens, Query for server state and invalidation, Table for ledgers, Form and Zod for inputs, Zustand for ephemeral recording and panel state. WaveSurfer shows live input. Keep errors inline with optional Sonner notifications.

## Extended release

Dashboard with daily revenue, count, average, low stock, Recharts trends, top products and recent sales. Inventory search, thresholds, recipe and catalog editors, adjustments and history. Supplier purchases with lines, approvals, cancellation and returns. Employee administration, verification testing, settings, filtered audit, date-based product and consumption reports, protected Excel and PDF. Optional speech output, theme switching, advanced forecasting and authorized email delivery follow the demo. Development and tests never send mail.
