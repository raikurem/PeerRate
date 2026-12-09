import random
import string
import secrets
import mysql.connector

from flask import (
    Blueprint, request, session, flash,
    redirect, url_for, jsonify, render_template
)

from connection import get_connection
from helpers import (
    role_required,
    get_role,
    get_group_info,
    get_task,
    DEFAULT_RUBRIC
)
teacher_bp = Blueprint("teacher", __name__)


class InvalidSectionRefError(Exception):
    """Raised when a submitted group_set_id or criteria_set_id does not belong to the section."""


def _validate_section_refs(cursor, section_id, group_set_id, criteria_set_id):
    """Group sets must belong to the section; criteria sets to the logged-in teacher."""
    valid_group_id = None
    if group_set_id is not None:
        cursor.execute(
            "SELECT id FROM group_sets WHERE id = %s AND section_id = %s",
            (int(group_set_id), section_id),
        )
        row = cursor.fetchone()
        if not row:
            raise InvalidSectionRefError("Invalid group set selected.")
        valid_group_id = int(row[0])

    valid_criteria_id = None
    if criteria_set_id is not None:
        cursor.execute(
            "SELECT id FROM criteria_sets WHERE id = %s AND owner_id = %s",
            (int(criteria_set_id), session["user_id"]),
        )
        row = cursor.fetchone()
        if not row:
            raise InvalidSectionRefError("Invalid criteria set selected.")
        valid_criteria_id = int(row[0])

    return valid_group_id, valid_criteria_id


def _normalize_criteria_items(raw_items, max_len=100):
    """Strip, cap length, and deduplicate criterion names case-insensitively while preserving order."""
    seen = set()
    normalized = []
    for raw in raw_items:
        name = (raw or "").strip()[:max_len]
        if not name:
            continue
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            normalized.append(name)
    return normalized


def _delete_section_cascade(cursor, section_id):
    """Delete a section and all dependent rows inside the caller's transaction."""
    cursor.execute("SELECT id FROM tasks WHERE section_id = %s", (section_id,))
    task_ids = [row[0] for row in cursor.fetchall()]
    if task_ids:
        fmt = ",".join(["%s"] * len(task_ids))
        cursor.execute(
            f"DELETE FROM ratings WHERE task_id IN ({fmt})", tuple(task_ids))
    cursor.execute("DELETE FROM tasks WHERE section_id = %s", (section_id,))

    cursor.execute(
        "SELECT id FROM group_sets WHERE section_id = %s", (section_id,))
    gs_ids = [row[0] for row in cursor.fetchall()]
    if gs_ids:
        gs_fmt = ",".join(["%s"] * len(gs_ids))
        cursor.execute(
            f"SELECT id FROM groups_ WHERE group_set_id IN ({gs_fmt})", tuple(gs_ids))
        group_ids = [row[0] for row in cursor.fetchall()]
        if group_ids:
            g_fmt = ",".join(["%s"] * len(group_ids))
            cursor.execute(
                f"DELETE FROM group_members WHERE group_id IN ({g_fmt})", tuple(group_ids))
        cursor.execute(
            f"DELETE FROM groups_ WHERE group_set_id IN ({gs_fmt})", tuple(gs_ids))
        cursor.execute(
            f"DELETE FROM group_sets WHERE id IN ({gs_fmt})", tuple(gs_ids))

    cursor.execute(
        "DELETE FROM section_members WHERE section_id = %s", (section_id,))
    cursor.execute("DELETE FROM sections WHERE id = %s", (section_id,))


