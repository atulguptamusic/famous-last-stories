# Complete Facebook inventory reads

The publisher enumerates all video IDs from the authorized page, following every
ID-only pagination cursor to its terminal response. It then reads title and
description by ID in batches of at most 50. Every batch must resolve exactly
the requested IDs without error objects; missing IDs stop publication. Existing
normalized title and topic checks cover the resulting whole account inventory.

This avoids a reproduced Meta edge-expansion failure: HTTP 500, Graph code 1,
requesting less data. On 7 October, full-field pagination stalled after 426 rows,
while independent ID enumeration and metadata-by-ID resolved the same complete
459-video inventory. Removing permalink_url alone did not repair the problem.

Only read-only requests retry transient 500/502/503/504 or connection/timeout
failures, with three attempts per unchanged cursor and smaller batches after
exhaustion. Authentication, permissions, other client errors, malformed data,
foreign paging endpoints, repeated cursors/IDs and incomplete metadata fail
closed. Adapter retries are disabled, and the existing action deadline bounds
the entire scan. Diagnostics expose numeric status/codes and transport classes,
never tokens, URLs, cursor values, raw response bodies or exception text.

ID-only enumeration starts with 100 IDs per page, then falls back to 10, 5 and 1
only after bounded retries of the unchanged cursor. The earlier v1 helper
overrode the requested limit with 10 and failed before completing the inventory.
A fresh 7 October read verified all 459 IDs and metadata records using 100 first;
two transient failures at one cursor cleared on the third identical request.
This diagnostic is evidence for the repair, not a substitute for a new full
preflight in the publisher.

Repair version: complete_ids_then_metadata_100_v2. The video, metadata, authorization,
quality gates, one-upload rule and US route checks are unchanged. A failed
reservation requires an explicit audited operator action; timers do not retry it.
