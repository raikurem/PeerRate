
from functools import wraps
from flask import session, request, jsonify, redirect, url_for


DEFAULT_RUBRIC = [
    {"id": 990001, "name": "Participation", "weight": 20},
    {"id": 990002, "name": "Task contribution", "weight": 20},
    {"id": 990003, "name": "Quality of work", "weight": 20},
    {"id": 990004, "name": "Reliability", "weight": 20},
    {"id": 990005, "name": "Teamwork", "weight": 20},
]


def get_task(cursor, task_id):
    cursor.execute(
        "SELECT section_id, rating_open, group_set_id FROM tasks WHERE id = %s",
        (task_id,)
    )
    return cursor.fetchone()


def get_group_info(cursor, group_id):
    cursor.execute(
        "SELECT s.id, s.section_id FROM groups_ g "
        "JOIN group_sets s ON s.id = g.group_set_id WHERE g.id = %s",
        (group_id,)
    )
    return cursor.fetchone()


def get_role(cursor, section_id, user_id):
    cursor.execute(
        "SELECT role FROM section_members WHERE section_id = %s AND user_id = %s",
        (section_id, user_id)
    )
    row = cursor.fetchone()
    return row[0] if row else None


def account_role(cursor, user_id):
    cursor.execute(
        "SELECT role FROM users WHERE id = %s",
        (user_id,)
    )
    row = cursor.fetchone()
    return row[0] if row and row[0] in ("teacher", "student") else None


def role_required(required_role):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            if "user_id" not in session:
                if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                    return jsonify(success=False, error="Please log in again."), 401
                return redirect(url_for("login"))

            if session.get("account_role") != required_role:
                return redirect(url_for("dashboard"))

            return view_func(*args, **kwargs)

        return wrapped_view
    return decorator
