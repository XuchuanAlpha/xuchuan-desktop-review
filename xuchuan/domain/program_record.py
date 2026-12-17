"""Local program records answered without the model (status questions)."""
import json
import re

from .. import config
from ..storage.backup import backup_inventory, latest_backup_evidence
from ..storage import stored_values as _sv
from .. import message_templates_zh as _mt


STATUS_QUESTION = re.compile(
    _mt.MT_PROGRAM_RECORD_TEXT_009
)


def program_question_kind(question):
    text = question.strip().rstrip("？?。！!").strip()
    if not STATUS_QUESTION.fullmatch(text):
        return None
    return "backup" if _mt.MT_PROGRAM_RECORD_TEXT_005 in text else "tools"


def program_record_for_question(connection, kind):
    if kind == "backup":
        records = []
        for prefix, title in (("hour", _mt.MT_PROGRAM_RECORD_TEXT_007), ("manual", _mt.MT_PROGRAM_RECORD_TEXT_002)):
            evidence = latest_backup_evidence(config.BACKUP_DIRECTORY, prefix)
            if _sv.SV_PROGRAM_RECORD_TEXT_002 in evidence:
                records.append(
                    _sv.SV_TPL_PROGRAM_RECORD_018.format(title=title, p3=evidence[_sv.SV_PROGRAM_RECORD_TEXT_002], p5=evidence[_sv.SV_BACKUP_METADATA_RECORD_010], p7=evidence[_sv.SV_BACKUP_METADATA_RECORD_001])
                )
        if records:
            return "\n".join(records + [_mt.MT_PROGRAM_RECORD_TEXT_004,
                                       json.dumps(backup_inventory(config.BACKUP_DIRECTORY), ensure_ascii=False, indent=2)])
        return _mt.MT_PROGRAM_RECORD_TEXT_006
    recent = connection.execute(_sv.SV_SQL_DDL_009).fetchone()
    if recent:
        return _mt.MT_TPL_PROGRAM_RECORD_010.format(p1=recent[0], p3=recent[1])
    return _mt.MT_PROGRAM_RECORD_TEXT_008
