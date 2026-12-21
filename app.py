import os, secrets, sqlite3
from datetime import date, timedelta
from functools import wraps
from flask import Flask, g, render_template, request, redirect, url_for, session, flash, abort
from markupsafe import Markup
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "db.sqlite")
MANAGER_CODE = os.environ.get("MANAGER_CODE", "MGR-2026")
PER_PAGE = 5
EVENTS = """SELECT e.*, u.name AS guest,
 COALESCE((SELECT SUM(qty*price) FROM costs WHERE event_id=e.id),0) AS total
 FROM events e JOIN users u ON u.id=e.guest_id"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close(_):
    con = g.pop("db", None)
    if con: con.close()

def query(sql, args=(), one=False):
    rows = db().execute(sql, args).fetchall()
    return (rows[0] if rows else None) if one else rows

def run(sql, args=()):
    cur = db().execute(sql, args)
    db().commit()
    return cur

def init_db():
    if os.path.exists(DB): os.remove(DB)
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
      role TEXT NOT NULL, name TEXT NOT NULL, email TEXT, phone TEXT);
    CREATE TABLE events(id INTEGER PRIMARY KEY, guest_id INTEGER NOT NULL REFERENCES users(id),
      title TEXT NOT NULL, type TEXT, date TEXT, venue TEXT, guests INTEGER CHECK(guests>0),
      budget REAL DEFAULT 0 CHECK(budget>=0), status TEXT DEFAULT 'Pending');
    CREATE TABLE prices(id INTEGER PRIMARY KEY, item TEXT UNIQUE NOT NULL, price REAL NOT NULL CHECK(price>=0));
    CREATE TABLE costs(id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
      item TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty>0), price REAL NOT NULL CHECK(price>=0));
    """)
    for u, p, r, n in [("manager","manager123","manager","Event Manager"), ("guest","guest123","guest","Demo Guest")]:
        con.execute("INSERT INTO users(username,password,role,name) VALUES(?,?,?,?)",
                    (u, generate_password_hash(p), r, n))
    con.executemany("INSERT INTO prices(item,price) VALUES(?,?)",
                    [("Venue",50000),("Catering per plate",600),("Decoration",15000),("Photography",20000)])
    con.execute("INSERT INTO events(guest_id,title,type,date,venue,guests,budget,status) VALUES(2,?,?,?,?,?,?,?)",
                ("Annual Meet","Corporate",str(date.today()+timedelta(30)),"City Hall",100,150000,"Quoted"))
    con.executemany("INSERT INTO costs(event_id,item,qty,price) VALUES(1,?,?,?)",
                    [("Venue",1,50000),("Catering per plate",100,600)])
    con.commit()
    con.close()

def need(role=None):
    def deco(f):
        @wraps(f)
        def wrap(*a, **k):
            if "uid" not in session:
                return redirect(url_for("login", role=role or "guest"))
            if role and session["role"] != role: abort(403)
            return f(*a, **k)
        return wrap
    return deco

@app.before_request
def csrf_check():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400)

app.jinja_env.globals["csrf"] = lambda: Markup(f'<input type="hidden" name="csrf" value="{session["csrf"]}">')
app.jinja_env.filters["money"] = lambda v: f"{v:,.2f}"

@app.errorhandler(ValueError)
@app.errorhandler(sqlite3.IntegrityError)
def bad_input(_):
    flash("Invalid or duplicate input.")
    return redirect(request.referrer or url_for("index"))

def scope():
    if session["role"] == "manager": return "1=1", []
    return "e.guest_id=?", [session["uid"]]

def my_events():
    where, args = scope()
    return query(f"{EVENTS} WHERE {where} ORDER BY e.date", args)

def get_event(eid):
    where, args = scope()
    return query(f"{EVENTS} WHERE {where} AND e.id=?", args+[eid], True) or abort(404)

