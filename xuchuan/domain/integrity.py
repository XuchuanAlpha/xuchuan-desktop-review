"""Release check of the entry file and release notes against the manifest."""
import hashlib
import json
from dataclasses import dataclass

from .. import config
from .. import message_templates_zh as _mt


@dataclass(frozen=True)
class ReleaseTarget:
    path: str
    startup_hash: str | None = None
    tool: bool = True
    package_witness: bool = False


RELEASE_REGISTRY = {
    "source": ReleaseTarget("xuchuan_desktop.pyw", startup_hash="source_sha256"),
    "release_notes": ReleaseTarget("xuchuan-release-notes.md", startup_hash="notes_sha256"),
    "manifest": ReleaseTarget("xuchuan_release_manifest.json"),
    "development_rules": ReleaseTarget("DEVELOPMENT_RULES.md"),
    "format_card": ReleaseTarget("requirements-format-card.md"),
    "requirements_example": ReleaseTarget("EXAMPLE_requirements_list.md"),
    "appendix_example": ReleaseTarget("EXAMPLE_appendix.md"),
    "bundled_guidance": ReleaseTarget("xuchuan-submission-format.md"),
    "runtime_package": ReleaseTarget("xuchuan"),
    "package_guidance": ReleaseTarget("xuchuan/domain/submission_guidance.py", tool=False, package_witness=True),
    "package_audit": ReleaseTarget("xuchuan/audit_trail.py", tool=False, package_witness=True),
}

RELEASE_TARGETS = {key: item.path for key, item in RELEASE_REGISTRY.items() if item.tool}
PACKAGE_WITNESS_PATHS = frozenset(item.path for item in RELEASE_REGISTRY.values() if item.package_witness)


def release_integrity():
    """Detect modified source under the same version; the manifest is not a digital signature or publisher identity."""
    try:
        manifest = json.loads(config.RELEASE_MANIFEST_FILE.read_text(encoding="utf-8"))
        source = config.ENTRY_FILE
        if manifest.get('version') != config.VERSION:
            return False, _mt.MT_RELEASE_INTEGRITY_BANNER_007
        if manifest.get('source_filename') != source.name:
            return False, _mt.MT_RELEASE_INTEGRITY_BANNER_005
        startup_paths = {RELEASE_REGISTRY["source"].path: source,
                         RELEASE_REGISTRY["release_notes"].path: config.RELEASE_NOTES_FILE}
        for target in RELEASE_REGISTRY.values():
            if target.startup_hash is None:
                continue
            filename = startup_paths[target.path]
            if not filename.is_file() or hashlib.sha256(filename.read_bytes()).hexdigest() != manifest.get(target.startup_hash):
                return False, _mt.MT_TPL_INTEGRITY_005.format(p0=filename.name)
        if manifest.get('status') == 'review_candidate':
            return True, _mt.MT_TPL_INTEGRITY_006.format(VERSION=config.VERSION)
        if manifest.get('status') != 'released':
            return False, _mt.MT_TPL_INTEGRITY_007.format(VERSION=config.VERSION)
        return True, _mt.MT_TPL_INTEGRITY_008.format(VERSION=config.VERSION)
    except (OSError, TypeError, ValueError, KeyError):
        return False, _mt.MT_RELEASE_INTEGRITY_BANNER_004
