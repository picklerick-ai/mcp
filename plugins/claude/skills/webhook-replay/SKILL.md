---
name: webhook-replay
description: Diagnose a repeated webhook that creates an extra order, ledger entry or credit. Use when a user asks why a retried event changes local state twice or why a failed delivery disappears.
---

# One durable effect per event

Start with the event identity and the effect the user expected. Keep the diagnosis local. This guide requires no downloads, account access or network calls.

## Distinguish two failures

- A retry increments the balance twice. Look for a separate existence check before the update. Two handlers can both observe an empty table.
- A retry increments nothing after a crash. Look for a receipt committed before the balance update. The retry sees a receipt for work that never finished.

Use the provider’s stable event identity scoped to the correct account. A delivery attempt ID can change on retry. Two different events for the same order require a separate business rule.

## Design the smallest change

Enforce uniqueness on the scoped event key. Insert the receipt and apply the local change in one database transaction. Only the handler that inserts the receipt may apply the change. Roll back both operations if either fails. Acknowledge success after commit. External effects need their own idempotency boundary, such as an outbox and a recipient that deduplicates deliveries.

## Falsify the fix

Start with a balance of 10. Event E adds 4. Deliver E twice, including two handlers that start together. Expect 14 and one receipt. In a fresh case fail after receipt insertion, then retry. Expect 10 before the retry and 14 after it. Deliver the same ID to a second account and confirm that account receives its own credit.

Report the original symptom, the transaction boundary and which cases were actually observed. Label any unrun concurrency case explicitly.