@teacher_bp.route("/create_task", methods=["POST"])
@role_required("teacher")
def create_task():
    title = (request.form.get("title") or "").strip()[:150]
    due_date = request.form.get("due_date") or None
    group_set_id = request.form.get("group_set_id", type=int)
    criteria_set_id = request.form.get("criteria_set_id", type=int)
    section_id = request.form.get("section_id", type=int)
    user_id = session["user_id"]

    if not section_id or not title:
        flash("Task title is required.", "error")
        return redirect(url_for("dashboard", section_id=section_id))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if get_role(cursor, section_id, user_id) != "teacher":
            flash(
                "You do not have permission to create tasks in this section.", "error")
            return redirect(url_for("dashboard"))

        group_set_id, criteria_set_id = _validate_section_refs(
            cursor, section_id, group_set_id, criteria_set_id
        )

        cursor.execute(
            """
            INSERT INTO tasks (title, due_date, group_set_id, criteria_set_id, section_id, rating_open)
            VALUES (%s, %s, %s, %s, %s, 1)
            """,
            (title, due_date, group_set_id, criteria_set_id, section_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("dashboard", section_id=section_id))


@teacher_bp.route("/update_task", methods=["POST"])
@role_required("teacher")
def update_task():
    task_id = request.form.get("task_id", type=int)
    section_id = request.form.get("section_id", type=int)
    title = (request.form.get("title") or "").strip()[:150]
    due_date = request.form.get("due_date") or None
    group_set_id = request.form.get("group_set_id", type=int)
    criteria_set_id = request.form.get("criteria_set_id", type=int)

    if not task_id or not section_id or not title:
        flash("Task title is required.", "error")
        return redirect(url_for("dashboard", section_id=section_id))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if get_role(cursor, section_id, session["user_id"]) != "teacher":
            flash(
                "You do not have permission to update tasks in this section.", "error")
            return redirect(url_for("dashboard"))

        # Verify task ownership within section_id before reading or modifying anything
        cursor.execute(
            "SELECT criteria_set_id, group_set_id FROM tasks WHERE id = %s AND section_id = %s",
            (task_id, section_id),
        )
        old_row = cursor.fetchone()
        if old_row is None:
            flash("Task not found.", "error")
            return redirect(url_for("dashboard", section_id=section_id))

        old_criteria_id = int(old_row[0]) if old_row[0] is not None else None
        old_group_id = int(old_row[1]) if old_row[1] is not None else None

        try:
            group_set_id, criteria_set_id = _validate_section_refs(
                cursor, section_id, group_set_id, criteria_set_id
            )
        except InvalidSectionRefError as exc:
            flash(str(exc), "error")
            return redirect(url_for("dashboard", section_id=section_id, task_id=task_id))

        if old_criteria_id != criteria_set_id or old_group_id != group_set_id:
            cursor.execute(
                "DELETE FROM ratings WHERE task_id = %s", (task_id,))

        cursor.execute(
            """
            UPDATE tasks
            SET title = %s, due_date = %s, group_set_id = %s, criteria_set_id = %s
            WHERE id = %s AND section_id = %s
            """,
            (title, due_date, group_set_id, criteria_set_id, task_id, section_id),
        )
        conn.commit()

    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("dashboard", section_id=section_id, task_id=task_id))


def _parse_criteria(form):
    """Return ([(name, weight)], None) or (None, error message)."""
    items = []
    for name, raw in zip(form.getlist("criteria[]"), form.getlist("weights[]")):
        name = " ".join(name.split())[:100]
        if not name:
            continue
        try:
            weight = int(raw)
        except (TypeError, ValueError):
            weight = 0
        if not 1 <= weight <= 100:
            return None, "Every criterion needs a weight between 1 and 100."
        items.append((name, weight))

    if len(items) > 8:
        return None, "A criteria set can have at most 8 criteria."
    if not items:
        return None, "Add at least one criterion."
    if sum(w for _, w in items) != 100:
        return None, "Weights must add up to exactly 100%."
    return items, None


