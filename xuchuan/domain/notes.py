"""Notes: receipts, approval, discard and revocation."""
from ..storage import stored_values as _sv
from .. import message_templates_zh as _mt


def note_receipt_display(connection, status, note_id):
    """§8.2: a resubmission receipt is never rewritten; its note's current state is appended."""
    if status != _sv.SV_NOTE_RECEIPT_PROTOCOL_001 or note_id is None:
        return status
    row = connection.execute(_sv.SV_SQL_DDL_029, (note_id,)).fetchone()
    if row is None or row[0]:
        return status
    current = _sv.SV_APPROVAL_STATUS_001 if row[2] else _sv.SV_NOTE_RECEIPT_PROTOCOL_003 if row[1] else _sv.SV_APPROVAL_STATUS_002
    return _mt.MT_TPL_NOTES_009.format(status=status, current=current)


def last_note_receipt(connection):
    latest = connection.execute(
        _sv.SV_SQL_DDL_044
    ).fetchone()
    if not latest:
        return {_sv.SV_MODEL_CONTEXT_PROTOCOL_003: _mt.MT_NOTE_RECEIPT_PROTOCOL_002}

    reply_id = latest[0]
    receipt = connection.execute(
        """SELECT r.status, n.id, n.content, n.revoked FROM note_receipt r
           LEFT JOIN agent_note n ON n.id = r.note_id WHERE r.reply_id = ?""",
        (reply_id,),
    ).fetchone()
    if receipt is None:
        # Earlier builds stored the source question with the note.
        note = connection.execute(_sv.SV_SQL_DDL_030, (reply_id,)).fetchone()
        if not note:
            return {_sv.SV_MODEL_CONTEXT_PROTOCOL_003: _mt.MT_NOTE_RECEIPT_PROTOCOL_003}
        receipt = (_mt.MT_NOTE_RECEIPT_PROTOCOL_004, *note)
    status, note_id, content, revoked = receipt
    result = {_sv.SV_MODEL_CONTEXT_PROTOCOL_003: note_receipt_display(connection, status, note_id)}
    if note_id is not None:
        result.update({_mt.MT_MODEL_CONTEXT_PROTOCOL_049: note_id, _sv.SV_NOTE_RECEIPT_PROTOCOL_003: bool(revoked) and status != _sv.SV_NOTE_RECEIPT_PROTOCOL_002})
        if not revoked and status != _sv.SV_NOTE_RECEIPT_PROTOCOL_002:
            result[_sv.SV_DELIVERY_KIND_LABEL_003] = content
    return result


def set_note_revoked(connection, note_id, revoked):
    with connection:
        connection.execute(_sv.SV_SQL_DDL_049, (int(revoked), note_id, note_id))


def approve_note(connection, note_id):
    with connection:
        changed = connection.execute(
            "UPDATE agent_note SET review_pending = 0, revoked = 0 WHERE id = ? AND review_pending = 1",
            (note_id,),
        ).rowcount
        if changed:
            # §8.2: only the receipt of the turn that created the note changes; later turns that
            # resubmitted the same note keep their own receipt.
            connection.execute(_sv.SV_SQL_DDL_020,
                               (note_id,))
    return bool(changed)


def discard_pending_note(connection, note_id):
    with connection:
        changed = connection.execute(
            "UPDATE agent_note SET review_pending = 0 WHERE id = ? AND review_pending = 1",
            (note_id,),
        ).rowcount
        if changed:
            # §8.2: only the receipt of the turn that created the note changes; later turns that
            # resubmitted the same note keep their own receipt.
            connection.execute(_sv.SV_SQL_DDL_026,
                               (note_id,))
    return bool(changed)


def pending_note_id_for_reply(connection, reply_id):
    return connection.execute(
        "SELECT note_id FROM note_receipt WHERE reply_id=?", (reply_id,)
    ).fetchone()


def note_review_row(connection, number):
    return connection.execute("""
                SELECT n.created_at, n.content, n.review_source, c.message
                FROM agent_note n JOIN conversation c ON c.id=n.source_id
                WHERE n.id=? AND n.review_pending=1
            """, (number,)).fetchone()


def list_notes_and_failures(connection):
    return connection.execute(_sv.SV_SQL_DDL_036).fetchall()
