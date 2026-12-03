"""CRUD on notes.

Every query filters on ``owner_id = g.user_id``. A note that exists but
belongs to someone else is answered exactly like a note that does not exist
(404), so the API does not reveal which ids are in use.
"""

from flask import Blueprint, abort, g, jsonify, request

from . import validation
from .auth import login_required
from .db import get_db

bp = Blueprint("notes", __name__, url_prefix="/notes")

def _get_owned_note(note_id: int) -> dict:
    row = get_db().execute(
        "SELECT id, title, body, created_at FROM notes WHERE id = ? AND owner_id = ?",
        (note_id, g.user_id),
    ).fetchone()
    if row is None:
        abort(404)
    return dict(row)


@bp.get("")
@login_required
def list_notes():
    rows = get_db().execute(
        "SELECT id, title, body, created_at FROM notes WHERE owner_id = ? ORDER BY id",
        (g.user_id,),
    ).fetchall()
    return jsonify([dict(row) for row in rows])


@bp.post("")
@login_required
def create_note():
    data = validation.json_object(request)
    note_title = validation.title(data.get("title"))
    note_body = validation.body(data.get("body", ""))

    db = get_db()
    cursor = db.execute(
        "INSERT INTO notes (owner_id, title, body) VALUES (?, ?, ?)",
        (g.user_id, note_title, note_body),
    )
    db.commit()
    return jsonify(_get_owned_note(cursor.lastrowid)), 201


@bp.get("/<int:note_id>")
@login_required
def get_note(note_id: int):
    return jsonify(_get_owned_note(note_id))


@bp.put("/<int:note_id>")
@login_required
def update_note(note_id: int):
    data = validation.json_object(request)
    note_title = validation.title(data.get("title"))
    note_body = validation.body(data.get("body", ""))

    db = get_db()
    cursor = db.execute(
        "UPDATE notes SET title = ?, body = ? WHERE id = ? AND owner_id = ?",
        (note_title, note_body, note_id, g.user_id),
    )
    db.commit()
    if cursor.rowcount == 0:
        abort(404)
    return jsonify(_get_owned_note(note_id))


@bp.delete("/<int:note_id>")
@login_required
def delete_note(note_id: int):
    db = get_db()
    cursor = db.execute(
        "DELETE FROM notes WHERE id = ? AND owner_id = ?", (note_id, g.user_id)
    )
    db.commit()
    if cursor.rowcount == 0:
        abort(404)
    return "", 204