def _criteria_set_is_locked(cursor, set_id):
    """True if any task using this criteria set already has ratings."""
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM ratings r
        JOIN tasks t ON t.id = r.task_id
        WHERE t.criteria_set_id = %s
        """,
        (set_id,),
    )
    return cursor.fetchone()[0] > 0


@teacher_bp.route("/criteria")
@role_required("teacher")
def criteria_library():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            "SELECT first_name, last_name FROM users WHERE id = %s",
            (session["user_id"],),
        )
        user_row = cursor.fetchone()
        name = (
            (user_row[0] or "Teacher", user_row[1] or "")
            if user_row
            else ("Teacher", "")
        )

        cursor.execute(
            "SELECT id, name FROM subjects WHERE owner_id = %s",
            (session["user_id"],),
        )
        subjects = cursor.fetchall()

        cursor.execute(
            """
            SELECT sections.id, sections.name, sections.join_code,
                   sections.subject_id, subjects.name
            FROM sections
            JOIN subjects ON subjects.id = sections.subject_id
            WHERE subjects.owner_id = %s
            """,
            (session["user_id"],),
        )
        sections = cursor.fetchall()

        cursor.execute(
            """
            SELECT cs.id, cs.name, COUNT(t.id)
            FROM criteria_sets cs
            LEFT JOIN tasks t ON t.criteria_set_id = cs.id
            WHERE cs.owner_id = %s
            GROUP BY cs.id, cs.name
            ORDER BY cs.id DESC
            """,
            (session["user_id"],),
        )
        criteria_sets = cursor.fetchall()

        criteria_data = []

        for set_id, set_name, task_count in criteria_sets:
            cursor.execute(
                """
                SELECT name, weight
                FROM criteria_items
                WHERE criteria_set_id = %s
                ORDER BY id
                """,
                (set_id,),
            )
            items = cursor.fetchall()

            criteria_data.append({
                "id": set_id,
                "name": set_name,
                "criteria_items": items,
                "task_count": task_count,
                "is_locked": _criteria_set_is_locked(cursor, set_id),
            })

    finally:
        cursor.close()
        conn.close()

    return render_template(
        "teacher/criteria_library.html",
        criteria_sets=criteria_data,
        default_rubric=DEFAULT_RUBRIC,
        active_page="criteria",
        name=name,
        account_role="teacher",
        subjects=subjects,
        sections=sections,
    )


@teacher_bp.route("/criteria/<int:set_id>/duplicate", methods=["POST"])
@role_required("teacher")
def duplicate_criteria_set(set_id):
    back = url_for("teacher.criteria_library")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id, name FROM criteria_sets WHERE id = %s AND owner_id = %s",
            (set_id, session["user_id"]),
        )
        row = cursor.fetchone()
        if row is None:
            flash("Criteria set not found.", "error")
            return redirect(back)

        _, src_name = row
        cursor.execute(
            "SELECT name, weight FROM criteria_items WHERE criteria_set_id = %s ORDER BY id",
            (set_id,),
        )
        items = cursor.fetchall()

        new_name = f"{src_name} (Copy)"[:100]
        cursor.execute(
            "INSERT INTO criteria_sets (owner_id, name) VALUES (%s, %s)",
            (session["user_id"], new_name),
        )
        new_set_id = cursor.lastrowid
        if items:
            cursor.executemany(
                "INSERT INTO criteria_items (criteria_set_id, name, weight) VALUES (%s, %s, %s)",
                [(new_set_id, name, weight) for name, weight in items],
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
    return redirect(back)


@teacher_bp.route("/criteria/duplicate-default", methods=["POST"])
@role_required("teacher")
def duplicate_default_rubric():
    back = url_for("teacher.criteria_library")
    default_items = [
        (item["name"], item["weight"])
        for item in DEFAULT_RUBRIC
    ]
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO criteria_sets (owner_id, name) VALUES (%s, %s)",
            (session["user_id"], "Default Rubric (Copy)"),
        )
        new_set_id = cursor.lastrowid
        cursor.executemany(
            "INSERT INTO criteria_items (criteria_set_id, name, weight) VALUES (%s, %s, %s)",
            [(new_set_id, name, weight) for name, weight in default_items],
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
    return redirect(back)


@teacher_bp.route("/create_criteria_set", methods=["POST"])
@role_required("teacher")
def create_criteria_set():
    set_name = " ".join(request.form.get("set_name", "").split())[:100]
    back = url_for("teacher.criteria_library")

    items, error = _parse_criteria(request.form)
    if not set_name:
        flash("Enter a name for the criteria set.", "error")
        return redirect(back)
    if error:
        flash(error, "error")
        return redirect(back)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO criteria_sets (owner_id, name) VALUES (%s, %s)",
            (session["user_id"], set_name),
        )
        set_id = cursor.lastrowid
        cursor.executemany(
            "INSERT INTO criteria_items (criteria_set_id, name, weight) "
            "VALUES (%s, %s, %s)",
            [(set_id, name, weight) for name, weight in items],
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
    return redirect(back)


@teacher_bp.route("/update_criteria_set", methods=["POST"])
@role_required("teacher")
def update_criteria_set():
    set_id = request.form.get("criteria_set_id", type=int)
    set_name = " ".join(request.form.get("set_name", "").split())[:100]
    back = url_for("teacher.criteria_library")

    items, error = _parse_criteria(request.form)
    if not set_id or not set_name:
        flash("Enter a name for the criteria set.", "error")
        return redirect(back)
    if error:
        flash(error, "error")
        return redirect(back)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id FROM criteria_sets WHERE id = %s AND owner_id = %s",
            (set_id, session["user_id"]),
        )
        if cursor.fetchone() is None:
            flash("Criteria set not found.", "error")
            return redirect(back)

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM ratings r
            JOIN tasks t ON t.id = r.task_id
            WHERE t.criteria_set_id = %s
            """,
            (set_id,),
        )
        if cursor.fetchone()[0] > 0:
            flash(
                "This criteria set has existing ratings and is locked. Duplicate it to make changes.", "warning")
            return redirect(back)

        cursor.execute(
            "UPDATE criteria_sets SET name = %s WHERE id = %s",
            (set_name, set_id),
        )
        cursor.execute(
            "DELETE FROM criteria_items WHERE criteria_set_id = %s",
            (set_id,),
        )
        cursor.executemany(
            "INSERT INTO criteria_items (criteria_set_id, name, weight) "
            "VALUES (%s, %s, %s)",
            [(set_id, name, weight) for name, weight in items],
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
    return redirect(back)


@teacher_bp.route("/delete_criteria_set", methods=["POST"])
@role_required("teacher")
def delete_criteria_set():
    set_id = request.form.get("criteria_set_id", type=int)
    back = url_for("teacher.criteria_library")

    if not set_id:
        return redirect(back)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id FROM criteria_sets WHERE id = %s AND owner_id = %s",
            (set_id, session["user_id"]),
        )
        if cursor.fetchone() is None:
            flash("Criteria set not found.", "error")
            return redirect(back)

        cursor.execute(
            "SELECT title FROM tasks WHERE criteria_set_id = %s ORDER BY id",
            (set_id,),
        )
        using_tasks = [row[0] for row in cursor.fetchall()]
        if using_tasks:
            names = ", ".join(using_tasks)
            flash(
                f"This set is used by task(s) ({names}) and can't be deleted.", "error")
            return redirect(back)

        cursor.execute(
            "DELETE FROM criteria_items WHERE criteria_set_id = %s",
            (set_id,),
        )
        cursor.execute(
            "DELETE FROM criteria_sets WHERE id = %s",
            (set_id,),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
    return redirect(back)


@teacher_bp.route("/create_group_set", methods=["POST"])
@role_required("teacher")
def create_group_set():
    section_id = request.form.get("section_id", type=int)
    set_name = (request.form.get("set_name") or "").strip()[:100]
    count = request.form.get("count", type=int)
    strategy = (request.form.get("strategy") or "").strip()

    if not section_id or not set_name or count is None or not 1 <= count <= 50:
        flash("Provide a valid group set name and group count (1 to 50).", "error")
        return redirect(url_for("dashboard", section_id=section_id, tab="groups"))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if get_role(cursor, section_id, session["user_id"]) != "teacher":
            flash(
                "You do not have permission to create group sets in this section.", "error")
            return redirect(url_for("dashboard"))

        cursor.execute(
            "INSERT INTO group_sets (section_id, name, is_saved) VALUES (%s, %s, 1)",
            (section_id, set_name),
        )
        set_id = cursor.lastrowid

        group_ids = []
        for i in range(1, count + 1):
            cursor.execute(
                "INSERT INTO groups_ (name, group_set_id) VALUES (%s, %s)",
                (f"Group {i}", set_id),
            )
            group_ids.append(cursor.lastrowid)

        if strategy in ("random", "alphabetical"):
            cursor.execute(
                """
                SELECT users.id
                FROM section_members sm
                JOIN users ON users.id = sm.user_id
                WHERE sm.section_id = %s AND sm.role = 'student'
                ORDER BY users.last_name, users.first_name
                """,
                (section_id,),
            )
            student_ids = [row[0] for row in cursor.fetchall()]

            if student_ids:
                if strategy == "random":
                    random.shuffle(student_ids)

                group_member_inserts = [
                    (group_ids[index % count], student_id)
                    for index, student_id in enumerate(student_ids)
                ]
                cursor.executemany(
                    "INSERT INTO group_members (group_id, user_id) VALUES (%s, %s)",
                    group_member_inserts,
                )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("dashboard", section_id=section_id, tab="groups"))


