import os
import math
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, g

app = Flask(__name__)

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "db.sqlite")
PER_PAGE = 5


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
            email TEXT NOT NULL,
            department TEXT NOT NULL,
            salary INTEGER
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
        ("Neha Bhat", "neha@example.com", "Sales", 52000),
        ("Suresh Pawar", "suresh@example.com", "Finance", 61000),
    ]
    conn.executemany(
        "INSERT INTO employees (name, email, department, salary) VALUES (?, ?, ?, ?)",
        sample,
    )
    conn.commit()
    conn.close()


@app.route("/")
def index():
    db = get_db()

    q = request.args.get("q", "").strip()
    dept = request.args.get("dept", "").strip()
    page = max(request.args.get("page", 1, type=int), 1)
    edit_id = request.args.get("edit", type=int)

    # Build WHERE clause for search + filter
    where = []
    params = []
    if q:
        where.append("(name LIKE ? OR email LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    if dept:
        where.append("department = ?")
        params.append(dept)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    # Pagination
    total = db.execute(f"SELECT COUNT(*) FROM employees {where_sql}", params).fetchone()[0]
    total_pages = max(math.ceil(total / PER_PAGE), 1)
    page = min(page, total_pages)
    offset = (page - 1) * PER_PAGE

    employees = db.execute(
        f"SELECT * FROM employees {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [PER_PAGE, offset],
    ).fetchall()

    departments = [
        r[0] for r in db.execute("SELECT DISTINCT department FROM employees ORDER BY department")
    ]

    return render_template(
        "index.html",
        employees=employees,
        departments=departments,
        q=q,
        dept=dept,
        page=page,
        total_pages=total_pages,
        total=total,
        edit_id=edit_id,
    )


@app.route("/add", methods=["POST"])
def add():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    department = request.form.get("department", "").strip()
    salary = request.form.get("salary", type=int)

    if name and email and department:
        db = get_db()
        db.execute(
            "INSERT INTO employees (name, email, department, salary) VALUES (?, ?, ?, ?)",
            (name, email, department, salary),
        )
        db.commit()
    return redirect(url_for("index"))


@app.route("/update/<int:emp_id>", methods=["POST"])
def update(emp_id):
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    department = request.form.get("department", "").strip()
    salary = request.form.get("salary", type=int)

    if name and email and department:
        db = get_db()
        db.execute(
            "UPDATE employees SET name = ?, email = ?, department = ?, salary = ? WHERE id = ?",
            (name, email, department, salary, emp_id),
        )
        db.commit()
    # Keep the user's current search / filter / page after updating
    return redirect(url_for("index", q=request.form.get("q"),
                            dept=request.form.get("dept_filter"),
                            page=request.form.get("page")))


@app.route("/delete/<int:emp_id>", methods=["POST"])
def delete(emp_id):
    db = get_db()
    db.execute("DELETE FROM employees WHERE id = ?", (emp_id,))
    db.commit()
    return redirect(url_for("index", q=request.form.get("q"),
                            dept=request.form.get("dept_filter"),
                            page=request.form.get("page")))


if __name__ == "__main__":
    # In debug mode the reloader runs this file twice; only init once.
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
        init_db()
    app.run(debug=True)