from flask import Flask, render_template, request, redirect, url_for, flash, session, Response
from database import Database
from datetime import datetime, date
import calendar, csv, io, os, base64
from functools import wraps

app = Flask(__name__)
app.secret_key = "expense_tracker_secret_key_123"
db = Database()

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

def current_user():
    if "user_id" in session:
        return db.get_user_by_id(session["user_id"])
    return None

# ── Auth ──────────────────────────────────────
@app.route("/login", methods=["GET","POST"])
@app.route("/signin", methods=["GET","POST"])
def login():
    if "user_id" in session: return redirect(url_for("index"))
    if request.method == "POST":
        user = db.verify_password(request.form.get("username","").strip(), request.form.get("password",""))
        if user:
            session.update({"user_id": user["id"], "username": user["username"], "name": user["name"]})
            flash(f"Welcome back, {user['name']}! 👋", "success")
            return redirect(url_for("index"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")

@app.route("/register", methods=["GET","POST"])
def register():
    if "user_id" in session: return redirect(url_for("index"))
    if request.method == "POST":
        name = request.form.get("name","").strip()
        username = request.form.get("username","").strip()
        password = request.form.get("password","")
        if not all([name, username, password]):
            flash("All fields are required.", "error")
            return redirect(url_for("register"))
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return redirect(url_for("register"))
        if db.create_user(name, username, password):
            flash("Account created! Please log in.", "success")
            return redirect(url_for("login"))
        flash("Username already taken.", "error")
    return render_template("register.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ── Dashboard ─────────────────────────────────
@app.route("/")
@login_required
def index():
    uid = session["user_id"]
    now = date.today()
    expenses      = db.get_expenses(uid)
    monthly_total = db.get_monthly_total(uid, now.month, now.year)
    by_category   = db.get_monthly_by_category(uid, now.month, now.year)
    trend         = db.get_monthly_trend(uid, now.year)
    budgets       = db.get_budgets(uid)
    trend_labels  = [calendar.month_abbr[m] for m in range(1,13)]
    trend_data    = [round(trend.get(m,0),2) for m in range(1,13)]
    # Red bars for months > average
    avg = sum(trend_data)/12 if any(trend_data) else 0
    trend_colors  = ["#FF4757" if v > avg and v > 0 else "#6C63FF" for v in trend_data]
    cat_labels = list(by_category.keys())
    cat_data   = [round(v,2) for v in by_category.values()]
    warnings = []
    for cat, limit in budgets.items():
        spent = by_category.get(cat, 0)
        if limit > 0 and spent >= limit * 0.8:
            warnings.append({"category": cat, "spent": spent, "limit": limit, "pct": round(spent/limit*100)})
    today_total = sum(r["amount"] for r in expenses if r["date"] == now.strftime("%Y-%m-%d"))
    return render_template("index.html",
        user=current_user(), expenses=expenses[:8],
        monthly_total=monthly_total, by_category=by_category,
        trend_labels=trend_labels, trend_data=trend_data, trend_colors=trend_colors,
        cat_labels=cat_labels, cat_data=cat_data,
        warnings=warnings, today_total=today_total,
        current_month=calendar.month_name[now.month],
        current_year=now.year, today=now.strftime("%Y-%m-%d"),
        total_count=len(expenses)
    )

# ── Add Expense ───────────────────────────────
@app.route("/add", methods=["GET","POST"])
@login_required
def add_expense():
    if request.method == "POST":
        title    = request.form.get("title","").strip()
        amount   = request.form.get("amount","").strip()
        category = request.form.get("category","")
        date_str = request.form.get("date","")
        note     = request.form.get("note","").strip()
        if not title: flash("Please enter a title.","error"); return redirect(url_for("add_expense"))
        try:
            amount = float(amount)
            if amount <= 0: raise ValueError
        except ValueError:
            flash("Please enter a valid amount.","error"); return redirect(url_for("add_expense"))
        try: datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError: flash("Invalid date.","error"); return redirect(url_for("add_expense"))
        db.add_expense(session["user_id"], title, amount, category, date_str, note)
        flash(f"✅ '{title}' added successfully!", "success")
        return redirect(url_for("index"))
    return render_template("add_expense.html", categories=db.CATEGORIES,
        today=date.today().strftime("%Y-%m-%d"), user=current_user())

# ── All Expenses ──────────────────────────────
@app.route("/expenses")
@login_required
def expenses():
    search   = request.args.get("search","")
    category = request.args.get("category","All")
    rows     = db.get_expenses(session["user_id"], search=search, category=category)
    total    = sum(r["amount"] for r in rows)
    return render_template("dashboard.html", expenses=rows, total=total,
        categories=["All"]+db.CATEGORIES, search=search,
        selected_cat=category, user=current_user())

@app.route("/delete/<int:expense_id>", methods=["POST"])
@login_required
def delete_expense(expense_id):
    db.delete_expense(expense_id, session["user_id"])
    flash("Expense deleted.", "success")
    return redirect(url_for("expenses"))

# ── Budgets ───────────────────────────────────
@app.route("/budgets", methods=["GET","POST"])
@login_required
def budgets():
    uid = session["user_id"]
    if request.method == "POST":
        try: db.set_budget(uid, request.form.get("category"), float(request.form.get("limit","0"))); flash("Budget updated!","success")
        except ValueError: flash("Invalid amount.","error")
        return redirect(url_for("budgets"))
    now    = date.today()
    bdata  = db.get_budgets(uid)
    by_cat = db.get_monthly_by_category(uid, now.month, now.year)
    data   = []
    for cat in db.CATEGORIES:
        spent = by_cat.get(cat,0)
        limit = bdata.get(cat,0)
        pct   = round(spent/limit*100) if limit>0 else 0
        data.append({"category":cat,"spent":spent,"limit":limit,"pct":min(pct,100)})
    return render_template("budgets.html", data=data,
        categories=db.CATEGORIES, user=current_user(),
        current_month=calendar.month_name[now.month])

# ── Profile ───────────────────────────────────
@app.route("/profile", methods=["GET","POST"])
@login_required
def profile():
    uid = session["user_id"]
    if request.method == "POST":
        # Handle photo upload
        if "photo" in request.files:
            photo = request.files["photo"]
            if photo and photo.filename:
                data = photo.read()
                b64  = base64.b64encode(data).decode("utf-8")
                ext  = photo.filename.rsplit(".",1)[-1].lower()
                mime = f"image/{ext}" if ext in ["jpg","jpeg","png","gif","webp"] else "image/jpeg"
                db.update_profile_photo(uid, f"data:{mime};base64,{b64}")
                flash("Profile photo updated!","success")
        # Handle name update
        new_name = request.form.get("name","").strip()
        if new_name:
            db.update_user_name(uid, new_name)
            session["name"] = new_name
            flash("Profile updated!","success")

        # Handle password change request
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        if any([current_password, new_password, confirm_password]):
            if not all([current_password, new_password, confirm_password]):
                flash("Fill in all password fields to change your password.", "error")
                return redirect(url_for("profile"))
            if len(new_password) < 6:
                flash("New password must be at least 6 characters.", "error")
                return redirect(url_for("profile"))
            if new_password != confirm_password:
                flash("New passwords do not match.", "error")
                return redirect(url_for("profile"))
            user = current_user()
            if not user or not db.verify_password(user["username"], current_password):
                flash("Current password is incorrect.", "error")
                return redirect(url_for("profile"))
            db.update_user_password(uid, new_password)
            flash("Password changed successfully!", "success")

        return redirect(url_for("profile"))
    now   = date.today()
    stats = {
        "total_expenses": len(db.get_expenses(uid)),
        "this_month": db.get_monthly_total(uid, now.month, now.year),
        "this_year": sum(db.get_monthly_trend(uid, now.year).values()),
    }
    return render_template("profile.html", user=current_user(), stats=stats)


# ── Delete Photo ──────────────────────────────
@app.route("/profile/delete-photo", methods=["POST"])
@login_required
def delete_photo():
    db.update_profile_photo(session["user_id"], "")
    flash("Profile photo removed.", "success")
    return redirect(url_for("profile"))

# ── Export ────────────────────────────────────
@app.route("/export/csv")
@login_required
def export_expenses():
    rows   = db.get_expenses(session["user_id"])
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID","Title","Amount","Category","Date","Note"])
    for r in rows:
        writer.writerow([r["id"],r["title"],r["amount"],r["category"],r["date"],r["note"]])
    output.seek(0)
    return Response(output, mimetype="text/csv",
        headers={"Content-Disposition":"attachment;filename=my_expenses.csv"})

if __name__ == "__main__":
    app.run(debug=True)
