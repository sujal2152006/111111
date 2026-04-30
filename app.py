import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash, g

app = Flask(__name__)
app.secret_key = "museum-secret-key"
DATABASE = "museum.db"

ROLE_CUSTOMER = "customer"
ROLE_EMPLOYEE = "employee"
ROLE_MANAGER = "manager"


def get_db():
    db = getattr(g, "_database", None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db


def query_db(query, args=(), one=False):
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv


def init_db():
    db = get_db()
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL,
        full_name TEXT
    );

    CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        museum_section TEXT NOT NULL,
        visit_date TEXT NOT NULL,
        tickets INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pending',
        employee_comment TEXT,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );
    """)
    db.commit()
    create_default_accounts()


def create_default_accounts():
    if not query_db("SELECT * FROM users WHERE username = ?", ["employee1"], one=True):
        db = get_db()
        db.execute(
            "INSERT INTO users (username, password, role, full_name) VALUES (?, ?, ?, ?)",
            ["employee1", "employee123", ROLE_EMPLOYEE, "Museum Staff"]
        )
        db.execute(
            "INSERT INTO users (username, password, role, full_name) VALUES (?, ?, ?, ?)",
            ["manager1", "manager123", ROLE_MANAGER, "Museum Manager"]
        )
        db.commit()


def get_current_user():
    if "user_id" not in session:
        return None
    return query_db("SELECT * FROM users WHERE id = ?", [session["user_id"]], one=True)


def login_required(role=None):
    def decorator(func):
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if user is None:
                return redirect(url_for("login"))
            if role and user["role"] != role:
                flash("Access denied.", "warning")
                return redirect(url_for("dashboard"))
            return func(*args, **kwargs)
        wrapper.__name__ = func.__name__
        return wrapper
    return decorator


@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()


@app.route("/")
def index():
    user = get_current_user()
    if user:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"].strip()
        user = query_db("SELECT * FROM users WHERE username = ? AND password = ?", [username, password], one=True)
        if user:
            session["user_id"] = user["id"]
            flash(f"Welcome, {user['full_name'] or user['username']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"].strip()
        full_name = request.form.get("full_name", "").strip()
        if not username or not password:
            flash("Please fill in all required fields.", "warning")
            return render_template("register.html")
        if query_db("SELECT * FROM users WHERE username = ?", [username], one=True):
            flash("Username already exists.", "warning")
            return render_template("register.html")
        db = get_db()
        db.execute(
            "INSERT INTO users (username, password, role, full_name) VALUES (?, ?, ?, ?)",
            [username, password, ROLE_CUSTOMER, full_name or username]
        )
        db.commit()
        flash("Registration successful. Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))
    if user["role"] == ROLE_CUSTOMER:
        return render_template("dashboard_customer.html", user=user)
    if user["role"] == ROLE_EMPLOYEE:
        bookings = query_db("SELECT b.id, b.visit_date, b.museum_section, b.tickets, b.status, b.employee_comment, u.username, u.full_name FROM bookings b JOIN users u ON b.user_id = u.id ORDER BY b.id DESC")
        return render_template("dashboard_employee.html", user=user, bookings=bookings)
    if user["role"] == ROLE_MANAGER:
        bookings = query_db("SELECT b.id, b.visit_date, b.museum_section, b.tickets, b.status, b.employee_comment, u.username, u.full_name FROM bookings b JOIN users u ON b.user_id = u.id ORDER BY b.id DESC")
        employees = query_db("SELECT id, username, full_name FROM users WHERE role = ?", [ROLE_EMPLOYEE])
        return render_template("dashboard_manager.html", user=user, bookings=bookings, employees=employees)
    return redirect(url_for("login"))


@app.route("/book", methods=["GET", "POST"])
@login_required(ROLE_CUSTOMER)
def book_ticket():
    user = get_current_user()
    if request.method == "POST":
        museum_section = request.form["museum_section"].strip()
        visit_date = request.form["visit_date"].strip()
        tickets = int(request.form["tickets"])
        if not museum_section or not visit_date or tickets <= 0:
            flash("Please fill in all ticket information.", "warning")
            return render_template("book_ticket.html", user=user)
        db = get_db()
        db.execute(
            "INSERT INTO bookings (user_id, museum_section, visit_date, tickets, status) VALUES (?, ?, ?, ?, ?)",
            [user["id"], museum_section, visit_date, tickets, "Pending"]
        )
        db.commit()
        flash("Your ticket booking has been submitted.", "success")
        return redirect(url_for("dashboard"))
    return render_template("book_ticket.html", user=user)


@app.route("/bookings")
def view_bookings():
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))
    if user["role"] == ROLE_CUSTOMER:
        bookings = query_db("SELECT * FROM bookings WHERE user_id = ? ORDER BY id DESC", [user["id"]])
        return render_template("view_bookings.html", user=user, bookings=bookings)
    if user["role"] in (ROLE_EMPLOYEE, ROLE_MANAGER):
        bookings = query_db("SELECT b.id, b.visit_date, b.museum_section, b.tickets, b.status, b.employee_comment, u.username, u.full_name FROM bookings b JOIN users u ON b.user_id = u.id ORDER BY b.id DESC")
        return render_template("view_bookings.html", user=user, bookings=bookings)
    return redirect(url_for("login"))


@app.route("/booking/<int:booking_id>/confirm", methods=["POST"])
@login_required(ROLE_EMPLOYEE)
def confirm_booking(booking_id):
    comment = request.form.get("employee_comment", "").strip()
    db = get_db()
    db.execute(
        "UPDATE bookings SET status = ?, employee_comment = ? WHERE id = ?",
        ["Confirmed", comment, booking_id]
    )
    db.commit()
    flash("Booking confirmed.", "success")
    return redirect(url_for("dashboard"))


@app.route("/contacts")
def contacts():
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))
    employees = query_db("SELECT username, full_name FROM users WHERE role = ?", [ROLE_EMPLOYEE])
    managers = query_db("SELECT username, full_name FROM users WHERE role = ?", [ROLE_MANAGER])
    return render_template("contacts.html", user=user, employees=employees, managers=managers)


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=True)
