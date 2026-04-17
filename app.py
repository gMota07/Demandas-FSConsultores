import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import Flask, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "techops.db")

CATEGORIES = {
    "Suporte Software e Hardware": [
        "Criação de obras RDO",
        "Gestor ERP",
        "Teclado/Mouse",
        "Problemas no Computador",
        "Impressora",
        "Acessórios",
        "Outros",
    ],
    "Infraestrutura e Redes": [
        "Wi-Fi",
        "Segurança",
        "Outro",
    ],
    "Business Intelligence (BI)": [
        "Criação de novos dashboards",
        "Atualização de BI",
        "Ajuste de métricas no Power BI",
        "Outros",
    ],
    "Automação e Processos": [
        "Criação de scripts",
        "Fluxos de trabalho digitais",
        "Integração de planilhas",
        "Outro",
    ],
    "Manutenção e Sede FS": [
        "Reparos",
        "Equipamentos da sede com defeito",
        "Outro",
    ],
    "Sugestões e Melhorias Diversas": [
        "Sugestão geral",
        "Melhoria de processo",
        "Outro",
    ],
}

STATUS_OPTIONS = ["Aberto", "Em execução", "Impedido", "Cancelado", "Concluído"]
URGENCY_OPTIONS = ["Alta", "Média", "Baixa"]
RESPONSIBLE_OPTIONS = ["Gabriela", "Jr"]


app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "techops-dev-secret")


def format_date_br(value):
    if not value:
        return ""

    if isinstance(value, datetime):
        parsed_date = value
    else:
        parsed_date = None
        value_str = str(value).strip()
        for date_format in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
            try:
                parsed_date = datetime.strptime(value_str, date_format)
                break
            except ValueError:
                continue

        if parsed_date is None:
            return value

    return parsed_date.strftime("%d/%m/%Y")


app.jinja_env.filters["date_br"] = format_date_br


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS demands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            subcategory TEXT NOT NULL,
            description TEXT NOT NULL,
            urgency TEXT NOT NULL,
            desired_deadline TEXT NOT NULL,
            responsible TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Aberto',
            admin_response TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        """
    )
    db.commit()

    columns = {row["name"] for row in db.execute("PRAGMA table_info(demands)").fetchall()}
    if "responsible" not in columns:
        db.execute("ALTER TABLE demands ADD COLUMN responsible TEXT NOT NULL DEFAULT ''")
        db.commit()

    admin_email = os.getenv("ADMIN_EMAIL", "admin@fs.local")
    admin_password = os.getenv("ADMIN_PASSWORD", "admin123")
    existing_admin = db.execute("SELECT id FROM users WHERE email = ?", (admin_email,)).fetchone()
    if not existing_admin:
        db.execute(
            """
            INSERT INTO users (full_name, email, password_hash, is_admin, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (
                "Administrador FS",
                admin_email,
                generate_password_hash(admin_password),
                datetime.now().isoformat(),
            ),
        )
        db.commit()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        if not session.get("is_admin"):
            flash("Apenas administradores podem acessar esta área.", "error")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)

    return wrapped


@app.context_processor
def inject_globals():
    return {
        "status_options": STATUS_OPTIONS,
        "urgency_options": URGENCY_OPTIONS,
        "categories": CATEGORIES,
        "responsible_options": RESPONSIBLE_OPTIONS,
    }


@app.route("/")
def home():
    if "user_id" in session:
        if session.get("is_admin"):
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not full_name or not email or not password:
            flash("Preencha nome, e-mail e senha.", "error")
            return render_template("register.html")

        db = get_db()
        existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            flash("Este e-mail já está em uso.", "error")
            return render_template("register.html")

        db.execute(
            """
            INSERT INTO users (full_name, email, password_hash, is_admin, created_at)
            VALUES (?, ?, ?, 0, ?)
            """,
            (full_name, email, generate_password_hash(password), datetime.now().isoformat()),
        )
        db.commit()
        flash("Conta criada com sucesso. Faça login.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Credenciais inválidas.", "error")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        session["full_name"] = user["full_name"]
        session["is_admin"] = bool(user["is_admin"])

        if session["is_admin"]:
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    user_demands = db.execute(
        """
        SELECT * FROM demands
        WHERE user_id = ?
        ORDER BY created_at DESC
        """,
        (session["user_id"],),
    ).fetchall()
    return render_template("dashboard.html", demands=user_demands)


@app.route("/demands/new", methods=["GET", "POST"])
@login_required
def new_demand():
    if request.method == "POST":
        category = request.form.get("category", "").strip()
        subcategory = request.form.get("subcategory", "").strip()
        description = request.form.get("description", "").strip()
        urgency = request.form.get("urgency", "").strip()
        desired_deadline = request.form.get("desired_deadline", "").strip()

        if not all([category, subcategory, description, urgency, desired_deadline]):
            flash("Preencha todos os campos da demanda.", "error")
            return render_template("new_demand.html")

        if category not in CATEGORIES or subcategory not in CATEGORIES[category]:
            flash("Categoria ou subcategoria inválida.", "error")
            return render_template("new_demand.html")

        if urgency not in URGENCY_OPTIONS:
            flash("Nível de urgência inválido.", "error")
            return render_template("new_demand.html")

        now = datetime.now().isoformat()
        db = get_db()
        db.execute(
            """
            INSERT INTO demands (
                user_id, category, subcategory, description, urgency,
                desired_deadline, responsible, status, admin_response, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, '', 'Aberto', NULL, ?, ?)
            """,
            (
                session["user_id"],
                category,
                subcategory,
                description,
                urgency,
                desired_deadline,
                now,
                now,
            ),
        )
        db.commit()
        flash("Demanda criada com sucesso.", "success")
        return redirect(url_for("dashboard"))

    return render_template("new_demand.html")


@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    demands = db.execute(
        """
        SELECT d.*, u.full_name, u.email
        FROM demands d
        JOIN users u ON u.id = d.user_id
        ORDER BY d.created_at DESC
        """
    ).fetchall()

    powerbi_embed_url = os.getenv("POWERBI_EMBED_URL", "")
    return render_template(
        "admin_dashboard.html",
        demands=demands,
        powerbi_embed_url=powerbi_embed_url,
    )


@app.route("/admin/demands/<int:demand_id>", methods=["GET", "POST"])
@admin_required
def admin_demand_detail(demand_id):
    db = get_db()

    if request.method == "POST":
        status = request.form.get("status", "").strip()
        responsible = request.form.get("responsible", "").strip()
        admin_response = request.form.get("admin_response", "").strip()

        if status not in STATUS_OPTIONS:
            flash("Status inválido.", "error")
            return redirect(url_for("admin_demand_detail", demand_id=demand_id))
        if responsible not in RESPONSIBLE_OPTIONS:
            flash("Responsável inválido. Selecione Gabriela ou Jr.", "error")
            return redirect(url_for("admin_demand_detail", demand_id=demand_id))

        db.execute(
            """
            UPDATE demands
            SET status = ?, responsible = ?, admin_response = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, responsible, admin_response, datetime.now().isoformat(), demand_id),
        )
        db.commit()
        flash("Demanda atualizada com sucesso.", "success")
        return redirect(url_for("admin_demand_detail", demand_id=demand_id))

    demand = db.execute(
        """
        SELECT d.*, u.full_name, u.email
        FROM demands d
        JOIN users u ON u.id = d.user_id
        WHERE d.id = ?
        """,
        (demand_id,),
    ).fetchone()

    if not demand:
        flash("Demanda não encontrada.", "error")
        return redirect(url_for("admin_dashboard"))

    return render_template("admin_demand_detail.html", demand=demand)


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=True)
