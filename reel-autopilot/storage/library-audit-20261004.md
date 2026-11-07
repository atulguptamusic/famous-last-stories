# Google Drive source-library migration audit — 4 October 2026

Read-only inventory: no sources moved, deleted or uploaded.

- Audio/video distinct allocated bytes: 25,781,268,480 (24.01 GiB).
- Images/inspection frames: 2,362,150,912 bytes (2.20 GiB).
- Tagged source/raw media: 9,160,916,992 bytes (8.53 GiB).
- Tagged derived clips: 3,574,595,584 bytes (3.33 GiB).
- Other categories retained in library-audit-20261004-inventory.json; classification is by path, not semantic certainty.
- 486 hardlinked media inodes found; 21 have links outside the scanned audio/video set. Whole-inode offload needs alias reconciliation.
- 272 older projects have root-owned private DRIVE-ARCHIVED-SOURCES-20261004.json markers; do not replace or assume these prove complete new library registration.

## Safe first test

Use remotion-beatles-rooftop-stockings-20260923/public/source/alan-setup.mp4 (2,510,253 bytes); old project final receipt PUBLISHED_VERIFIED; unique codexmobile-owned inode; source URL, exact source offset and matching SHA exist in research/sources.json. The project has no prior archive marker. Full private test metadata is in library-audit-20261004-first-batch.json.

## Clean initial batch

11 source paths, 1,083,572,224 allocated bytes (1.009 GiB), all exact source-manifest SHA matches, nlink1, old legacy final receipts verified; no previous ARCHIVE markers. Full paths/provenance/stats in library-audit-20261004-clean-batch.json.

## Exclusions and preconditions

Exclude every automatic production project, especially READY Morello 20261004T091427Z and PRODUCING Harris 20261004T103000Z. Exclude rendered exports, narration/mixes, clips, QA, code, receipts and linked source aliases from this first migration. Hold canonical locks and kernel leases; refresh identity/content checks before any mutation. Verify complete remote readback and restoration by SHA, retain project restoration mapping and source provenance, then evict only approved inactive original source paths. Cloud capacity and private folder ownership remain the parent implementation's responsibility.
