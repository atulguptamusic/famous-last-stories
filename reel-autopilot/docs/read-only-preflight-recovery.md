# Recovery of a read-only Facebook inventory failure

`control.py recover-preflight --run-id ID` is an explicit operator audit. Timers
do not invoke it. It accepts only the known Facebook inventory-pagination error
with the exact ten preparation files, the original US route trace, a stopped
held reservation, no upload or Story attempt/receipt, unchanged reviewed inputs,
an independent PASS and a fresh complete release gate. Unknown failures and
additional artifacts remain held.

The action performs no network call and authorizes no upload. It copies and
hashes every original preparation artifact into the run sidecar without moving
or deleting any evidence, records the previous reservation and failed slot,
then restores the exact reviewed reel to READY. It records that prior network
reads occurred; it never labels the directory empty or the earlier attempt
network-free. Each run permits only one such operator recovery.

The canonical publisher verifies the preservation audit before reservation,
then performs fresh US identity, complete inventory and duplicate preflight.
An explicit current exact-reel timing request can release it now; all caps,
spacing, quality, one-upload and Stories requirements still apply. Any failed
new attempt remains held and cannot be blindly retried.
