import os
import re
import math
import sqlite3
from datetime import date, datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, g, flash, abort

app = Flask(__name__)
app.secret_key = "change-this-secret-key"   # needed for flash messages

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "db.sqlite")
PER_PAGE = 5

# ---------- Business rules ----------
ROOM_RATES = {            # price per night
    "Single": 1500,
    "Double": 2500,
    "Deluxe": 4000,
    "Suite": 6500,
}
MIN_DAYS, MAX_DAYS = 1, 30
MAX_ADVANCE_DAYS = 365    # bookings can be made up to 1 year ahead

# ---------- Validation patterns ----------
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,49}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^[6-9][0-9]{9}$")          # 10-digit Indian mobile number
DIGITS_RE = re.compile(r"^[0-9]+$")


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
    """Delete the old database if it exists, then create a fresh one with sample data."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guest_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT NOT NULL,
            room_type TEXT NOT NULL,
            check_in TEXT NOT NULL,
            days INTEGER NOT NULL CHECK (days BETWEEN 1 AND 30),
            total_cost INTEGER NOT NULL CHECK (total_cost >= 0)
        )
        """
    )

    today = date.today()
    sample = [
        ("Asha Patil",     "9876543210", "asha@example.com",   "Single", -40, 2),
        ("Rahul Kulkarni", "9123456780", "rahul@example.com",  "Double", -35, 3),
        ("Meera Joshi",    "9988776655", "meera@example.com",  "Deluxe", -30, 4),
        ("Vikram Shetty",  "9090909090", "vikram@example.com", "Suite",  -25, 2),
        ("Sneha Naik",     "8899001122", "sneha@example.com",  "Single", -18, 1),
        ("Arjun Desai",    "7788990011", "arjun@example.com",  "Double", -12, 5),
        ("Pooja Hegde",    "9812345678", "pooja@example.com",  "Deluxe", -6,  3),
        ("Kiran Rao",      "9700112233", "kiran@example.com",  "Suite",  -2,  7),
        ("Divya Kamat",    "9611223344", "divya@example.com",  "Double", 3,   2),
        ("Manoj Gokhale",  "9522334455", "manoj@example.com",  "Single", 10,  4),
        ("Neha Bhat",      "9433445566", "neha@example.com",   "Deluxe", 20,  6),
        ("Suresh Pawar",   "9344556677", "suresh@example.com", "Suite",  35,  3),
    ]
    rows = []
    for name, phone, email, room, offset, days in sample:
        check_in = (today + timedelta(days=offset)).isoformat()
        rows.append((name, phone, email, room, check_in, days, ROOM_RATES[room] * days))

    conn.executemany(
        """INSERT INTO bookings
           (guest_name, phone, email, room_type, check_in, days, total_cost)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()
    conn.close()


# ---------- Validation ----------
def validate_booking(form, existing_check_in=None):
    """Return (data, errors). `data` has cleaned values (+ total_cost when valid)."""
    data = {
        "guest_name": " ".join(form.get("guest_name", "").split()),
        "phone": re.sub(r"[\s\-]", "", form.get("phone", "")),
        "email": form.get("email", "").strip().lower(),
        "room_type": form.get("room_type", "").strip(),
        "check_in": form.get("check_in", "").strip(),
        "days": form.get("days", "").strip(),
    }
    errors = {}

    # Guest name
    if not data["guest_name"]:
        errors["guest_name"] = "Guest name is required."
    elif not NAME_RE.match(data["guest_name"]):
        errors["guest_name"] = "Name must be 2-50 characters: letters, spaces, . ' - only."

    # Phone
    if not data["phone"]:
        errors["phone"] = "Phone number is required."
    elif not PHONE_RE.match(data["phone"]):
        errors["phone"] = "Enter a valid 10-digit mobile number starting with 6, 7, 8 or 9."

    # Email
    if not data["email"]:
        errors["email"] = "Email is required."
    elif len(data["email"]) > 100:
        errors["email"] = "Email must be at most 100 characters."
    elif not EMAIL_RE.match(data["email"]):
        errors["email"] = "Enter a valid email address."

    # Room type
    if not data["room_type"]:
        errors["room_type"] = "Room type is required."
    elif data["room_type"] not in ROOM_RATES:
        errors["room_type"] = "Choose a room type from the list."

    # Check-in date
    check_in_date = None
    if not data["check_in"]:
        errors["check_in"] = "Check-in date is required."
    else:
        try:
            check_in_date = datetime.strptime(data["check_in"], "%Y-%m-%d").date()
        except ValueError:
            errors["check_in"] = "Enter a valid date."
    if check_in_date:
        today = date.today()
        # Past dates are only rejected when the date is new or has been changed
        if check_in_date < today and data["check_in"] != existing_check_in:
            errors["check_in"] = "Check-in date cannot be in the past."
        elif check_in_date > today + timedelta(days=MAX_ADVANCE_DAYS):
            errors["check_in"] = f"Bookings can be made at most {MAX_ADVANCE_DAYS} days ahead."

    # Number of days
    if not data["days"]:
        errors["days"] = "Number of days is required."
    elif not DIGITS_RE.match(data["days"]):
        errors["days"] = "Days must be a whole number."
    elif not (MIN_DAYS <= int(data["days"]) <= MAX_DAYS):
        errors["days"] = f"Days must be between {MIN_DAYS} and {MAX_DAYS}."

    # Automatic total cost = nightly rate x number of days
    if "room_type" not in errors and "days" not in errors:
        data["total_cost"] = ROOM_RATES[data["room_type"]] * int(data["days"])

    return data, errors


# ---------- Bookings page ----------
def render_index(q, room, page, edit_id=None,
                 add_data=None, add_errors=None, edit_data=None, edit_errors=None):
    db = get_db()

    q = q.strip()[:100]
    if room not in ROOM_RATES:
        room = ""
    page = max(page or 1, 1)

    where, params = [], []
    if q:
        where.append("(guest_name LIKE ? OR phone LIKE ? OR email LIKE ?)")
        params += [f"%{q}%"] * 3
    if room:
        where.append("room_type = ?")
        params.append(room)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    total = db.execute(f"SELECT COUNT(*) FROM bookings {where_sql}", params).fetchone()[0]
    total_pages = max(math.ceil(total / PER_PAGE), 1)
    page = min(page, total_pages)
    offset = (page - 1) * PER_PAGE

    bookings = db.execute(
        f"""SELECT *, date(check_in, '+' || days || ' days') AS check_out
            FROM bookings {where_sql}
            ORDER BY id DESC LIMIT ? OFFSET ?""",
        params + [PER_PAGE, offset],
    ).fetchall()

    status = 400 if (add_errors or edit_errors) else 200
    return render_template(
        "index.html",
        bookings=bookings,
        rates=ROOM_RATES,
        q=q, room=room, page=page,
        total_pages=total_pages, total=total,
        edit_id=edit_id,
        add_data=add_data or {}, add_errors=add_errors or {},
        edit_data=edit_data, edit_errors=edit_errors or {},
        today=date.today().isoformat(),
        max_days=MAX_DAYS,
    ), status


@app.route("/")
def index():
    return render_index(
        request.args.get("q", ""),
        request.args.get("room", ""),
        request.args.get("page", 1, type=int),
        edit_id=request.args.get("edit", type=int),
    )


@app.route("/add", methods=["POST"])
def add():
    data, errors = validate_booking(request.form)
    if errors:
        return render_index("", "", 1, add_data=data, add_errors=errors)

    db = get_db()
    db.execute(
        """INSERT INTO bookings
           (guest_name, phone, email, room_type, check_in, days, total_cost)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (data["guest_name"], data["phone"], data["email"], data["room_type"],
         data["check_in"], int(data["days"]), data["total_cost"]),
    )
    db.commit()
    flash(f"Booking added. Total cost: Rs. {data['total_cost']:,}", "success")
    return redirect(url_for("index"))


