import os
import re
import math
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, g, flash, abort

app = Flask(__name__)
app.secret_key = "change-this-secret-key"   # needed for flash messages

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "db.sqlite")
PER_PAGE = 5

# ---------- Validation rules ----------
DEPARTMENTS = ["HR", "IT", "Finance", "Sales", "Marketing", "Operations"]
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,49}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
MAX_SALARY = 10_000_000


# ---------- Database helpers ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Delete old database if it exists, then create a fresh one with sample data."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE employees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            department TEXT NOT NULL,
            salary INTEGER NOT NULL CHECK (salary >= 0)
        )
        """
    )
    sample = [
        ("Asha Patil", "asha@example.com", "HR", 45000),
        ("Rahul Kulkarni", "rahul@example.com", "IT", 70000),
        ("Meera Joshi", "meera@example.com", "Finance", 55000),
        ("Vikram Shetty", "vikram@example.com", "IT", 80000),
        ("Sneha Naik", "sneha@example.com", "HR", 42000),
        ("Arjun Desai", "arjun@example.com", "Sales", 50000),
        ("Pooja Hegde", "pooja@example.com", "Finance", 58000),
        ("Kiran Rao", "kiran@example.com", "Sales", 48000),
        ("Divya Kamat", "divya@example.com", "IT", 75000),
        ("Manoj Gokhale", "manoj@example.com", "HR", 46000),
        ("Neha Bhat", "neha@example.com", "Marketing", 52000),
        ("Suresh Pawar", "suresh@example.com", "Operations", 61000),
    ]
    conn.executemany(
        "INSERT INTO employees (name, email, department, salary) VALUES (?, ?, ?, ?)",
        sample,
    )
    conn.commit()
    conn.close()


# ---------- Validation ----------
def validate_employee(form, emp_id=None):
    """Return (data, errors). `data` holds cleaned values, `errors` maps field -> message."""
    data = {
        "name": " ".join(form.get("name", "").split()),   # trim + collapse spaces
        "email": form.get("email", "").strip().lower(),
        "department": form.get("department", "").strip(),
        "salary": form.get("salary", "").strip(),
    }
    errors = {}

    # Name
    if not data["name"]:
        errors["name"] = "Name is required."
    elif not NAME_RE.match(data["name"]):
        errors["name"] = "Name must be 2-50 characters: letters, spaces, . ' - only."

    # Email
    if not data["email"]:
        errors["email"] = "Email is required."
    elif len(data["email"]) > 100:
        errors["email"] = "Email must be at most 100 characters."
    elif not EMAIL_RE.match(data["email"]):
        errors["email"] = "Enter a valid email address."
    else:
        dup = get_db().execute(
            "SELECT id FROM employees WHERE email = ? AND id != ?",
            (data["email"], emp_id or 0),
        ).fetchone()
        if dup:
            errors["email"] = "This email is already used by another employee."

    # Department
    if not data["department"]:
        errors["department"] = "Department is required."
    elif data["department"] not in DEPARTMENTS:
        errors["department"] = "Choose a department from the list."

    # Salary
    if not data["salary"]:
        errors["salary"] = "Salary is required."
    elif not data["salary"].isdigit():
        errors["salary"] = "Salary must be a whole number (no decimals or negatives)."
    elif int(data["salary"]) > MAX_SALARY:
        errors["salary"] = f"Salary cannot exceed {MAX_SALARY:,}."

    return data, errors


# ---------- Employees page ----------
def render_index(q, dept, page, edit_id=None,
                 add_data=None, add_errors=None, edit_data=None, edit_errors=None):
    db = get_db()

    q = q.strip()[:100]
    if dept not in DEPARTMENTS:
        dept = ""
    page = max(page or 1, 1)

    where, params = [], []
    if q:
        where.append("(name LIKE ? OR email LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    if dept:
        where.append("department = ?")
        params.append(dept)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    total = db.execute(f"SELECT COUNT(*) FROM employees {where_sql}", params).fetchone()[0]
    total_pages = max(math.ceil(total / PER_PAGE), 1)
    page = min(page, total_pages)
    offset = (page - 1) * PER_PAGE

    employees = db.execute(
        f"SELECT * FROM employees {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [PER_PAGE, offset],
    ).fetchall()

    status = 400 if (add_errors or edit_errors) else 200
    return render_template(
        "index.html",
        employees=employees,
        departments=DEPARTMENTS,
        q=q, dept=dept, page=page,
        total_pages=total_pages, total=total,
        edit_id=edit_id,
        add_data=add_data or {}, add_errors=add_errors or {},
        edit_data=edit_data, edit_errors=edit_errors or {},
        max_salary=MAX_SALARY,
    ), status


@app.route("/")
def index():
    return render_index(
        request.args.get("q", ""),
        request.args.get("dept", ""),
        request.args.get("page", 1, type=int),
        edit_id=request.args.get("edit", type=int),
    )


@app.route("/add", methods=["POST"])
def add():
    data, errors = validate_employee(request.form)
    if errors:
        return render_index("", "", 1, add_data=data, add_errors=errors)

    try:
        db = get_db()
        db.execute(
            "INSERT INTO employees (name, email, department, salary) VALUES (?, ?, ?, ?)",
            (data["name"], data["email"], data["department"], int(data["salary"])),
        )
        db.commit()
    except sqlite3.IntegrityError:
        errors["email"] = "This email is already used by another employee."
        return render_index("", "", 1, add_data=data, add_errors=errors)

    flash("Employee added successfully.", "success")
    return redirect(url_for("index"))


@app.route("/update/<int:emp_id>", methods=["POST"])
def update(emp_id):
    db = get_db()
    if not db.execute("SELECT 1 FROM employees WHERE id = ?", (emp_id,)).fetchone():
        abort(404)

    q = request.form.get("q", "")
    dept = request.form.get("dept_filter", "")
    page = request.form.get("page", 1, type=int)

    data, errors = validate_employee(request.form, emp_id=emp_id)
    if not errors:
        try:
            db.execute(
                "UPDATE employees SET name = ?, email = ?, department = ?, salary = ? WHERE id = ?",
                (data["name"], data["email"], data["department"], int(data["salary"]), emp_id),
            )
            db.commit()
        except sqlite3.IntegrityError:
            errors["email"] = "This email is already used by another employee."

    if errors:
        return render_index(q, dept, page, edit_id=emp_id, edit_data=data, edit_errors=errors)

    flash("Employee updated successfully.", "success")
    return redirect(url_for("index", q=q, dept=dept, page=page))


@app.route("/delete/<int:emp_id>", methods=["POST"])
def delete(emp_id):
    db = get_db()
    cur = db.execute("DELETE FROM employees WHERE id = ?", (emp_id,))
    db.commit()
    if cur.rowcount:
        flash("Employee deleted.", "warning")
    else:
        flash("Employee not found.", "danger")
    return redirect(url_for("index",
                            q=request.form.get("q", ""),
                            dept=request.form.get("dept_filter", ""),
                            page=request.form.get("page", 1, type=int)))


# ---------- Dashboard page ----------
@app.route("/dashboard")
def dashboard():
    db = get_db()

    row = db.execute(
        """
        SELECT COUNT(*) AS total,
               COUNT(DISTINCT department) AS depts,
               COALESCE(AVG(salary), 0) AS avg_salary,
               COALESCE(SUM(salary), 0) AS payroll
        FROM employees
        """
    ).fetchone()
    summary = {
        "total": row["total"],
        "depts": row["depts"],
        "avg_salary": round(row["avg_salary"]),
        "payroll": row["payroll"],
    }

    dept_rows = db.execute(
        """
        SELECT department,
               COUNT(*) AS headcount,
               COALESCE(AVG(salary), 0) AS avg_salary
        FROM employees
        GROUP BY department
        ORDER BY department
        """
    ).fetchall()
    dept_labels = [r["department"] for r in dept_rows]
    dept_counts = [r["headcount"] for r in dept_rows]
    dept_avg_salary = [round(r["avg_salary"]) for r in dept_rows]

    salaries = [r[0] for r in db.execute("SELECT salary FROM employees")]
    range_labels = ["Below 40k", "40k - 50k", "50k - 60k", "60k - 70k", "70k and above"]
    range_counts = [0, 0, 0, 0, 0]
    for s in salaries:
        if s < 40000:
            range_counts[0] += 1
        elif s < 50000:
            range_counts[1] += 1
        elif s < 60000:
            range_counts[2] += 1
        elif s < 70000:
            range_counts[3] += 1
        else:
            range_counts[4] += 1

    return render_template(
        "dashboard.html",
        summary=summary,
        dept_labels=dept_labels,
        dept_counts=dept_counts,
        dept_avg_salary=dept_avg_salary,
        range_labels=range_labels,
        range_counts=range_counts,
    )


if __name__ == "__main__":
    # In debug mode the reloader runs this file twice; only init once.
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
        init_db()
    app.run(debug=True)