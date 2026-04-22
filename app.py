import os
import sqlite3
import csv
import io
import urllib.error
import urllib.request
import urllib.parse
import unicodedata
import re
from datetime import datetime
from functools import wraps
from collections import Counter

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

STATUS_OPTIONS = [
    "0-Aberto",
    "Aberto",
    "Em execução",
    "Impedido",
    "Cancelado",
    "Concluído",
]
URGENCY_OPTIONS = ["Alta", "Média", "Baixa"]
RESPONSIBLE_OPTIONS = ["Não definido", "Gabriela", "Jr"]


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


def parse_datetime(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value

    value_str = str(value).strip()
    for date_format in (
        "%Y-%m-%d",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            return datetime.strptime(value_str, date_format)
        except ValueError:
            continue
    return None


def normalize_text(value):
    if value is None:
        return ""
    text = str(value).strip().lower()
    text = unicodedata.normalize("NFD", text)
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def pick_first_value(row, aliases):
    for key, value in row.items():
        if normalize_text(key) in aliases and str(value).strip():
            return str(value).strip()
    return ""


def demand_value(demand, key, default=""):
    try:
        value = demand[key]
    except (KeyError, TypeError, IndexError):
        return default
    return value if value is not None else default


def normalize_urgency_level(value):
    normalized = normalize_text(value)
    if not normalized:
        return "Média"

    if "alta" in normalized or "urgente" in normalized:
        return "Alta"
    if "baixa" in normalized:
        return "Baixa"
    if "media" in normalized or "moderada" in normalized or "normal" in normalized:
        return "Média"

    # Mantemos apenas as 3 opções solicitadas.
    return "Média"


def clean_type_label(value):
    text = str(value or "").strip()
    if not text:
        return "Não informado"

    # Remove explicações entre parênteses:
    # Ex.: "Infraestrutura (rede e wifi)" -> "Infraestrutura"
    text = re.sub(r"\s*\(.*?\)\s*", " ", text).strip()
    text = re.sub(r"\s+", " ", text).strip(" -")
    return text or "Não informado"


def load_demands_from_sheet(csv_url):
    with urllib.request.urlopen(csv_url, timeout=10) as response:
        csv_raw = response.read().decode("utf-8-sig")

    reader = csv.DictReader(io.StringIO(csv_raw))
    demands = []

    for _, row in enumerate(reader, start=1):
        demand_id = pick_first_value(row, {"id", "codigo", "numero"})
        if not demand_id:
            continue

        status = pick_first_value(
            row,
            {
                "status",
                "situacao",
                "estado",
            },
        ) or "Aberto"
        # Regra principal informada pelo usuário:
        # - Tipo: coluna "Tipo de solicitação"
        # - Nível: coluna "Nível de urgência"
        category = pick_first_value(
            row,
            {
                "tipo de solicitacao",
                "tipo da solicitacao",
                "tipo solicitacao",
                "tipo",
                "categoria",
                "tipo de demanda",
                "tipo demanda",
                "area",
            },
        ) or "Não informado"
        category = clean_type_label(category)
        urgency = pick_first_value(
            row,
            {
                "nivel de urgencia",
                "nível de urgência",
                "nivel urgencia",
                "nível urgência",
                "nivel",
                "nível",
                "urgencia",
                "prioridade",
            },
        )
        urgency = normalize_urgency_level(urgency)

        demands.append(
            {
                "id": demand_id,
                "full_name": pick_first_value(
                    row,
                    {
                        "selecione o seu nome",
                        "selecione o seu nome",
                        "full_name",
                        "nome",
                        "funcionario",
                        "solicitante",
                    },
                ) or "Não informado",
                "email": pick_first_value(row, {"email", "e-mail"}),
                "category": category,
                "subcategory": pick_first_value(row, {"subcategoria", "subcategoria/tipo", "subtipo"}),
                "description": pick_first_value(row, {"descricao", "descrição", "detalhes"}),
                "urgency": urgency,
                "desired_deadline": pick_first_value(
                    row,
                    {"prazo", "prazo desejado", "deadline", "data limite", "vencimento"},
                ),
                "responsible": pick_first_value(row, {"responsavel", "responsável", "owner"}),
                "status": status,
                "admin_response": pick_first_value(row, {"resposta", "resposta admin", "observacao", "observação"}),
                "created_at": pick_first_value(
                    row,
                    {"created_at", "criado em", "data abertura", "abertura", "data criacao", "data criação"},
                ),
                "updated_at": pick_first_value(
                    row,
                    {"updated_at", "atualizado em", "data atualizacao", "data atualização", "data conclusao", "data conclusão"},
                ),
            }
        )

    return demands


def build_google_sheet_csv_url(sheet_url):
    if not sheet_url:
        return ""

    parsed = urllib.parse.urlparse(sheet_url)
    query = urllib.parse.parse_qs(parsed.query)
    gid = query.get("gid", ["0"])[0]

    # Formato publicado do Google Sheets:
    # https://docs.google.com/spreadsheets/d/e/<id>/pubhtml?gid=...&single=true...
    if "/spreadsheets/d/e/" in parsed.path:
        base_path = parsed.path.replace("/pubhtml", "/pub")
        return urllib.parse.urlunparse(
            (
                parsed.scheme or "https",
                parsed.netloc or "docs.google.com",
                base_path,
                "",
                urllib.parse.urlencode({"output": "csv", "gid": gid}),
                "",
            )
        )

    # Formato tradicional:
    # https://docs.google.com/spreadsheets/d/<id>/edit?usp=sharing
    if "/spreadsheets/d/" in parsed.path:
        return urllib.parse.urlunparse(
            (
                parsed.scheme or "https",
                parsed.netloc or "docs.google.com",
                parsed.path.replace("/edit", "/export"),
                "",
                urllib.parse.urlencode({"format": "csv", "gid": gid}),
                "",
            )
        )

    return sheet_url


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
            responsible TEXT NOT NULL DEFAULT 'Não definido',
            status TEXT NOT NULL DEFAULT '0-Aberto',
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
            ) VALUES (?, ?, ?, ?, ?, ?, 'Não definido', '0-Aberto', NULL, ?, ?)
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
    data_source = "database"
    data_source_error = ""
    default_sheet_url = (
        "https://docs.google.com/spreadsheets/d/e/2PACX-1vTF2voozGCDmSv0CC5jkxBk4Tx_px-Q9HqjuSjK6hqM4ITAu3nzDhmdQMGw-T-SXXN1Y_bDKmDm8pNN/pubhtml"
        "?gid=191210212&single=true&widget=true&headers=false"
    )
    sheet_url = (
        os.getenv("GOOGLE_SHEET_URL", "").strip()
        or os.getenv("GOOGLE_SHEET_CSV_URL", "").strip()
        or default_sheet_url
    )
    sheet_csv_url = build_google_sheet_csv_url(sheet_url)
    demands = []

    if sheet_csv_url:
        try:
            demands = load_demands_from_sheet(sheet_csv_url)
            data_source = "google_sheets"
        except (urllib.error.URLError, TimeoutError, ValueError, UnicodeDecodeError) as error:
            data_source_error = f"Falha ao carregar planilha: {error}"

    if not demands:
        db = get_db()
        demands = db.execute(
            """
            SELECT d.*, u.full_name, u.email
            FROM demands d
            JOIN users u ON u.id = d.user_id
            ORDER BY d.created_at DESC
            """
        ).fetchall()

    selected_type = request.args.get("type", "").strip()
    selected_status = request.args.get("status", "").strip()
    selected_responsible = request.args.get("responsible", "").strip()
    normalized_selected_status = normalize_text(selected_status)

    all_type_options = sorted(
        {
            str(demand_value(d, "category", "Não informado")).strip() or "Não informado"
            for d in demands
        }
    )
    all_status_options = sorted(
        {
            str(demand_value(d, "status", "Não informado")).strip() or "Não informado"
            for d in demands
        }
    )
    all_responsible_options = sorted(
        {
            str(demand_value(d, "responsible", "Não definido")).strip() or "Não definido"
            for d in demands
        }
    )

    filtered_demands = []
    for demand in demands:
        demand_type = str(demand_value(demand, "category", "")).strip()
        demand_status = str(demand_value(demand, "status", "")).strip()
        demand_responsible = str(demand_value(demand, "responsible", "")).strip() or "Não definido"

        if selected_type and demand_type != selected_type:
            continue
        if selected_status:
            if demand_status != selected_status:
                continue
        if selected_responsible and demand_responsible != selected_responsible:
            continue
        filtered_demands.append(demand)

    demands = filtered_demands

    total_demands = len(demands)
    open_demands = 0
    concluded_demands = 0
    backlog_demands = 0
    sla_hits = 0
    sla_total = 0
    tmc_values = []
    tmr_values = []

    status_counter = Counter()
    urgency_counter = Counter()
    category_counter = Counter()
    month_counter = Counter()

    for demand in demands:
        status = demand_value(demand, "status", "") or ""
        urgency = demand_value(demand, "urgency", "Não informado") or "Não informado"
        category = demand_value(demand, "category", "Não informado") or "Não informado"
        created_at = parse_datetime(demand_value(demand, "created_at", ""))
        updated_at = parse_datetime(demand_value(demand, "updated_at", ""))
        desired_deadline = parse_datetime(demand_value(demand, "desired_deadline", ""))

        status_counter[status] += 1
        urgency_counter[urgency] += 1
        category_counter[category] += 1

        if created_at:
            month_counter[created_at.strftime("%Y-%m")] += 1

        if status == "Aberto":
            open_demands += 1
        if status == "Concluído":
            concluded_demands += 1
        if status in ("Aberto", "Impedido"):
            backlog_demands += 1

        if created_at and updated_at and updated_at >= created_at:
            duration_days = (updated_at - created_at).total_seconds() / 86400
            if status == "Concluído":
                tmc_values.append(duration_days)
            if status != "Aberto":
                tmr_values.append(duration_days)

        if status == "Concluído" and desired_deadline and updated_at:
            sla_total += 1
            if updated_at.date() <= desired_deadline.date():
                sla_hits += 1

    sla_percent = round((sla_hits / sla_total) * 100, 1) if sla_total else 0
    tmc_days = round(sum(tmc_values) / len(tmc_values), 1) if tmc_values else 0
    tmr_days = round(sum(tmr_values) / len(tmr_values), 1) if tmr_values else 0

    sorted_month_keys = sorted(month_counter.keys())
    month_labels = []
    month_values = []
    for month_key in sorted_month_keys:
        month_date = datetime.strptime(month_key, "%Y-%m")
        month_labels.append(month_date.strftime("%m/%Y"))
        month_values.append(month_counter[month_key])

    return render_template(
        "admin_dashboard.html",
        demands=demands,
        data_source=data_source,
        data_source_error=data_source_error,
        filters={
            "type": selected_type,
            "status": selected_status,
            "responsible": selected_responsible,
            "showing_default_non_concluded": not bool(normalized_selected_status),
            "type_options": all_type_options,
            "status_options": all_status_options,
            "responsible_options": all_responsible_options,
        },
        kpis={
            "total": total_demands,
            "open": open_demands,
            "concluded": concluded_demands,
            "backlog": backlog_demands,
            "sla_percent": sla_percent,
            "tmc_days": tmc_days,
            "tmr_days": tmr_days,
        },
        charts={
            "status_labels": list(status_counter.keys()),
            "status_values": list(status_counter.values()),
            "urgency_labels": list(urgency_counter.keys()),
            "urgency_values": list(urgency_counter.values()),
            "category_labels": list(category_counter.keys()),
            "category_values": list(category_counter.values()),
            "month_labels": month_labels,
            "month_values": month_values,
        },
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


@app.route("/admin/demands/<int:demand_id>/quick-responsible", methods=["POST"])
@admin_required
def admin_quick_update_responsible(demand_id):
    responsible = request.form.get("responsible", "").strip()
    if responsible not in RESPONSIBLE_OPTIONS:
        flash("Responsável inválido.", "error")
        return redirect(url_for("admin_dashboard"))

    db = get_db()
    db.execute(
        """
        UPDATE demands
        SET responsible = ?, updated_at = ?
        WHERE id = ?
        """,
        (responsible, datetime.now().isoformat(), demand_id),
    )
    db.commit()
    flash("Responsável atualizado com sucesso.", "success")
    return redirect(url_for("admin_dashboard"))


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=True)
