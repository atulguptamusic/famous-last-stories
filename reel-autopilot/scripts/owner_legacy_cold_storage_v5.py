"""Preserve a second uncertain upload; permit only disjoint verified offloads.

V1–V4 and their original proof remain unchanged. Batch 27 was stopped after
part 1 returned a transport error without a Drive ID. All 260 original files
stay local, and the five actual accepted IDs are retained without retry.
"""
from pathlib import Path
import sys
import owner_legacy_cold_storage_v4 as P

V = P.V
AMENDMENT = V.BASE / 'second-quarantine-execution.json'
BASE_AUTHORITY = P.authority
BASE_STAGE = P.stage
BASE_PROTECTION = V.protection_now


def authority():
    q = BASE_AUTHORITY()
    a = V.private(AMENDMENT)
    V.require(a['originalRequestSha256'] == V.C.sha(V.REQUEST)
              and a['previousExecutorSha256'] == V.C.sha(Path(P.__file__))
              and a['executorSha256'] == V.C.sha(Path(__file__)),
              'Second quarantine executor binding changed')
    V.require(a['quarantinedBatches'] == [6, 27]
              and a['unknownUploadReplayAllowed'] is False,
              'Quarantine authority differs')
    held = V.batch(27)
    V.require(held['status'] == 'QUARANTINED_UNRESOLVED_UPLOAD'
              and all((V.C.WORK / r['path']).is_file() for r in held['files']),
              'Uncertain originals must remain local')
    V.require(V.C.sha(V.BASE / 'batch-027-transport.json') == a['actualTransportSha256'],
              'Actual transport evidence changed')
    return q


def protection_now():
    return BASE_PROTECTION() | {str(V.C.WORK / r['path']) for r in V.batch(27)['files']}


def stage():
    result = BASE_STAGE()
    if result['status'] == 'STAGED':
        m = V.batch(result['batch'])
        m['transportProfile'].pop('quarantineExcludedBatch', None)
        m['transportProfile']['quarantinedBatches'] = [6, 27]
        V.commit(m)
    return result


P.authority = authority
P.stage = stage
V.protection_now = protection_now

if __name__ == '__main__':
    V.require(sys.argv[1:] == ['serve'], 'Only foreground serve supported')
    P.serve()
