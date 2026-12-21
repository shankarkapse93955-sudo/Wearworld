import os
import re
import secrets
import sqlite3
from contextlib import closing

from flask import Flask, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "db.sqlite")
ROLES = ["Manager", "Receptionist", "Housekeeping", "Chef", "Accountant"]

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Delete db.sqlite if it exists, then create a fresh one."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    with closing(get_db()) as conn, conn:
        conn.execute("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                phone TEXT NOT NULL,
                role TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


def validate(form, password, confirm):
    errors = []
    if len(form["full_name"]) < 3:
        errors.append("Enter a full name of at least 3 characters.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", form["email"]):
        errors.append("Enter a valid email address.")
    if not re.fullmatch(r"[0-9]{10}", form["phone"]):
        errors.append("Enter a 10-digit phone number.")
    if form["role"] not in ROLES:
        errors.append("Choose a role.")
    if len(password) < 8:
        errors.append("Use a password of at least 8 characters.")
    if password != confirm:
        errors.append("The passwords do not match.")
    return errors


@app.route("/", methods=["GET", "POST"])
def index():
    form = {"full_name": "", "email": "", "phone": "", "role": ""}

    if request.method == "POST":
        form = {key: request.form.get(key, "").strip() for key in form}
        form["email"] = form["email"].lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        errors = validate(form, password, confirm)
        if not errors:
            try:
                with closing(get_db()) as conn, conn:
                    conn.execute(
                        """INSERT INTO users
                           (full_name, email, phone, role, password_hash)
                           VALUES (?, ?, ?, ?, ?)""",
                        (form["full_name"], form["email"], form["phone"],
                         form["role"], generate_password_hash(password)),
                    )
                flash(f"{form['full_name']} has been registered.", "success")
                return redirect(url_for("index"))
            except sqlite3.IntegrityError:
                errors.append("That email address is already registered.")

        for error in errors:
            flash(error, "danger")

    with closing(get_db()) as conn:
        users = conn.execute(
            "SELECT full_name, email, phone, role FROM users ORDER BY id DESC"
        ).fetchall()

    return render_template("index.html", form=form, roles=ROLES, users=users)


if __name__ == "__main__":
    init_db()
    # The reloader is off so the database is not reset a second time
    app.run(debug=True, use_reloader=False)