@teacher_bp.route("/save_group_members", methods=["POST"])
@role_required("teacher")
def save_group_members():
    group_id = request.form.get("group_id", type=int)
    user_ids = request.form.getlist("user_ids", type=int)

    if not group_id:
        return redirect(url_for("dashboard"))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        info = get_group_info(cursor, group_id)
        if info is None:
            flash("Group not found.", "error")
            return redirect(url_for("dashboard"))
        set_id, section_id = info

        if get_role(cursor, section_id, session["user_id"]) != "teacher":
            flash(
                "You do not have permission to update group members in this section.", "error")
            return redirect(url_for("dashboard"))

        cursor.execute(
            "SELECT user_id FROM section_members WHERE section_id = %s AND role = 'student'",
            (section_id,),
        )
        valid_students = {r[0] for r in cursor.fetchall()}
        desired_members = {uid for uid in user_ids if uid in valid_students}

        cursor.execute(
            """
            SELECT gm.user_id, gm.group_id
            FROM group_members gm
            JOIN groups_ g ON g.id = gm.group_id
            WHERE g.group_set_id = %s
            """,
            (set_id,),
        )
        old_group_by_user = {uid: gid for uid, gid in cursor.fetchall()}

        new_group_by_user = dict(old_group_by_user)
        for uid, gid in list(new_group_by_user.items()):
            if gid == group_id and uid not in desired_members:
                del new_group_by_user[uid]
        for uid in desired_members:
            new_group_by_user[uid] = group_id

        changed_users = {
            uid
            for uid in (set(old_group_by_user.keys()) | set(new_group_by_user.keys()))
            if old_group_by_user.get(uid) != new_group_by_user.get(uid)
        }

        if changed_users:
            cursor.execute(
                "DELETE FROM group_members WHERE group_id = %s", (group_id,))
            if desired_members:
                dm_fmt = ",".join(["%s"] * len(desired_members))
                cursor.execute(
                    f"""
                    DELETE FROM group_members
                    WHERE user_id IN ({dm_fmt})
                      AND group_id IN (SELECT id FROM groups_ WHERE group_set_id = %s)
                    """,
                    tuple(desired_members) + (set_id,),
                )
                cursor.executemany(
                    "INSERT INTO group_members (group_id, user_id) VALUES (%s, %s)",
                    [(group_id, uid) for uid in desired_members],
                )

            cursor.execute(
                "SELECT id FROM tasks WHERE group_set_id = %s", (set_id,))
            task_ids = [r[0] for r in cursor.fetchall()]
            if task_ids:
                t_fmt = ",".join(["%s"] * len(task_ids))
                u_fmt = ",".join(["%s"] * len(changed_users))
                u_tuple = tuple(changed_users)
                cursor.execute(
                    f"""
                    DELETE FROM ratings
                    WHERE task_id IN ({t_fmt})
                      AND (rater_id IN ({u_fmt}) OR ratee_id IN ({u_fmt}))
                    """,
                    tuple(task_ids) + u_tuple + u_tuple,
                )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("dashboard", section_id=section_id, tab="groups"))


