# Verified closed analytics raw offload — 6 November 2026

A bounded foreground storage operation completed while the current root producer was idle at its disk gate. The unchanged canonical four idle guards and selected-file writer-excluding leases protected every operation. No new worker, timer, publisher or production allocation was started.

The exact 255 closed raw JSON members are indexed in `../state/analytics-history-20261106T1355/index.json`. They total 197,731,094 original bytes from historical October11–30 analytics captures. Summaries, reports, current/latest analytics, all source footage and project QA remain local. Per-run `RAW-DRIVE-RESTORE.json` files identify affected captures.

The private owner-only Google Drive backup ID is `1AM814ot4OdncmAiwaozukdOsEvj5kf_X` in the existing Famous Last Stories Media Library. The archive is48,895,187bytes; SHA256`0ee18b97363cc4d2242a65b9b53731a75ea8e7d979ebef601bf2021ba311c829`, MD5`692253b859fc8584a99a97b9419f8bbe`. Its complete local TAR decompression and every member SHA256 passed before upload; a fresh private complete remote readback matched all archive bytes before local removal. The release receipt records199,524,352allocated bytes recovered.

Restore only required missing members: read the exact index and manifest, fetch this known ID through the connected Drive tool, verify the whole archive SHA256/MD5, then extract only the indexed exact member into an absent owned path and check its original SHA256. Never overwrite current records or treat restored historical analytics as fresh metrics.

This one-off scope is closed. Do not replay its uploader, removal pass, or original20October helper. The new retained implementation is the current Freddie project's `scripts/analytics-history-foreground-v2.py`; the original helper remains unchanged. All former production, archive, reserve, spacing, daily-count and release checks remain in force.

Two additional closed-history batches completed under the same four canonical idle guards and exact-file writer leases while the root render console was closed:

- `../state/analytics-history-20261106T1422/`: 79 October31–November5 raw members, 64,554,119 original bytes, 65,159,168 allocated bytes released. Private Drive ID `1ccHHKYMPvFdk8dIcTW6CCwjYZU8Zpu3T`; archive size16,719,882, SHA256 `460b5dc763eda0cf45e74d6d1017d2ce6db61555452f30347d77263525a010a8`.
- `../state/analytics-history-20261106T1427/`: 3,000 remaining small closed raw members through November5, 93,819,697 original bytes, 111,054,848 allocated bytes released. Private Drive ID `1GNt8oAs98key0Z6M5FqiO0oe5nOvWdod`; archive size6,203,484, SHA256 `917e16199fe482178964784e1891811912afff00699b69bc6ecb508c242bfcf3`. Its per-run locator is `RAW-DRIVE-RESTORE-SMALL-20261106T1427.json`, alongside any older locator.

Both actual full remote readbacks and local member decompressions passed before removal. Their release receipts and exact indexes are authoritative. These scopes are closed: do not replay their upload/removal helpers. Current/latest analytics, summaries, source footage and QA were excluded. Restore the exact missing members using the procedure above; do not treat historical raw captures as fresh owner metrics.
