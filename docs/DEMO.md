# M7 live walkthrough

1. Seed Kural Tea Stall, set zero tax and no discount, confirm provider access. Record starting balances and daily sales. Use a fresh demo employee created by the owner.
2. Sign in as that employee, consent, read and accept three prompted sentences, then confirm enrollment with the account password, sign out and sign in again. Start a shift. Check microphone and profile status.
3. From Counter select Speak and say “Rendu tea, oru coffee, moonu vadai.” Pause or choose Stop and send order. The review opens automatically. Compare the transcript with 2 × ₹12 tea, 1 × ₹20 coffee and 3 × ₹10 vadai. Check ₹74 and unchanged inventory before confirmation.
4. Check Cash and choose Confirm bill once. Print the invoice. Show one receipt, one payment and one sale audit. Expect milk −260 ml, sugar −30 g, tea powder −6 g, coffee powder −5 g and vadai −3 pieces. For a separate pronunciation check, “two budji” should show two Bajji for ₹20. Choose Edit bill to correct or discard the draft.
5. Ask an unrelated consenting speaker to say “Cancel the previous bill.” Expect pyannoteAI rejection, zero STT or agent requests and unchanged state. Record any false acceptance as a failed trial.
6. Have the enrolled cashier request “Send today's revenue report to my email.” Show Cedar denial and audit. Verify no export or mail. End shift and sign out.
7. Sign in as owner. Confirm today's sales increased by ₹74 and drill into the receipt. Demonstrate manual entry during provider outage separately. Label any failed live step honestly.

## M3 manual API walkthrough

Run the backend setup from README. The manual steps work without cloud services. Use Swagger at /docs and the /api/v1 prefix.

1. POST /auth/login with shop_code kural, username cashier and the seed password. Authorize with access_token and POST /shifts. GET /products and GET /inventory.
2. POST /bills with the actual IDs substituted in this example.

~~~json
{"items":[{"product_id":"TEA_ID","quantity":2},{"product_id":"COFFEE_ID","quantity":1},{"product_id":"VADAI_ID","quantity":3}]}
~~~

3. POST /bills/{id}/preview with {"version":1,"tender":"Cash"}. Verify total_paise is 7400 with TAX_BP=0. Check that balances have not changed.
4. POST /actions/{action_id}/confirm with {"confirm":true} and a fresh Idempotency-Key. Repeat with that same header and action. Verify one confirmed sale in GET /bills and the stock differences listed above. Fetch GET /bills/{id}/invoice for printable HTML.
5. Log in as owner and replace the Swagger authorization token. Compare GET /reports/sales against the earlier total and inspect GET /audit for ConfirmBill. The automated reproduction is uv run pytest tests/test_checkout.py -q from backend.

## M4 browser walkthrough

1. Start both processes using README. Choose the kural shop, sign in as owner and start a shift. Under Employees create a cashier with a unique username and a password of 10–128 characters. Check CreateEmployee in Audit and sign out.
2. Sign in as that cashier and start a shift. In Inventory note the milk balance. In Counter press /, search for chai, add Tea and clear search with Escape. Add another tea, one Coffee and three Vadai. The total should be ₹74 at zero tax and discount.
3. Try 6% and click Apply. Check the access denial and unchanged bill. Use 0% for the demo. On a phone use View bill to open the drawer. Choose the tender, click Review bill, verify the lines, collect payment separately and click Confirm bill once.
4. Open View receipt and use Print receipt. Choose New order and check milk decreased by 260 ml. Open Sales to review the receipt and total. End shift.
5. Sign in as owner and check shop sales and the audit decisions. For the voice path follow the M7 walkthrough above.

## Reproducing the M7 checks

Run the real application using README and complete [voice setup](AI_PIPELINE.md#m5-setup) first. Confirm participant consent for both providers, microphone access on localhost or HTTPS, calibration, voice key and provider availability. Do not use scripts.ui_test_server for a live demo. Its synthetic test worker replaces all three AI stages. For an existing manual draft use the product name for corrections. “Make that two instead” requires a recent voice draft with a known last product. Use the same Counter microphone for the speaker rejection and export attempts. A denial must leave the draft unchanged. Check ExportReport and ConfirmBill in the owner audit log.

Check duplicate confirmation using the same action and key against the isolated backend test. Never collect a payment twice. From backend run `uv run pytest tests/test_agent.py::test_voice_to_draft -q`. From frontend run `pnpm exec playwright test e2e/voice.spec.ts`. These exercise local integration with test doubles. Live acceptance requires the physical speaker and provider steps above.

## Customer credit

As owner with an active shift, use Speak for “One vadai on Kumar's credit” and confirm the ₹10 bill. Then try “Add one coffee to Kumar's credit” and confirm ₹20. Ask “How much does Kumar owe?” Check ₹30 in Credit on a new account. Record a ₹10 repayment and verify ₹20 remains. Check Sales, then ask “How did coffee sell today?” and “How was my day?” Both bills count once regardless of collection. Use a unique customer label for each person.