@app.route("/update/<int:booking_id>", methods=["POST"])
def update(booking_id):
    db = get_db()
    existing = db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if not existing:
        abort(404)

    q = request.form.get("q", "")
    room = request.form.get("room_filter", "")
    page = request.form.get("page", 1, type=int)

    data, errors = validate_booking(request.form, existing_check_in=existing["check_in"])
    if errors:
        return render_index(q, room, page, edit_id=booking_id,
                            edit_data=data, edit_errors=errors)

    db.execute(
        """UPDATE bookings
           SET guest_name = ?, phone = ?, email = ?, room_type = ?,
               check_in = ?, days = ?, total_cost = ?
           WHERE id = ?""",
        (data["guest_name"], data["phone"], data["email"], data["room_type"],
         data["check_in"], int(data["days"]), data["total_cost"], booking_id),
    )
    db.commit()
    flash(f"Booking updated. New total cost: Rs. {data['total_cost']:,}", "success")
    return redirect(url_for("index", q=q, room=room, page=page))


@app.route("/delete/<int:booking_id>", methods=["POST"])
def delete(booking_id):
    db = get_db()
    cur = db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
    db.commit()
    if cur.rowcount:
        flash("Booking deleted.", "warning")
    else:
        flash("Booking not found.", "danger")
    return redirect(url_for("index",
                            q=request.form.get("q", ""),
                            room=request.form.get("room_filter", ""),
                            page=request.form.get("page", 1, type=int)))