@teacher_bp.route("/toggle_rating", methods=["POST"])
@role_required("teacher")
def toggle_rating():
    task_id = request.form.get("task_id", type=int)
    if not task_id:
        return redirect(url_for("dashboard"))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        task = get_task(cursor, task_id)
        if task is None:
            flash("Task not found.", "error")
            return redirect(url_for("dashboard"))
        section_id = task[0]

        if get_role(cursor, section_id, session["user_id"]) != "teacher":
            flash(
                "You do not have permission to modify ratings in this section.", "error")
            return redirect(url_for("dashboard"))

        cursor.execute(
            "UPDATE tasks SET rating_open = NOT rating_open WHERE id = %s",
            (task_id,),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("dashboard", section_id=section_id, task_id=task_id))


def _name_response(ok, message, status=200):
    """JSON for fetch() requests; flash + redirect for plain form posts."""
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(success=ok, **{("message" if ok else "error"): message}), status

    flash(message, "success" if ok else "error")
    return redirect(url_for("dashboard"))


@teacher_bp.route("/create_subject", methods=["POST"])
@role_required("teacher")
def create_subject():
    subject_name = " ".join(request.form.get("subject_name", "").split())[:100]
    if not subject_name:
        return _name_response(False, "Enter a subject name.", 400)

    duplicate = f'You already have a subject named "{subject_name}".'
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT 1 FROM subjects WHERE owner_id = %s AND LOWER(name) = LOWER(%s)",
            (session["user_id"], subject_name))
        if cursor.fetchone():
            return _name_response(False, duplicate, 409)

        cursor.execute(
            "INSERT INTO subjects (name, owner_id) VALUES (%s, %s)",
            (subject_name, session["user_id"]))
        conn.commit()
        return _name_response(True, "Subject created.")
    except mysql.connector.IntegrityError:
        conn.rollback()
        return _name_response(False, duplicate, 409)
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@teacher_bp.route("/create_section", methods=["POST"])
@role_required("teacher")
def create_section():
    section_name = " ".join(request.form.get("section_name", "").split())[:100]
    subject_id = request.form.get("subject_id", type=int)
    user_id = session["user_id"]

    if not section_name or not subject_id:
        return _name_response(False, "Enter a section name.", 400)

    duplicate = f'This subject already has a section named "{section_name}".'
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id FROM subjects WHERE id = %s AND owner_id = %s",
            (subject_id, user_id))
        if cursor.fetchone() is None:
            return _name_response(False, "Subject not found.", 404)

        cursor.execute(
            "SELECT 1 FROM sections WHERE subject_id = %s AND LOWER(name) = LOWER(%s)",
            (subject_id, section_name))
        if cursor.fetchone():
            return _name_response(False, duplicate, 409)

        chars = string.ascii_uppercase + string.digits
        section_id = None
        for _ in range(5):
            code = "".join(secrets.choice(chars) for _ in range(6))
            try:
                cursor.execute(
                    "INSERT INTO sections (name, subject_id, join_code) "
                    "VALUES (%s, %s, %s)",
                    (section_name, subject_id, code))
                section_id = cursor.lastrowid
                break
            except mysql.connector.IntegrityError as err:
                conn.rollback()
                if "uq_section_subject_name" in str(err):
                    return _name_response(False, duplicate, 409)
                if "join_code" in str(err).lower() or "uq_" in str(err).lower():
                    continue  # genuine join-code collision, retry
                # Unknown integrity error — surface it instead of hiding it
                app.logger.exception("create_section failed")
                return _name_response(
                    False, f"Could not create the section: {err}", 500
                )

        if section_id is None:
            return _name_response(
                False,
                "Could not generate a unique join code after several tries. Please try again.",
                500,
            )

        cursor.execute(
            "INSERT INTO section_members (section_id, user_id, role) "
            "VALUES (%s, %s, 'teacher')",
            (section_id, user_id))
        conn.commit()
        return _name_response(True, "Section created.")
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@teacher_bp.route("/rename_group", methods=["POST"])
@role_required("teacher")
def rename_group():
    user_id = session["user_id"]
    group_id = request.form.get("group_id", type=int)
    new_name = (request.form.get("group_name") or "").strip()[:100]

    conn = get_connection()
    cursor = conn.cursor()
    try:
        info = get_group_info(cursor, group_id)
        if info is None:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify(success=False, error="Group not found."), 404
            flash("Group not found.", "error")
            return redirect(url_for("dashboard"))

        section_id = info[1]
        if get_role(cursor, section_id, user_id) != "teacher":
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify(success=False, error="Only teachers can rename groups."), 403
            flash("You do not have permission to rename groups in this section.", "error")
            return redirect(url_for("dashboard", section_id=section_id, tab="groups"))

        if not new_name:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify(success=False, error="Group name cannot be empty."), 400
            flash("Group name cannot be empty.", "error")
            return redirect(url_for("dashboard", section_id=section_id, tab="groups"))

        cursor.execute(
            "UPDATE groups_ SET name = %s WHERE id = %s",
            (new_name, group_id),
        )
        conn.commit()

        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify(success=True, name=new_name)

        return redirect(url_for("dashboard", section_id=section_id, tab="groups"))
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@teacher_bp.route("/delete_task", methods=["POST"])
@role_required("teacher")
def delete_task():
    task_id = request.form.get("task_id", type=int)
    section_id = request.form.get("section_id", type=int)

    if not task_id or not section_id:
        return redirect(url_for("dashboard"))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if get_role(cursor, section_id, session["user_id"]) != "teacher":
            flash("You do not have permission to delete tasks in this section.", "error")
            return redirect(url_for("dashboard"))

        cursor.execute(
            "SELECT id FROM tasks WHERE id = %s AND section_id = %s",
            (task_id, section_id),
        )
        if cursor.fetchone():
            cursor.execute(
                "DELETE FROM ratings WHERE task_id = %s", (task_id,))
            cursor.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("dashboard", section_id=section_id, tab="tasks"))


