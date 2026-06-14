import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash

class Database:
    CATEGORIES = [
        "Food & Dining", "Travel & Transport", "Shopping",
        "Mobile Recharge", "Bills & Utilities", "Entertainment",
        "Education", "Health & Medical", "Other",
    ]
    CATEGORY_ICONS = {
        "Food & Dining":      ("🍽️", "#FF6B6B", "#FFF0F0"),
        "Travel & Transport": ("✈️",  "#4ECDC4", "#F0FFFE"),
        "Shopping":           ("🛍️", "#A855F7", "#FAF0FF"),
        "Mobile Recharge":    ("📱", "#06B6D4", "#F0FBFF"),
        "Bills & Utilities":  ("💡", "#F59E0B", "#FFFBF0"),
        "Entertainment":      ("🎬", "#EC4899", "#FFF0F8"),
        "Education":          ("📚", "#3B82F6", "#F0F5FF"),
        "Health & Medical":   ("🏥", "#10B981", "#F0FFF8"),
        "Other":              ("📦", "#8B5CF6", "#F5F0FF"),
    }

    def __init__(self, db_path="expenses.db"):
        self.db_path = db_path
        self._create_tables()
        self._migrate()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _create_tables(self):
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    name       TEXT    NOT NULL,
                    username   TEXT    UNIQUE NOT NULL,
                    password   TEXT    NOT NULL,
                    photo      TEXT    DEFAULT '',
                    created_at TEXT    DEFAULT (datetime('now'))
                );
                CREATE TABLE IF NOT EXISTS expenses (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id    INTEGER NOT NULL DEFAULT 1,
                    title      TEXT    NOT NULL,
                    amount     REAL    NOT NULL,
                    category   TEXT    NOT NULL,
                    date       TEXT    NOT NULL,
                    note       TEXT    DEFAULT '',
                    created_at TEXT    DEFAULT (datetime('now'))
                );
                CREATE TABLE IF NOT EXISTS budgets (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id       INTEGER NOT NULL DEFAULT 1,
                    category      TEXT    NOT NULL,
                    monthly_limit REAL    NOT NULL,
                    UNIQUE(user_id, category)
                );
            """)

    def _migrate(self):
        with self._connect() as conn:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(expenses)").fetchall()]
            if "user_id" not in cols:
                conn.execute("ALTER TABLE expenses ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1")
            cols2 = [r[1] for r in conn.execute("PRAGMA table_info(budgets)").fetchall()]
            if "user_id" not in cols2:
                conn.execute("ALTER TABLE budgets ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1")
            cols3 = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
            if "photo" not in cols3:
                conn.execute("ALTER TABLE users ADD COLUMN photo TEXT DEFAULT ''")

    # ── Users ──────────────────────────────────
    def create_user(self, name, username, password):
        try:
            with self._connect() as conn:
                conn.execute("INSERT INTO users (name,username,password) VALUES (?,?,?)",
                    (name, username, generate_password_hash(password)))
            return True
        except sqlite3.IntegrityError:
            return False

    def get_user_by_username(self, username):
        with self._connect() as conn:
            return conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()

    def get_user_by_id(self, user_id):
        with self._connect() as conn:
            return conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()

    def verify_password(self, username, password):
        user = self.get_user_by_username(username)
        if user and check_password_hash(user["password"], password):
            return user
        return None

    def update_profile_photo(self, user_id, photo_data):
        with self._connect() as conn:
            conn.execute("UPDATE users SET photo=? WHERE id=?", (photo_data, user_id))

    def update_user_name(self, user_id, name):
        with self._connect() as conn:
            conn.execute("UPDATE users SET name=? WHERE id=?", (name, user_id))

    def update_user_password(self, user_id, password):
        with self._connect() as conn:
            conn.execute("UPDATE users SET password=? WHERE id=?",
                (generate_password_hash(password), user_id))

    # ── Expenses ───────────────────────────────
    def add_expense(self, user_id, title, amount, category, date_str, note=""):
        with self._connect() as conn:
            conn.execute("INSERT INTO expenses (user_id,title,amount,category,date,note) VALUES (?,?,?,?,?,?)",
                (user_id, title, amount, category, date_str, note))

    def delete_expense(self, expense_id, user_id):
        with self._connect() as conn:
            conn.execute("DELETE FROM expenses WHERE id=? AND user_id=?", (expense_id, user_id))

    def get_expenses(self, user_id, search="", category="All"):
        with self._connect() as conn:
            q = "SELECT * FROM expenses WHERE user_id=?"
            p = [user_id]
            if search:
                q += " AND (title LIKE ? OR note LIKE ?)"
                p += [f"%{search}%", f"%{search}%"]
            if category and category != "All":
                q += " AND category=?"
                p.append(category)
            q += " ORDER BY date DESC, created_at DESC"
            return conn.execute(q, p).fetchall()

    def get_monthly_total(self, user_id, month, year):
        with self._connect() as conn:
            r = conn.execute(
                "SELECT COALESCE(SUM(amount),0) FROM expenses WHERE user_id=? AND strftime('%Y-%m',date)=?",
                (user_id, f"{year:04d}-{month:02d}")).fetchone()
            return round(r[0], 2)

    def get_monthly_by_category(self, user_id, month, year):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT category, SUM(amount) as total FROM expenses WHERE user_id=? AND strftime('%Y-%m',date)=? GROUP BY category",
                (user_id, f"{year:04d}-{month:02d}")).fetchall()
            return {r["category"]: round(r["total"],2) for r in rows}

    def get_monthly_trend(self, user_id, year):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT strftime('%m',date) as month, SUM(amount) as total FROM expenses WHERE user_id=? AND strftime('%Y',date)=? GROUP BY month",
                (user_id, str(year))).fetchall()
            return {int(r["month"]): round(r["total"],2) for r in rows}

    # ── Budgets ────────────────────────────────
    def set_budget(self, user_id, category, limit):
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO budgets (user_id,category,monthly_limit) VALUES (?,?,?) ON CONFLICT(user_id,category) DO UPDATE SET monthly_limit=excluded.monthly_limit",
                (user_id, category, limit))

    def get_budgets(self, user_id):
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM budgets WHERE user_id=?", (user_id,)).fetchall()
            return {r["category"]: r["monthly_limit"] for r in rows}
