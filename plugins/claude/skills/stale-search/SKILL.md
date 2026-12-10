---
name: stale-search
description: Diagnose typeahead results that revert, stale request errors or a spinner that stops too soon. Use when a user reports overlapping UI requests settling out of order.
---

# Keep the newest search in control

Identify the state that belongs to the active search. Reason about completion order locally using the examples below. This guide requires no remote service.

## Reproduce the race

Start request A for “ca”, then B for “cat”. Hold both responses. Finish B first with the result “cat”. Release A last. Repeat once with an A success and once with an A failure. The result must stay “cat” and the old request must leave the error state alone.

Now settle A while B is still pending. The loading indicator must remain visible. If only this case fails, inspect the cleanup path. A guard around the success handler alone misses unconditional cleanup.

## Apply a single ownership rule

Assign each new search a fresh generation scoped to its search view. Capture that generation before waiting. Commit a result, error or loading transition only if the generation is still current. Invalidate it on clear and disposal. Cancellation can save work, but a response may already have reached a later processing step. Repeated identical query strings still need distinct generations.

## Prove the change

Control settlement directly with deferred responses so the check does not depend on elapsed time. Include a current-request failure that must still display an error, a clear while waiting that must stay empty and an A → B → A sequence where only the final A may update the view.

Name the transition responsible for the regression. Report what was tested and any remaining uncertainty.