@teacher_bp.route("/delete_group_set", methods=["POST"])
@role_required("teacher")
def delete_group_set():
    group_set_id = request.form.get("group_set_id", type=int)
    section_id = request.form.get("section_id", type=int)

    if not group_set_id or not section_id:
        return redirect(url_for("dashboard"))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if get_role(cursor, section_id, session["user_id"]) != "teacher":
            flash(
                "You do not have permission to delete group sets in this section.", "error")
            return redirect(url_for("dashboard"))

        cursor.execute(
            "SELECT id FROM group_sets WHERE id = %s AND section_id = %s",
            (group_set_id, section_id),
        )
        if cursor.fetchone():
            cursor.execute(
                "DELETE FROM ratings WHERE task_id IN (SELECT id FROM tasks WHERE group_set_id = %s)",
                (group_set_id,),
            )
            cursor.execute(
                "UPDATE tasks SET group_set_id = NULL WHERE group_set_id = %s",
                (group_set_id,),
            )
            cursor.execute(
                """
                DELETE gm FROM group_members gm
                JOIN groups_ g ON g.id = gm.group_id
                WHERE g.group_set_id = %s
                """,
                (group_set_id,),
            )
            cursor.execute(
                "DELETE FROM groups_ WHERE group_set_id = %s", (group_set_id,))
            cursor.execute(
                "DELETE FROM group_sets WHERE id = %s", (group_set_id,))
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("dashboard", section_id=section_id, tab="groups"))


