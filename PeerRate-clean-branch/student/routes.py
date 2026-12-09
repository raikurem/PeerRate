from flask import (
    Blueprint, request, session, flash,
    redirect, url_for, jsonify
)

from connection import get_connection
from helpers import role_required, DEFAULT_RUBRIC
student_bp = Blueprint("student", __name__)


@student_bp.route("/join_section", methods=["POST"])
@role_required("student")
def join_section():

    code = request.form["join_code"].strip().upper()
    user_id = session["user_id"]

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM sections WHERE join_code = %s", (code,))
    section = cursor.fetchone()

    if section is None:
        flash("Invalid code", "error")
    else:
        cursor.execute(
            "SELECT 1 FROM section_members WHERE section_id = %s AND user_id = %s",
            (section[0], user_id))
        if cursor.fetchone() is not None:
            flash("You're already in that section", "error")
        else:
            cursor.execute(
                "INSERT INTO section_members (section_id, user_id, role) "
                "VALUES (%s, %s, 'student')",
                (section[0], user_id))
            conn.commit()
            flash("Joined!", "success")

    cursor.close()
    conn.close()
    return redirect(url_for("dashboard"))


@student_bp.route('/submit_rating', methods=['POST'])
@role_required("student")
def submit_rating():

    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    task_id = request.form.get('task_id', type=int)
    ratee_id = request.form.get('ratee_id', type=int)
    rater_id = session.get('user_id')
    comment = request.form.get('comment', '').strip()

    def fail(message, status, section_id=None):
        if is_ajax:
            return jsonify(success=False, error=message), status

        flash(message, "error")
        if section_id:
            return redirect(url_for(
                "dashboard", section_id=section_id, task_id=task_id
            ))
        return redirect(request.referrer or url_for("dashboard"))

    if not task_id or not ratee_id:
        return fail("Missing task or student information.", 400)

    if rater_id == ratee_id:
        return fail("You cannot rate yourself.", 403)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            SELECT section_id, rating_open, group_set_id, criteria_set_id
            FROM tasks
            WHERE id = %s
            """,
            (task_id,)
        )
        task_res = cursor.fetchone()

        if not task_res:
            return fail("Task not found.", 404)

        section_id, rating_open, group_set_id, criteria_set_id = task_res

        if not rating_open:
            return fail("Rating is closed for this task.", 403, section_id)

        cursor.execute("""
            SELECT g.id
            FROM groups_ g
            JOIN group_members gm_rater
                ON gm_rater.group_id = g.id AND gm_rater.user_id = %s
            JOIN group_members gm_ratee
                ON gm_ratee.group_id = g.id AND gm_ratee.user_id = %s
            WHERE g.group_set_id = %s
        """, (rater_id, ratee_id, group_set_id))

        group_res = cursor.fetchone()

        if not group_res:
            return fail(
                "You can only rate a student in your own group.",
                403,
                section_id
            )

        group_id = group_res[0]

        if criteria_set_id:
            cursor.execute(
                "SELECT id FROM criteria_items WHERE criteria_set_id = %s",
                (criteria_set_id,)
            )
            task_criteria = [int(row[0]) for row in cursor.fetchall()]
        else:
            task_criteria = [item['id'] for item in DEFAULT_RUBRIC]
        if not task_criteria:
            return fail("This task has no evaluation criteria.", 400, section_id)

        scores_to_save = []

        for criterion_id in task_criteria:
            score_str = request.form.get(f'score_{criterion_id}')

            if score_str is None or score_str.strip() == "":
                return fail(
                    "Please provide a score for every criterion.",
                    400,
                    section_id
                )

            try:
                score = int(score_str)
            except (ValueError, TypeError):
                return fail(
                    "Every score must be a number from 1 to 5.",
                    400,
                    section_id
                )

            if not 1 <= score <= 5:
                return fail(
                    "Scores must be between 1 and 5.",
                    400,
                    section_id
                )

            scores_to_save.append((criterion_id, score))

        for criterion_id, score in scores_to_save:
            cursor.execute("""
                INSERT INTO ratings
                    (task_id, rater_id, ratee_id, criterion_id, group_id, score, comment)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    score = VALUES(score),
                    comment = VALUES(comment)
            """, (
                task_id, rater_id, ratee_id,
                criterion_id, group_id, score, comment
            ))

        conn.commit()

        if is_ajax:
            return jsonify(success=True)

        return redirect(url_for(
            "dashboard", section_id=section_id, task_id=task_id
        ))

    except Exception:
        conn.rollback()

        if is_ajax:
            return jsonify(
                success=False,
                error="Unable to save your ratings. Please try again."
            ), 500

        flash("Unable to save your ratings. Please try again.", "error")
        return redirect(request.referrer or url_for("dashboard"))

    finally:
        cursor.close()
        conn.close()