def paged():
    where, args = scope()
    s, st = request.args.get("q","").strip(), request.args.get("status","")
    if s:
        where += " AND (e.title LIKE ? OR e.venue LIKE ? OR u.name LIKE ?)"
        args += [f"%{s}%"]*3
    if st:
        where += " AND e.status=?"
        args.append(st)
    n = query(f"SELECT COUNT(*) FROM events e JOIN users u ON u.id=e.guest_id WHERE {where}", args, True)[0]
    pages = max(1, -(-n//PER_PAGE))
    page = min(max(request.args.get("page",1,type=int),1), pages)
    rows = query(f"{EVENTS} WHERE {where} ORDER BY e.date LIMIT ? OFFSET ?", args+[PER_PAGE,(page-1)*PER_PAGE])
    return dict(rows=rows, page=page, pages=pages, s=s, st=st)

@app.route("/")
def index(): return render_template("index.html")

@app.route("/about")
def about(): return render_template("about.html")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        f = request.form
        if f["role"] not in ("guest","manager") or (f["role"]=="manager" and f.get("code")!=MANAGER_CODE):
            flash("Invalid role or manager code.")
        else:
            run("INSERT INTO users(username,password,role,name,email,phone) VALUES(?,?,?,?,?,?)",
                (f["username"].strip(), generate_password_hash(f["password"]), f["role"],
                 f["name"], f["email"], f["phone"]))
            flash("Registered. Please log in.")
            return redirect(url_for("login", role=f["role"]))
    return render_template("manager_guest_registration.html")

@app.route("/login/<any(manager,guest):role>", methods=["GET","POST"])
def login(role):
    if request.method == "POST":
        u = query("SELECT * FROM users WHERE username=? AND role=?", (request.form["username"], role), True)
        if u and check_password_hash(u["password"], request.form["password"]):
            session.clear()
            session.update(uid=u["id"], role=u["role"], name=u["name"])
            return redirect(url_for("dashboard"))
        flash("Invalid credentials.")
    return render_template(f"{role}_login.html")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.route("/profile", methods=["GET","POST"])
@need()
def profile():
    if request.method == "POST":
        f = request.form
        run("UPDATE users SET name=?,email=?,phone=? WHERE id=?", (f["name"],f["email"],f["phone"],session["uid"]))
        if f["password"]:
            run("UPDATE users SET password=? WHERE id=?", (generate_password_hash(f["password"]),session["uid"]))
        session["name"] = f["name"]
        flash("Profile updated.")
    return render_template("profile.html", u=query("SELECT * FROM users WHERE id=?", (session["uid"],), True))

@app.route("/dashboard")
@need()
def dashboard():
    ev = my_events()
    status = {}
    for e in ev: status[e["status"]] = status.get(e["status"],0)+1
    where, args = scope()
    items = query(f"""SELECT c.item, SUM(c.qty*c.price) AS amt FROM costs c
        JOIN events e ON e.id=c.event_id WHERE {where} GROUP BY c.item""", args)
    return render_template("dashboard.html", ev=ev, status=status,
        titles=[e["title"] for e in ev], budgets=[e["budget"] for e in ev], totals=[e["total"] for e in ev],
        items=[i["item"] for i in items], amounts=[i["amt"] for i in items])

@app.route("/event/add", methods=["GET","POST"])
@app.route("/event/<int:eid>/edit", methods=["GET","POST"])
@need("guest")
def add_event(eid=None):
    e = get_event(eid) if eid else None
    if request.method == "POST":
        f = request.form
        vals = [f["title"], f["type"], str(date.fromisoformat(f["date"])), f["venue"], int(f["guests"])]
        if e:
            run("UPDATE events SET title=?,type=?,date=?,venue=?,guests=?,status='Pending' WHERE id=?", vals+[eid])
        else:
            run("INSERT INTO events(title,type,date,venue,guests,guest_id) VALUES(?,?,?,?,?,?)", vals+[session["uid"]])
        flash("Event saved.")
        return redirect(url_for("view_event"))
    return render_template("add_event.html", e=e)

@app.post("/event/<int:eid>/delete")
@need("guest")
def delete_event(eid):
    get_event(eid)
    run("DELETE FROM events WHERE id=?", (eid,))
    return redirect(url_for("view_event"))

@app.post("/event/<int:eid>/decide")
@need("guest")
def decide(eid):
    e, choice = get_event(eid), request.form["choice"]
    if (e["status"] != "Quoted" or choice not in ("Approved","Rejected")
            or float(request.form["total"]) != e["total"]):
        flash("The quote changed. Please review it again.")
    else:
        run("UPDATE events SET status=? WHERE id=?", (choice,eid))
        flash(f"Quote {choice.lower()}.")
    return redirect(url_for("view_event"))

@app.route("/events")
@need()
def view_event(): return render_template("view_event.html", **paged())

@app.route("/budget", methods=["GET","POST"])
@need("guest")
def add_budget():
    if request.method == "POST":
        eid = int(request.form["event_id"])
        get_event(eid)
        run("UPDATE events SET budget=? WHERE id=?", (float(request.form["budget"]),eid))
        flash("Budget saved.")
        return redirect(url_for("view_budgets"))
    return render_template("add_budget.html", ev=my_events())

@app.route("/budgets")
@need()
def view_budgets(): return render_template("view_budgets.html", **paged())

@app.route("/costs", methods=["GET","POST"])
@need("manager")
def cost_management():
    eid = request.values.get("event", type=int)
    if request.method == "POST":
        f = request.form
        a = f["action"]
        if a == "add_price":
            run("INSERT INTO prices(item,price) VALUES(?,?)", (f["item"],float(f["price"])))
        elif a == "update_price":
            run("UPDATE prices SET price=? WHERE id=?", (float(f["price"]),f["id"]))
        elif a == "delete_price":
            run("DELETE FROM prices WHERE id=?", (f["id"],))
        else:
            e = get_event(eid)
            if a == "add_cost":
                p = query("SELECT * FROM prices WHERE id=?", (f["price_id"],), True) or abort(404)
                run("INSERT INTO costs(event_id,item,qty,price) VALUES(?,?,?,?)",
                    (eid,p["item"],int(f["qty"]),p["price"]))
            elif a == "update_cost":
                run("UPDATE costs SET qty=?,price=? WHERE id=? AND event_id=?",
                    (int(f["qty"]),float(f["price"]),f["id"],eid))
            elif a == "delete_cost":
                run("DELETE FROM costs WHERE id=? AND event_id=?", (f["id"],eid))
            status = "Quoted" if a == "send_quote" and e["total"] > 0 else "Pending"
            run("UPDATE events SET status=? WHERE id=?", (status,eid))
        return redirect(url_for("cost_management", event=eid))
    return render_template("cost_management.html", ev=my_events(),
        e=get_event(eid) if eid else None, prices=query("SELECT * FROM prices"),
        costs=query("SELECT * FROM costs WHERE event_id=?", (eid,)))

@app.route("/chatbot", methods=["GET","POST"])
@need()
def chatbot():
    answer = []
    if request.method == "POST":
        ask = request.form["ask"]
        eid = request.form.get("event", type=int)
        if ask == "count":
            answer = [f"Total events: {len(my_events())}"]
        elif ask == "upcoming":
            up = [e for e in my_events() if e["date"] >= str(date.today())]
            answer = [f"{e['title']} on {e['date']} at {e['venue']}" for e in up[:5]]
        elif ask == "prices":
            answer = [f"{p['item']}: {p['price']:,.2f}" for p in query("SELECT * FROM prices")]
        elif not eid:
            answer = ["Please select an event."]
        else:
            e = get_event(eid)
            if ask == "status": answer = [f"{e['title']} is {e['status']}."]
            if ask == "budget": answer = [f"Budget {e['budget']:,.2f}, cost {e['total']:,.2f}, balance {e['budget']-e['total']:,.2f}"]
            if ask == "cost":
                answer = [f"{c['item']}: {c['qty']} × {c['price']:,.2f}" for c in query("SELECT * FROM costs WHERE event_id=?", (eid,))]
                answer.append(f"Total: {e['total']:,.2f}")
    return render_template("chatbot.html", ev=my_events(), answer=answer or ["No results yet."])

if __name__ == "__main__":
    init_db()
    app.run(debug=False)