@teacher_bp.route("/delete_section", methods=["POST"])
@role_required("teacher")
def delete_section():
    section_id = request.form.get("section_id", type=int)
    if not section_id:
        return redirect(url_for("dashboard"))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if get_role(cursor, section_id, session["user_id"]) != "teacher":
            flash("You do not have permission to delete this section.", "error")
            return redirect(url_for("dashboard"))

        _delete_section_cascade(cursor, section_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("dashboard"))


@teacher_bp.route("/delete_subject", methods=["POST"])
@role_required("teacher")
def delete_subject():
    subject_id = request.form.get("subject_id", type=int)
    user_id = session["user_id"]
    if not subject_id:
        return redirect(url_for("dashboard"))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id FROM subjects WHERE id = %s AND owner_id = %s",
            (subject_id, user_id),
        )
        if cursor.fetchone() is None:
            flash("Subject not found or you do not own it.", "error")
            return redirect(url_for("dashboard"))

        cursor.execute(
            "SELECT id FROM sections WHERE subject_id = %s", (subject_id,))
        for (sec_id,) in cursor.fetchall():
            _delete_section_cascade(cursor, sec_id)

        cursor.execute("DELETE FROM subjects WHERE id = %s", (subject_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("dashboard"))


@teacher_bp.route("/move_student_group", methods=["POST"])
@role_required("teacher")
def move_student_group():
    user_id = request.form.get("user_id", type=int)
    new_group_id = request.form.get("group_id", type=int)

    if not user_id or not new_group_id:
        return jsonify(success=False, error="Missing data."), 400

    conn = get_connection()
    cursor = conn.cursor()
    try:
        # 1. Verify group belongs to teacher's section
        info = get_group_info(cursor, new_group_id)
        if info is None:
            return jsonify(success=False, error="Group not found."), 404
        set_id, section_id = info

        if get_role(cursor, section_id, session["user_id"]) != "teacher":
            return jsonify(success=False, error="Unauthorized"), 403

        # 2. Remove student from current group in this set
        cursor.execute("""
            DELETE gm FROM group_members gm
            JOIN groups_ g ON g.id = gm.group_id
            WHERE gm.user_id = %s AND g.group_set_id = %s
        """, (user_id, set_id))

        # 3. Insert into new group
        cursor.execute(
            "INSERT INTO group_members (group_id, user_id) VALUES (%s, %s)",
            (new_group_id, user_id)
        )

        # 4. Clean up ratings (just like your existing save_group_members logic)
        cursor.execute(
            "SELECT id FROM tasks WHERE group_set_id = %s", (set_id,))
        task_ids = [r[0] for r in cursor.fetchall()]
        if task_ids:
            t_fmt = ",".join(["%s"] * len(task_ids))
            cursor.execute(
                f"DELETE FROM ratings WHERE task_id IN ({t_fmt}) AND (rater_id = %s OR ratee_id = %s)",
                tuple(task_ids) + (user_id, user_id)
            )

        conn.commit()
        return jsonify(success=True)
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
