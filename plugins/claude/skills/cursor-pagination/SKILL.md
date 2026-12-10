---
name: cursor-pagination
description: Diagnose missing or repeated feed items when two records share a timestamp at a page boundary. Use for a user asking about keyset pagination, cursor comparisons or inconsistent page traversal.
---

# Preserve every row across a timestamp tie

Derive the order, cursor fields and next-page comparison from the user’s described behavior. Work locally. No connection or external material is needed.

## Pin down the boundary

Consider tenant A with rows (10:00, 9), (10:00, 7), (10:00, 4), (09:59, 8). Page size is two. The first page ends at ID 7. Filtering on an earlier timestamp loses ID 4. Including the full timestamp group repeats IDs 9 and 7.

## Make order and comparison agree

For descending time and descending ID, carry both values from the last returned row. Continue with rows whose time is earlier, plus rows whose time is equal and ID is smaller. Keep the account and filter conditions around both alternatives. Preserve timestamp precision. Use a stable unique tie breaker. Mixed sort directions require their own comparison for each field.

When retrieving one extra row to determine whether another page exists, derive the cursor from the last row actually returned. A mutable sort key can move during traversal. State the consistency guarantee before promising a fixed snapshot.

## Check the result

Expect IDs [9, 7] then [4, 8] then an empty page. Add a second tenant at the same timestamp. The first tenant’s results must stay unchanged. Compare the concatenated IDs with the original ordered sequence, including length and order. A set comparison alone can hide duplicates.

Report the first diverging boundary and the smallest change that accounts for it. Separate predictions from observed results.
