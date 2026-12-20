import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, g

app = Flask(__name__)

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "db.sqlite")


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
    """Delete old database if it exists, then create a fresh one."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE students (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL)"
    )
    conn.commit()
    conn.close()


@app.route("/")
def index():
    students = get_db().execute("SELECT * FROM students ORDER BY id DESC").fetchall()
    edit_id = request.args.get("edit", type=int)  # which row is being edited
    return render_template("index.html", students=students, edit_id=edit_id)


@app.route("/add", methods=["POST"])
def add():
    name = request.form.get("name", "").strip()
    if name:
        db = get_db()
        db.execute("INSERT INTO students (name) VALUES (?)", (name,))
        db.commit()
    return redirect(url_for("index"))


@app.route("/update/<int:student_id>", methods=["POST"])
def update(student_id):
    name = request.form.get("name", "").strip()
    if name:
        db = get_db()
        db.execute("UPDATE students SET name = ? WHERE id = ?", (name, student_id))
        db.commit()
    return redirect(url_for("index"))


@app.route("/delete/<int:student_id>", methods=["POST"])
def delete(student_id):
    db = get_db()
    db.execute("DELETE FROM students WHERE id = ?", (student_id,))
    db.commit()
    return redirect(url_for("index"))


if __name__ == "__main__":
    # In debug mode the reloader runs this file twice; only init once.
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
        init_db()
    app.run(debug=True)