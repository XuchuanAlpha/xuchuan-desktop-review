"""Offline Shield release gate. No candidate code or positive-control fixture is executed.
Usage: python run_shield.py --scanner-root /path/to/shield --release-dir . --output shield_report.json
"""
import argparse
import hashlib
import json
import socket
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

GATE_VERSION = '1.0'
REQUIRED_LAYERS = {'L1', 'L2', 'L3', 'Agent'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_files(directory):
    directory = directory.resolve()
    targets = []
    for path in sorted(directory.rglob('*')):
        if path.suffix.lower() not in {'.py', '.pyw'} or '__pycache__' in path.parts:
            continue
        if path.name.startswith('test_') or path.name.endswith('_test.py'):
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(directory):
            raise ValueError('Source symlinks and escaped paths are refused')
        if path.is_file():
            targets.append(path)
    if not targets or not (directory / 'xuchuan_desktop.pyw').is_file():
        raise ValueError('The application source must be in the scan scope')
    return targets


def finding_key(record, finding):
    parts = [record['filename'], record['sha256'], finding.get('detection_rule'),
             finding.get('line'), finding.get('evidence')]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=True).encode()).hexdigest()


def validate_report(report, directory, triage=None):
    """Fail closed on empty scope, skipped controls/layers, stale bytes or open findings."""
    directory = directory.resolve()
    expected = {path.relative_to(directory).as_posix() for path in source_files(directory)}
    records = report.get('sources', [])
    actual = [record['filename'] for record in records]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError('Scanned source scope is missing, duplicated or unexpected')
    if report.get('remote_l3') is not False or report.get('network_calls') != 0:
        raise ValueError('This gate requires offline scanning')
    for layer in REQUIRED_LAYERS:
        control = report.get('controls', {}).get(layer, {})
        hits = control.get('findings', [])
        if not any(hit.get('detection_layer') == layer for hit in hits):
            raise ValueError('A required positive control did not detect its own layer')
    decisions = triage or {}
    used, accepted = set(), []
    for record in records:
        path = directory / record['filename']
        if not path.resolve().is_relative_to(directory) or digest(path) != record['sha256']:
            raise ValueError('Source bytes changed after scanning')
        if record.get('filesScanned') != 1 or set(record.get('layers', [])) != REQUIRED_LAYERS:
            raise ValueError('Source scan did not complete all required local layers')
        for finding in record.get('findings', []):
            key = finding_key(record, finding)
            decision = decisions.get(key, {})
            if (decision.get('status') != 'false_positive' or
                    not str(decision.get('reason', '')).strip() or
                    not str(decision.get('reviewer', '')).strip()):
                raise ValueError('Unresolved finding blocks candidate handoff')
            used.add(key)
            accepted.append({'finding_key': key, **decision})
    if set(decisions) != used:
        raise ValueError('Stale or unrelated triage entries are refused')
    return accepted


def scan(scanner_root, directory, output, triage=None):
    directory = directory.resolve()
    scanner_root = scanner_root.resolve()
    scanner = scanner_root / 'deepsec' / 'shield' / 'scanner.py'
    if not scanner.is_file():
        raise ValueError('Shield scanner is unavailable')
    targets = source_files(directory)
    # Block socket connections before importing the scanner, in addition to disabling remote flags.
    def deny(*args, **kwargs):
        raise RuntimeError('Offline release gate blocks socket connections')
    socket.socket.connect = deny
    socket.socket.connect_ex = deny
    socket.create_connection = deny
    package = types.ModuleType('deepsec')
    package.__path__ = [str(scanner_root / 'deepsec')]
    sys.modules['deepsec'] = package
    from deepsec.shield.scanner import scan_text, ScanOptions
    options = ScanOptions(l1=True, l2=True, l3=True, remote_l3=False, agent_audit=True)
    tool_files = sorted(path for path in (scanner_root / 'deepsec').rglob('*')
                        if path.is_file() and path.suffix in {'.py', '.json', '.yaml', '.yml'})
    provenance = [{'filename': path.relative_to(scanner_root).as_posix(), 'sha256': digest(path)}
                  for path in tool_files]
    report = {'gate_version': GATE_VERSION, 'timestamp': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'remote_l3': False, 'network_calls': 0, 'scanner_files': provenance,
              'scope_exclusions': 'Unit-test Python files, reports and text fixtures; controls are scanned separately.',
              'sources': [], 'controls': {}, 'gate_passed': False}
    for path in targets:
        raw = path.read_bytes()
        record = scan_text(raw.decode('utf-8'), path.relative_to(directory).as_posix(),
                           language='python', options=options).to_dict()
        record.update(filename=path.relative_to(directory).as_posix(), sha256=hashlib.sha256(raw).hexdigest())
        report['sources'].append(record)
        print(f"Scanned {record['filename']}: {len(record['findings'])} findings", flush=True)
    for layer in sorted(REQUIRED_LAYERS):
        control_path = directory / 'shield_controls' / (layer + '.txt')
        raw = control_path.read_bytes()
        record = scan_text(raw.decode('utf-8'), 'synthetic_' + layer + '.txt',
                           language='python', options=options).to_dict()
        record['fixture_sha256'] = hashlib.sha256(raw).hexdigest()
        report['controls'][layer] = record
    try:
        report['triage'] = validate_report(report, directory, triage)
        report['gate_passed'] = True
    except ValueError as error:
        report['gate_error'] = str(error)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scanner-root', type=Path, required=True)
    parser.add_argument('--release-dir', type=Path, default=Path(__file__).parent)
    parser.add_argument('--output', type=Path, default=Path(__file__).with_name('shield_report.json'))
    parser.add_argument('--triage', type=Path, help='Optional reviewed, hash-bound false-positive decisions')
    args = parser.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    triage = json.loads(args.triage.read_text(encoding='utf-8')) if args.triage else None
    report = scan(args.scanner_root, args.release_dir, args.output, triage)
    print(json.dumps({'gate_passed': report['gate_passed'], 'sources': len(report['sources']),
                      'findings': sum(len(record['findings']) for record in report['sources']),
                      'report': args.output.name}, indent=2))
    return 0 if report['gate_passed'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