# ---------- Dashboard page ----------
@app.route("/dashboard")
def dashboard():
    db = get_db()

    row = db.execute(
        """
        SELECT COUNT(*) AS total,
               COALESCE(SUM(total_cost), 0) AS revenue,
               COALESCE(AVG(days), 0) AS avg_days,
               COALESCE(AVG(total_cost), 0) AS avg_cost
        FROM bookings
        """
    ).fetchone()
    summary = {
        "total": row["total"],
        "revenue": row["revenue"],
        "avg_days": round(row["avg_days"], 1),
        "avg_cost": round(row["avg_cost"]),
    }

    # Bookings and revenue per room type (all types always listed)
    by_room = {r["room_type"]: r for r in db.execute(
        """SELECT room_type, COUNT(*) AS cnt, SUM(total_cost) AS revenue
           FROM bookings GROUP BY room_type"""
    ).fetchall()}
    room_labels = list(ROOM_RATES.keys())
    room_counts = [by_room[r]["cnt"] if r in by_room else 0 for r in room_labels]
    room_revenue = [by_room[r]["revenue"] if r in by_room else 0 for r in room_labels]

    # Bookings per month (by check-in month)
    month_rows = db.execute(
        """SELECT substr(check_in, 1, 7) AS month, COUNT(*) AS cnt
           FROM bookings GROUP BY month ORDER BY month"""
    ).fetchall()
    month_labels = [r["month"] for r in month_rows]
    month_counts = [r["cnt"] for r in month_rows]

    # Length-of-stay buckets
    stay_labels = ["1 day", "2-3 days", "4-6 days", "7+ days"]
    stay_counts = [0, 0, 0, 0]
    for r in db.execute("SELECT days FROM bookings"):
        d = r[0]
        if d == 1:
            stay_counts[0] += 1
        elif d <= 3:
            stay_counts[1] += 1
        elif d <= 6:
            stay_counts[2] += 1
        else:
            stay_counts[3] += 1

    return render_template(
        "dashboard.html",
        summary=summary,
        room_labels=room_labels, room_counts=room_counts, room_revenue=room_revenue,
        month_labels=month_labels, month_counts=month_counts,
        stay_labels=stay_labels, stay_counts=stay_counts,
    )


if __name__ == "__main__":
    # In debug mode the reloader runs this file twice; only init once.
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
        init_db()
    app.run(debug=True)