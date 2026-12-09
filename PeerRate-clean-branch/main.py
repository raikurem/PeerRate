
from student.routes import student_bp
from teacher.routes import teacher_bp

from helpers import (
    get_task,
    get_group_info,
    get_role,
    account_role,
    role_required,
    DEFAULT_RUBRIC
)
import random
from datetime import date, timedelta
from functools import wraps

import secrets
import string
from os import getenv
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_wtf.csrf import CSRFProtect, CSRFError
from werkzeug.security import generate_password_hash, check_password_hash
import mysql.connector
from connection import get_connection
from dotenv import load_dotenv

app = Flask(__name__)
load_dotenv()
app.secret_key = getenv("SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("SECRET_KEY is not set. Add it to your .env file.")

app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
csrf = CSRFProtect(app)


@app.errorhandler(CSRFError)
def handle_csrf_error(e):
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(success=False, error="Session expired. Refresh the page."), 400
    flash("Your session expired. Please try again.", "error")
    return redirect(url_for("dashboard" if "user_id" in session else "login"))


def has_account_role(role):
    """Checks the role saved at login before allowing role-specific actions."""
    return session.get("account_role") == role


@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        conn = get_connection()

        email = request.form["email"]
        password = request.form["password"]

        cursor = conn.cursor()

        cursor.execute(
            "SELECT id, password_hash, role FROM users WHERE email = %s", (email,))
        row = cursor.fetchone()

        cursor.close()
        conn.close()
        if row and row[2] in ("teacher", "student") and check_password_hash(row[1], password):
            session["user_id"] = row[0]
            session["account_role"] = row[2]
            return redirect(url_for("dashboard"))
        else:
            return render_template("login.html", error="Invalid email or password")

    return render_template("login.html")


@app.route("/logout", methods=["GET"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        conn = get_connection()

        last_name = request.form["lname"]
        first_name = request.form["fname"]
        email = request.form["email"]
        password = request.form["password"]
        role = request.form.get("role", "").strip().lower()

        if role not in ("teacher", "student"):
            return render_template("signup.html", error="Please choose teacher or student")

        hashed_password = generate_password_hash(password)

        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO users (last_name, first_name, email, password_hash, role) "
                "VALUES (%s, %s, %s, %s, %s)",
                (last_name, first_name, email, hashed_password, role))
            conn.commit()
        except mysql.connector.IntegrityError:
            cursor.close()
            conn.close()
            return render_template("signup.html", error="Email taken")

        cursor.close()
        conn.close()
        flash("Account created", "success")
        return redirect(url_for("login"))

    return render_template("signup.html")


def get_student_deadlines(cursor, user_id):
    """Tasks due within 7 days for a student, with completion status."""
    today = date.today()
    cursor.execute(
        "SELECT t.id, t.title, t.due_date, t.rating_open, "
        "       sec.id, sec.name, sub.name, g.id, "
        "       (SELECT COUNT(*) FROM group_members m WHERE m.group_id = g.id) - 1 AS required, "
        "       (SELECT COUNT(DISTINCT r.ratee_id) FROM ratings r WHERE r.task_id = t.id AND r.rater_id = %s) AS completed "
        "FROM tasks t "
        "JOIN groups_ g ON g.group_set_id = t.group_set_id "
        "JOIN group_members gm ON gm.group_id = g.id AND gm.user_id = %s "
        "JOIN sections sec ON sec.id = t.section_id "
        "JOIN subjects sub ON sub.id = sec.subject_id "
        "WHERE (t.due_date IS NOT NULL AND t.due_date <= %s) "
        "   OR ((SELECT COUNT(DISTINCT r2.ratee_id) FROM ratings r2 WHERE r2.task_id = t.id AND r2.rater_id = %s) >= (SELECT COUNT(*) FROM group_members m2 WHERE m2.group_id = g.id) - 1) "
        "ORDER BY t.due_date ASC, t.id ASC",
        (user_id, user_id, today + timedelta(days=7), user_id))

    deadlines = []
    for task_id, title, due, rating_open, sec_id, sec_name, sub_name, group_id, required, completed in cursor.fetchall():
        if hasattr(due, "date"):
            due = due.date()

        is_done = (completed >= required) and (required > 0)

        if due is None:
            state, label = "upcoming", "No due date"
        else:
            days_left = (due - today).days
            if days_left < 0:
                if not rating_open:
                    continue
                state = "overdue"
                label = f"Overdue by {-days_left} day{'s' if days_left < -1 else ''}"
            elif days_left == 0:
                state, label = "soon", "Due today"
            elif days_left == 1:
                state, label = "soon", "Due tomorrow"
            else:
                state = "upcoming"
                label = f"Due in {days_left} days ({due.strftime('%a, %b %d')})"

        deadlines.append({
            "id": task_id, "title": title, "rating_open": rating_open,
            "section_id": sec_id, "section_name": sec_name,
            "subject_name": sub_name, "state": state, "label": label,
            "is_done": is_done
        })
    return deadlines


def get_teacher_deadlines(cursor, user_id):
    """Tasks due within 7 days, plus overdue tasks whose rating is still open."""
    today = date.today()
    cursor.execute(
        "SELECT t.id, t.title, t.due_date, t.rating_open, "
        "       sec.id, sec.name, sub.name "
        "FROM tasks t "
        "JOIN sections sec ON sec.id = t.section_id "
        "JOIN subjects sub ON sub.id = sec.subject_id "
        "WHERE sub.owner_id = %s AND t.due_date IS NOT NULL AND t.due_date <= %s "
        "ORDER BY t.due_date ASC, t.id ASC",
        (user_id, today + timedelta(days=7)))

    deadlines = []
    for task_id, title, due, rating_open, sec_id, sec_name, sub_name in cursor.fetchall():
        if hasattr(due, "date"):  # DATETIME column -> plain date
            due = due.date()
        days_left = (due - today).days

        if days_left < 0:
            if not rating_open:
                continue
            state = "overdue"
            label = f"Overdue by {-days_left} day{'s' if days_left < -1 else ''}"
        elif days_left == 0:
            state, label = "soon", "Due today"
        elif days_left == 1:
            state, label = "soon", "Due tomorrow"
        else:
            state = "upcoming"
            label = f"Due in {days_left} days ({due.strftime('%a, %b %d')})"

        deadlines.append({
            "id": task_id, "title": title, "rating_open": rating_open,
            "section_id": sec_id, "section_name": sec_name,
            "subject_name": sub_name, "state": state, "label": label,
        })
    return deadlines


@app.route("/dashboard")
@app.route("/dashboard/<int:section_id>")
@app.route("/dashboard/<int:section_id>/<int:task_id>")
def dashboard(section_id=None, task_id=None):
    if "user_id" not in session:
        return redirect(url_for("login"))
    user_id = session["user_id"]

    tab = request.args.get("tab", "tasks")
    if tab not in ("tasks", "groups", "people"):
        tab = "tasks"

    conn = get_connection()
    cursor = conn.cursor()

    account_type = account_role(cursor, user_id)
    cursor.execute(
        "SELECT first_name, last_name FROM users WHERE id = %s", (user_id,))
    name = cursor.fetchone()
    if name is None or account_type is None:
        cursor.close()
        conn.close()
        session.clear()
        return redirect(url_for("login"))

    subjects = []
    sections = []
    joined = []
    criteria_sets = []

    if account_type == "teacher":
        cursor.execute(
            "SELECT id, name FROM subjects WHERE owner_id = %s", (user_id,))
        subjects = cursor.fetchall()

        cursor.execute(
            "SELECT sections.id, sections.name, sections.join_code, sections.subject_id, subjects.name "
            "FROM sections JOIN subjects ON subjects.id = sections.subject_id "
            "WHERE subjects.owner_id = %s",
            (user_id,))
        sections = cursor.fetchall()

        cursor.execute(
            "SELECT id, name FROM criteria_sets WHERE owner_id = %s ORDER BY id DESC",
            (user_id,)
        )
        criteria_rows = cursor.fetchall()

        criteria_sets = [
            {"id": row[0], "name": row[1]}
            for row in criteria_rows
        ]
    else:
        cursor.execute(
            "SELECT sections.name, subjects.name, sections.id FROM section_members "
            "JOIN sections ON sections.id = section_members.section_id "
            "JOIN subjects ON subjects.id = sections.subject_id "
            "WHERE section_members.user_id = %s AND section_members.role = 'student'",
            (user_id,))
        joined = cursor.fetchall()

    # Check if the user owns any subjects OR sections in a single query
    cursor.execute(
        "SELECT (SELECT COUNT(*) FROM subjects WHERE owner_id = %s), "
        "(SELECT COUNT(*) FROM sections WHERE subject_id IN (SELECT id FROM subjects WHERE owner_id = %s))",
        (user_id, user_id)
    )
    res = cursor.fetchone()
    has_subjects = res[0] > 0
    has_sections = res[1] > 0

    has_teaching = has_subjects or has_sections
    has_enrolled = len(joined) > 0

    mode = "teaching" if account_type == "teacher" else "enrolled"

    role = section_name = my_group = task = teacher_name = None

    section_join_code = None
    tasks, students, group_sets, task_criteria, mates, averages, teacher_comments = [
    ], [], [], [], [], [], []
    my_ratings = {}
    my_comments = {}
    rated_ratees = set()
    rated_ids = set()
    my_tasks, pending = [], []
    pending_ratings = []
    today = date.today()

    if section_id is None:
        if mode == "enrolled":
            cursor.execute(
                "SELECT t.id, t.title, t.due_date, t.rating_open, "
                "       sec.id, sec.name, sub.name, g.name, "
                "       (SELECT COUNT(*) FROM group_members m WHERE m.group_id = g.id), "
                "       (SELECT COUNT(DISTINCT r.ratee_id) FROM ratings r "
                "        WHERE r.task_id = t.id AND r.rater_id = %s) "
                "FROM tasks t "
                "JOIN groups_ g ON g.group_set_id = t.group_set_id "
                "JOIN group_members gm ON gm.group_id = g.id AND gm.user_id = %s "
                "JOIN sections sec ON sec.id = t.section_id "
                "JOIN subjects sub ON sub.id = sec.subject_id "
                "ORDER BY t.id DESC",
                (user_id, user_id))
            my_tasks = cursor.fetchall()

            pending = []

            for r in my_tasks:
                required = r[8] - 1
                completed = r[9]

                if not r[3]:
                    continue

                due = r[2]
                if hasattr(due, "date"):
                    due = due.date()

                days_left = (due - today).days if due else None

                if days_left is None:
                    due_label = None
                    due_state = None
                elif days_left < 0:
                    due_label = "Overdue"
                    due_state = "overdue"
                elif days_left == 0:
                    due_label = "Due today"
                    due_state = "accent"
                elif days_left == 1:
                    due_label = "Due tomorrow"
                    due_state = "accent"
                else:
                    due_label = f"Due in {days_left} days"
                    due_state = "neutral"

                pending.append({
                    "id": r[0],
                    "title": r[1],
                    "due_label": due_label,
                    "due_state": due_state,
                    "group_name": r[7],
                    "subject_name": r[6],
                    "section_id": r[4],
                    "completed": completed,
                    "required": required,
                    "due_date": due,
                    "action_label": (
                        "Rate" if completed == 0
                        else "Rate" if completed >= required
                        else "Continue"
                    ),


                })
            # Remove tasks from pending if they are fully rated
            pending = [
                p for p in pending if p["completed"] < p["required"]]

            pending.sort(
                key=lambda item: (
                    item["due_date"] is None,
                    item["due_date"] or date.max,
                    item["id"]
                )
            )
        else:
            my_tasks = []
            pending = []

            cursor.execute("""
                SELECT
                    t.id,
                    t.title,
                    t.due_date,
                    t.section_id,
                    g.id,
                    gm.user_id,
                    COUNT(DISTINCT gm2.user_id) - 1 AS expected,
                    COUNT(DISTINCT r.ratee_id) AS submitted
                FROM tasks t
                JOIN groups_ g ON g.group_set_id = t.group_set_id
                JOIN group_members gm ON gm.group_id = g.id
                JOIN group_members gm2 ON gm2.group_id = g.id
                LEFT JOIN ratings r
                    ON r.task_id = t.id
                    AND r.group_id = g.id
                    AND r.rater_id = gm.user_id
                JOIN sections sec ON sec.id = t.section_id
                JOIN subjects sub ON sub.id = sec.subject_id
                WHERE sub.owner_id = %s
                AND t.rating_open = 1
                GROUP BY t.id, t.title, t.due_date, t.section_id, g.id, gm.user_id
                ORDER BY t.due_date ASC
            """, (user_id,))

            pending_rows = cursor.fetchall()
            pending_by_task = {}

            for row in pending_rows:
                pending_task_id, title, due_date, pending_section_id, group_id, student_id, expected, submitted = row

                if pending_task_id not in pending_by_task:
                    pending_by_task[pending_task_id] = {
                        "id": pending_task_id,
                        "title": title,
                        "due_date": due_date,
                        "pending_students": 0,
                        "total_students": 0,
                        "section_id": pending_section_id
                    }

                if expected > 0:
                    pending_by_task[pending_task_id]["total_students"] += 1

                    if submitted < expected:
                        pending_by_task[pending_task_id]["pending_students"] += 1

            pending_ratings = [
                r for r in pending_by_task.values()
                if r["pending_students"] > 0
            ]
    else:
        role = get_role(cursor, section_id, user_id)
        if role is None or role != account_type:
            cursor.close()
            conn.close()
            return redirect(url_for("dashboard"))

        cursor.execute(
            "SELECT sections.name, subjects.name, sections.join_code FROM sections "
            "JOIN subjects ON subjects.id = sections.subject_id "
            "WHERE sections.id = %s", (section_id,))
        sec_row = cursor.fetchone()
        section_name = f"{sec_row[1]} - {sec_row[0]}" if role == 'student' else sec_row[0]
        section_join_code = sec_row[2]

        cursor.execute(
            "SELECT users.first_name, users.last_name FROM sections "
            "JOIN subjects ON subjects.id = sections.subject_id "
            "JOIN users ON users.id = subjects.owner_id "
            "WHERE sections.id = %s", (section_id,))
        teacher_row = cursor.fetchone()
        teacher_name = f"{teacher_row[0]} {teacher_row[1]}" if teacher_row else "Instructor"

        cursor.execute(
            "SELECT t.id, t.title, t.due_date, t.rating_open, gs.name, t.criteria_set_id "
            "FROM tasks t LEFT JOIN group_sets gs ON gs.id = t.group_set_id "
            "WHERE t.section_id = %s ORDER BY t.id DESC", (section_id,))
        tasks = cursor.fetchall()

        cursor.execute(
            "SELECT users.id, users.first_name, users.last_name "
            "FROM section_members sm JOIN users ON users.id = sm.user_id "
            "WHERE sm.section_id = %s AND sm.role = 'student' "
            "ORDER BY users.last_name, users.first_name", (section_id,))
        students = cursor.fetchall()
        student_names = {s[0]: f"{s[1]} {s[2]}" for s in students}

        cursor.execute(
            "SELECT id, name FROM group_sets WHERE section_id = %s AND is_saved = 1 "
            "ORDER BY id DESC", (section_id,))
        set_rows = cursor.fetchall()
        cursor.execute(
            "SELECT g.id, g.name, g.group_set_id FROM groups_ g "
            "JOIN group_sets s ON s.id = g.group_set_id "
            "WHERE s.section_id = %s ORDER BY g.id", (section_id,))
        group_rows = cursor.fetchall()

        cursor.execute(
            "SELECT gm.group_id, gm.user_id FROM group_members gm "
            "JOIN groups_ g ON g.id = gm.group_id "
            "JOIN group_sets s ON s.id = g.group_set_id "
            "WHERE s.section_id = %s", (section_id,))
        member_rows = cursor.fetchall()

        members_by_group = {}
        for gid, uid in member_rows:
            members_by_group.setdefault(gid, []).append(uid)

        for sid, sname in set_rows:
            cards = []
            for g in group_rows:
                if g[2] == sid:
                    ids = members_by_group.get(g[0], [])
                    cards.append({
                        "id": g[0],
                        "name": g[1],
                        "member_ids": ids,
                        "member_data": [{"id": i, "name": student_names.get(i, "?")} for i in ids],
                    })
            group_sets.append({"id": sid, "name": sname, "groups": cards})

        if task_id is not None:
            cursor.execute(
                "SELECT t.id, t.title, t.due_date, t.rating_open, "
                "       t.group_set_id, gs.name, t.criteria_set_id, cs.name "
                "FROM tasks t "
                "LEFT JOIN group_sets gs ON gs.id = t.group_set_id "
                "LEFT JOIN criteria_sets cs ON cs.id = t.criteria_set_id "
                "WHERE t.id = %s AND t.section_id = %s", (task_id, section_id))
            task = cursor.fetchone()
            if task is None:
                cursor.close()
                conn.close()
                return redirect(url_for("dashboard", section_id=section_id))

            criteria_set_id = task[6]
            if criteria_set_id:
                cursor.execute(
                    "SELECT id, name, weight FROM criteria_items WHERE criteria_set_id = %s", (criteria_set_id,))
                task_criteria = [{'id': int(r[0]), 'name': r[1], 'weight': r[2]}
                                 for r in cursor.fetchall()]
            else:
                task_criteria = [
                    {'id': item['id'], 'name': item['name'],
                        'weight': item['weight']}
                    for item in DEFAULT_RUBRIC
                ]

            for s in group_sets:
                if s["id"] == task[4]:
                    for g in s["groups"]:
                        if user_id in g["member_ids"]:
                            my_group = g

            if my_group:
                mates = [(uid, student_names.get(uid, "?"))
                         for uid in my_group["member_ids"] if uid != user_id]

            if role == "student":
                cursor.execute(
                    "SELECT ratee_id, criterion_id, score, comment FROM ratings "
                    "WHERE rater_id = %s AND task_id = %s", (user_id, task_id))
                rating_rows = cursor.fetchall()
                my_ratings = {}
                my_comments = {}
                rated_ids = set()
                for r in rating_rows:
                    rated_ids.add(int(r[0]))
                    rated_ids.add(str(r[0]))
                    ratee_int = int(r[0])
                    ratee_str = str(r[0])
                    crit_int = int(r[1])
                    crit_str = str(r[1])
                    score = r[2]
                    comment = r[3]

                    # Map legacy negative criteria IDs (-1 to -5) to positive IDs (990001 to 990005)
                    normalized_crits = [crit_int, crit_str]
                    if -5 <= crit_int <= -1:
                        mapped = crit_int + 990002
                        normalized_crits.extend([mapped, str(mapped)])

                    for r_key in [ratee_int, ratee_str]:
                        if r_key not in my_ratings:
                            my_ratings[r_key] = {}
                        for c_key in normalized_crits:
                            my_ratings[r_key][c_key] = score
                            try:
                                my_ratings[r_key][int(c_key)] = score
                                my_ratings[r_key][str(c_key)] = score
                            except ValueError:
                                pass

                    my_ratings[(ratee_int, crit_int)] = score
                    my_ratings[(ratee_str, crit_str)] = score

                    if comment:
                        my_comments[ratee_int] = comment
                        my_comments[ratee_str] = comment

            if role == "teacher":
                gs_id = task[4]
                teacher_results = []
                if gs_id:
                    cursor.execute(
                        "SELECT id, name FROM groups_ WHERE group_set_id = %s ORDER BY name",
                        (gs_id,))
                    groups_list = cursor.fetchall()

                    for g_id, g_name in groups_list:
                        cursor.execute("""
                            SELECT u.id, u.first_name, u.last_name 
                            FROM group_members gm 
                            JOIN users u ON u.id = gm.user_id 
                            WHERE gm.group_id = %s 
                            ORDER BY u.last_name, u.first_name
                        """, (g_id,))
                        members = cursor.fetchall()
                        group_member_count = len(members)
                        expected_raters = max(0, group_member_count - 1)

                        member_results = []
                        for m_id, m_fname, m_lname in members:
                            cursor.execute("""
                                SELECT AVG(score), COUNT(DISTINCT rater_id) 
                                FROM ratings 
                                WHERE task_id = %s AND ratee_id = %s AND group_id = %s
                            """, (task_id, m_id, g_id))
                            res_rating = cursor.fetchone()
                            avg_score = res_rating[0] if res_rating and res_rating[0] is not None else 0.0
                            ratings_count = res_rating[1] if res_rating else 0

                            is_pending = ratings_count < expected_raters
                            member_results.append({
                                'name': f"{m_fname} {m_lname}",
                                'avg_score': avg_score,
                                'ratings_count': ratings_count,
                                'expected_raters': expected_raters,
                                'is_pending': is_pending
                            })

                        teacher_results.append({
                            'group_name': g_name,
                            'members': member_results
                        })
                averages = teacher_results

                cursor.execute(
                    "SELECT DISTINCT ratee.first_name, ratee.last_name, rater.first_name, rater.last_name, "
                    "ratings.comment "
                    "FROM ratings "
                    "JOIN users ratee ON ratee.id = ratings.ratee_id "
                    "JOIN users rater ON rater.id = ratings.rater_id "
                    "WHERE ratings.task_id = %s AND ratings.comment IS NOT NULL AND ratings.comment != ''",
                    (task_id,))
                teacher_comments = cursor.fetchall()
            else:
                teacher_comments = []
    deadlines = []
    if account_type == "teacher" and section_id is None:
        deadlines = get_teacher_deadlines(cursor, user_id)

    student_deadlines = []
    if account_type == "student" and section_id is None:
        student_deadlines = get_student_deadlines(cursor, user_id)

    cursor.close()
    conn.close()

    return render_template("teacher/dashboard.html" if account_type == "teacher" else "student/dashboard.html",
                           name=name, user_id=user_id, tab=tab, mode=mode,
                           account_role=account_type,
                           has_teaching=has_teaching, has_enrolled=has_enrolled,
                           subjects=subjects, sections=sections, joined=joined,
                           section_id=section_id, section_name=section_name,
                           teacher_name=teacher_name, role=role, tasks=tasks, task=task,
                           students=students, group_sets=group_sets,
                           criteria_sets=criteria_sets,
                           task_criteria=task_criteria,
                           my_group=my_group, mates=mates,
                           my_ratings=my_ratings, my_comments=my_comments,
                           rated_ids=rated_ids,
                           averages=averages if account_type == "teacher" else [], teacher_comments=teacher_comments if account_type == "teacher" else [],
                           my_tasks=my_tasks, pending=pending,
                           pending_ratings=pending_ratings,
                           active_page="section" if section_id is not None else "dashboard", deadlines=deadlines, today=today,
                           section_join_code=section_join_code, student_deadlines=student_deadlines,)


@app.route("/classes")
@role_required("teacher")
def classes():
    user_id = session["user_id"]

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT first_name, last_name FROM users WHERE id = %s",
        (user_id,)
    )
    name = cursor.fetchone()

    cursor.execute(
        "SELECT id, name FROM subjects WHERE owner_id = %s",
        (user_id,)
    )
    subjects = cursor.fetchall()

    cursor.execute("""
        SELECT sections.id, sections.name, sections.join_code,
               sections.subject_id, subjects.name
        FROM sections
        JOIN subjects ON subjects.id = sections.subject_id
        WHERE subjects.owner_id = %s
    """, (user_id,))
    sections = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        "teacher/classes.html",
        name=name,
        user_id=user_id,
        account_role="teacher",
        active_page="classes",
        subjects=subjects,
        sections=sections

    )


# Register blueprints.
app.register_blueprint(teacher_bp)
app.register_blueprint(student_bp)

if __name__ == "__main__":
    port = int(getenv("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
