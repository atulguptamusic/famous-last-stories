"""Run-bound output identity for future initial producers only.

This does not approve media, bind a project to READY, or modify old results.
Repairs and existing workers keep their original output schema and prompt.
"""
import json
import os
from pathlib import Path
import re
import stat

CONTRACT_ID = 'future_initial_producer_output_v1'
FIELD = 'initialProducerOutputContract'
SCHEMA_PATH = Path(__file__).resolve().parents[1] / 'production/initial-producer-output-v1.schema.json'
MAX_BLOCKED_REASON = 800
FIELDS = {'schemaVersion', 'contractId', 'runId', 'schemaPath', 'schemaSha256',
          'recordedAt', 'maximumBlockedReasonCharacters'}
PROVENANCE_SCHEMA = {'type': 'object', 'properties': {'runId': {'type': 'string', 'pattern': r'^\d{8}T\d{6}Z$'}},
                     'required': ['runId'], 'additionalProperties': False}


def _schema(C):
    path = SCHEMA_PATH
    info = path.lstat()
    if (path.resolve() != path or not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
            info.st_nlink != 1 or info.st_mode & 0o022 or not 0 < info.st_size <= 32 * 1024):
        raise ValueError('Protected versioned initial producer schema required')
    value = json.loads(path.read_text())
    if (value.get('type') != 'object' or value.get('additionalProperties') is not False or
            value.get('properties', {}).get('provenance') != PROVENANCE_SCHEMA or
            'provenance' not in value.get('required', [])):
        raise ValueError('Versioned initial producer provenance schema differs')
    return path, C.sha(path)


def prepare(C, run, context):
    """Return a new binding; caller durably records it before starting worker."""
    rid = run.get('id')
    if (not isinstance(rid, str) or not re.fullmatch(r'\d{8}T\d{6}Z', rid) or
            run.get('status') != 'PRODUCING' or FIELD in run or run.get('producerPhase') or
            run.get('producerPhaseActive') or context.get('runId') != rid or
            context.get('workspace') != str(C.WORK) or
            context.get('outputResult') != str(C.ROOT / 'runs' / rid / 'producer-result.json')):
        raise ValueError('Only a newly selected initial producer may receive this output contract')
    path, digest = _schema(C)
    return {'schemaVersion': 1, 'contractId': CONTRACT_ID, 'runId': rid, 'schemaPath': str(path),
            'schemaSha256': digest, 'recordedAt': C.NOW().isoformat(),
            'maximumBlockedReasonCharacters': MAX_BLOCKED_REASON}


def prompt_append(binding):
    return ('\n\nINITIAL PRODUCER OUTPUT CONTRACT V1:\n'
            'Use the versioned output schema in initialProducerOutputContract. '
            'For both READY_FOR_REVIEW and BLOCKED, include the required provenance object '
            'with its sole field runId copied exactly from RUN CONTEXT.runId. '
            'The exact value for this worker is ' + json.dumps(binding['runId']) + '. '
            'For BLOCKED, reason must be a nonempty string of at most 800 characters with '
            'no leading or trailing whitespace, so the unchanged coordinator failure record '
            'retains that exact reason. Preserve truthful blockedReasons. '
            'This identity field adds no media approval or publishing authority.\n')


def validate(C, run, context, binding, result):
    """Check the sealed identity before either BLOCKED or READY handling."""
    path, digest = _schema(C)
    rid = run.get('id')
    if (set(binding) != FIELDS or binding.get('schemaVersion') != 1 or
            binding.get('contractId') != CONTRACT_ID or binding.get('runId') != rid or
            binding.get('schemaPath') != str(path) or binding.get('schemaSha256') != digest or
            binding.get('maximumBlockedReasonCharacters') != MAX_BLOCKED_REASON or
            run.get(FIELD) != binding or context.get(FIELD) != binding or context.get('runId') != rid):
        raise ValueError('Initial producer output schema or run binding changed')
    saved = C.read(C.ROOT / 'runs' / rid / 'run.json')
    if saved.get('id') != rid or saved.get('status') != 'PRODUCING' or saved.get(FIELD) != binding:
        raise ValueError('Saved initial producer output binding changed')
    provenance = result.get('provenance') if isinstance(result, dict) else None
    if (not isinstance(provenance, dict) or set(provenance) != {'runId'} or
            provenance.get('runId') != rid):
        raise ValueError('Initial producer result provenance does not match its exact run')
    if result.get('status') == 'BLOCKED':
        reason = result.get('reason')
        if (not isinstance(reason, str) or not 0 < len(reason) <= MAX_BLOCKED_REASON or
                reason != reason.strip() or C.failure_text(AssertionError(reason), 1000) != reason):
            raise ValueError('Initial producer BLOCKED reason must preserve its exact bounded failure record')
