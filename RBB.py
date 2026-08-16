import os
from datetime import datetime
from io import BytesIO

import pymysql
from flask import Flask, flash, make_response, redirect, render_template, request, url_for
from flask_sqlalchemy import SQLAlchemy
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import text
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.environ.get("RBB_SECRET", "dev-secret")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL",
    "mysql+pymysql://root:root@localhost:3306/rbb"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}

db = SQLAlchemy(app)
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


def ensure_database_exists():
    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    if "mysql" not in uri:
        return

    parsed = uri.split("@")
    if len(parsed) != 2:
        return

    credentials = parsed[0].replace("mysql+pymysql://", "")
    host_and_db = parsed[1]
    host_part = host_and_db.split("/")[-1]
    host = host_and_db.split("/")[0].split(":")[0]
    port = 3306
    if ":" in host_and_db.split("/")[0]:
        port = int(host_and_db.split("/")[0].split(":")[1])

    user = credentials.split(":")[0]
    password = credentials.split(":", 1)[1] if ":" in credentials else ""
    db_name = host_part.split("?", 1)[0]

    try:
        connection = pymysql.connect(
            host=host,
            user=user,
            password=password,
            port=port,
            autocommit=True,
        )
        with connection.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}`")
        connection.close()
    except Exception:
        pass


def ensure_user_email_column():
    try:
        tables = db.session.execute(text("SHOW TABLES LIKE 'users'"))
        if tables.fetchone() is None:
            return

        columns = db.session.execute(text("SHOW COLUMNS FROM users LIKE 'email'"))
        if columns.fetchone() is None:
            db.session.execute(text("ALTER TABLE users ADD COLUMN email VARCHAR(120) NULL"))
            db.session.execute(text("UPDATE users SET email = CONCAT(username, '@example.com') WHERE email IS NULL OR email = ''"))
            db.session.execute(text("ALTER TABLE users MODIFY email VARCHAR(120) NOT NULL"))
            try:
                db.session.execute(text("CREATE UNIQUE INDEX uq_users_email ON users(email)"))
            except Exception:
                pass
            db.session.commit()
    except Exception:
        db.session.rollback()


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, default="")
    password_hash = db.Column(db.String(255), nullable=False)

    items = db.relationship("Item", foreign_keys="Item.author_id", backref="author_obj", lazy=True)
    purchases = db.relationship("Purchase", foreign_keys="Purchase.buyer_id", backref="buyer_obj", lazy=True)
    sales = db.relationship("Purchase", foreign_keys="Purchase.seller_id", backref="seller_obj", lazy=True)
    questions = db.relationship("Question", foreign_keys="Question.author_id", backref="author_obj", lazy=True)
    favorites = db.relationship("Favorite", backref="user_obj", lazy=True)

    def __repr__(self):
        return self.username


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    items = db.relationship("Item", backref="category_obj", lazy=True)

    def __repr__(self):
        return self.name


class Item(db.Model):
    __tablename__ = "items"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    price = db.Column(db.Float, default=0.0)
    image = db.Column(db.String(255), nullable=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False)
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    sold = db.Column(db.Boolean, default=False)
    sold_to_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    sold_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    questions = db.relationship("Question", backref="item_obj", lazy=True, cascade="all, delete-orphan")
    favorites = db.relationship("Favorite", backref="item_obj", lazy=True, cascade="all, delete-orphan")

    @property
    def author(self):
        return self.author_obj.username if self.author_obj else "Desconhecido"

    @property
    def category(self):
        return self.category_obj.name if self.category_obj else "Outros"

    @property
    def sold_to(self):
        return self.author_obj.username if self.sold_to_id is None else User.query.get(self.sold_to_id).username if User.query.get(self.sold_to_id) else "Desconhecido"


class Question(db.Model):
    __tablename__ = "questions"

    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    @property
    def author(self):
        return self.author_obj.username if self.author_obj else "Desconhecido"


class Purchase(db.Model):
    __tablename__ = "purchases"

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    price = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class Favorite(db.Model):
    __tablename__ = "favorites"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


def seed_categories():
    default_categories = ["Eletrônicos", "Moda", "Esportes", "Móveis", "Serviços"]
    for category_name in default_categories:
        if not Category.query.filter_by(name=category_name).first():
            db.session.add(Category(name=category_name))
    db.session.commit()


with app.app_context():
    ensure_database_exists()
    db.create_all()
    ensure_user_email_column()
    seed_categories()


def get_logged_user():
    username = request.cookies.get("Ray")
    if not username:
        return None
    return User.query.filter_by(username=username).first()


def require_login():
    return get_logged_user()


def delete_question_tree(item_id=None):
    if item_id is not None:
        for q in Question.query.filter_by(item_id=item_id).all():
            db.session.delete(q)
    else:
        for q in Question.query.all():
            db.session.delete(q)


def delete_item_tree(item_id):
    item = Item.query.get(item_id)
    if not item:
        return
    delete_question_tree(item_id)
    Favorite.query.filter_by(item_id=item_id).delete()
    db.session.delete(item)


def delete_user_tree(user_id):
    Purchase.query.filter((Purchase.buyer_id == user_id) | (Purchase.seller_id == user_id)).delete()
    Favorite.query.filter_by(user_id=user_id).delete()
    for item in Item.query.filter_by(author_id=user_id).all():
        delete_item_tree(item.id)
    Question.query.filter_by(author_id=user_id).delete()
    db.session.delete(User.query.get(user_id))


def delete_category_tree(category_id):
    for item in Item.query.filter_by(category_id=category_id).all():
        delete_item_tree(item.id)
    db.session.delete(Category.query.get(category_id))


def format_purchase(purchase):
    buyer = User.query.get(purchase.buyer_id)
    seller = User.query.get(purchase.seller_id)
    item = Item.query.get(purchase.item_id)
    title = item.title if item else "Produto removido"
    return (
        f"{title} - R$ {purchase.price:.2f} | "
        f"comprador: {buyer.username if buyer else 'indefinido'} | "
        f"vendedor: {seller.username if seller else 'indefinido'} | "
        f"em {purchase.created_at.strftime('%Y-%m-%d %H:%M:%S')}"
    )


@app.route("/")
def index():
    if require_login():
        return redirect(url_for("dashboard"))
    return render_template("home.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not username or not password or not email:
            flash("Preencha usuário, e-mail e senha")
            return render_template("register.html")

        if "@" not in email or "." not in email.split("@")[-1]:
            flash("E-mail inválido")
            return render_template("register.html")

        if User.query.filter_by(username=username).first() or User.query.filter_by(email=email).first():
            flash("Usuário ou e-mail já existem")
            return render_template("register.html")

        user = User(username=username, email=email, password_hash=generate_password_hash(password))
        db.session.add(user)
        db.session.commit()

        resp = make_response(redirect(url_for("dashboard")))
        resp.set_cookie("Ray", username)
        return resp

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            resp = make_response(redirect(url_for("dashboard")))
            resp.set_cookie("Ray", username)
            return resp
        flash("Usuário ou senha inválidos")
        return render_template("login.html")
    return render_template("login.html")


@app.route("/logout")
def logout():
    resp = make_response(redirect(url_for("index")))
    resp.delete_cookie("Ray")
    return resp


@app.route("/dashboard")
def dashboard():
    user = require_login()
    if not user:
        return redirect(url_for("index"))
    items = Item.query.order_by(Item.id.desc()).all()
    return render_template("dashboard.html", username=user.username, items=items)


@app.route("/add", methods=["GET", "POST"])
def add_item():
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    categories = [category.name for category in Category.query.order_by(Category.name).all()]
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()
        category_name = request.form.get("category", "").strip()
        price = request.form.get("price", "0").replace(",", ".").strip()
        image_file = request.files.get("image")

        if not title:
            flash("Título é obrigatório")
            return render_template("add.html", categories=categories)

        try:
            price_value = float(price) if price else 0.0
        except ValueError:
            price_value = 0.0

        image_url = None
        if image_file and image_file.filename:
            filename = secure_filename(image_file.filename)
            unique_name = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{filename}"
            image_path = os.path.join(UPLOAD_DIR, unique_name)
            image_file.save(image_path)
            image_url = f"/static/uploads/{unique_name}"

        category = Category.query.filter_by(name=category_name).first()
        if not category:
            category = Category(name=category_name or "Outros")
            db.session.add(category)
            db.session.flush()

        item = Item(
            title=title,
            description=content,
            author_id=user.id,
            category_id=category.id,
            price=price_value,
            image=image_url,
            sold=False,
        )
        db.session.add(item)
        db.session.commit()
        return redirect(url_for("items"))

    return render_template("add.html", categories=categories)


@app.route("/items")
def items():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    items = Item.query.filter_by(sold=False).order_by(Item.id.desc()).all()
    return render_template("items.html", items=items, username=user.username)


@app.route("/items/<int:item_id>")
def item_detail(item_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    item = Item.query.get(item_id)
    if not item:
        flash("Anúncio não encontrado")
        return redirect(url_for("items"))

    return render_template("item.html", item=item, username=user.username)


@app.route("/items/<int:item_id>/question", methods=["POST"])
def add_question(item_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    item = Item.query.get(item_id)
    if not item or item.sold:
        flash("Não é possível enviar pergunta para este anúncio")
        return redirect(url_for("item_detail", item_id=item_id))

    text = request.form.get("question", "").strip()
    if not text:
        flash("Pergunta não pode ficar em branco")
        return redirect(url_for("item_detail", item_id=item_id))

    question = Question(text=text, author_id=user.id, item_id=item.id)
    db.session.add(question)
    db.session.commit()
    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/items/<int:item_id>/answer/<int:question_id>", methods=["POST"])
def answer_question(item_id, question_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    item = Item.query.get(item_id)
    question = Question.query.get(question_id)
    if not item or not question or question.item_id != item.id or item.author_id != user.id:
        return redirect(url_for("item_detail", item_id=item_id))

    answer = request.form.get("answer", "").strip()
    if answer:
        question.answer = answer
        db.session.commit()
    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/buy/<int:item_id>", methods=["POST"])
def buy_item(item_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    item = Item.query.get(item_id)
    if not item:
        flash("Anúncio não encontrado.")
        return redirect(url_for("items"))

    if item.author_id == user.id:
        flash("Você não pode comprar seu próprio anúncio.")
    elif item.sold:
        flash("Anúncio indisponível: já foi vendido.")
    else:
        item.sold = True
        item.sold_to_id = user.id
        item.sold_at = datetime.utcnow()
        purchase = Purchase(
            item_id=item.id,
            buyer_id=user.id,
            seller_id=item.author_id,
            price=item.price,
        )
        db.session.add(purchase)
        db.session.commit()
        flash("Compra realizada com sucesso!")

    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/favorites")
def favorites():
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    favorites_list = Favorite.query.filter_by(user_id=user.id).all()
    return render_template("favorites.html", username=user.username, favorites=[f.item_obj for f in favorites_list if f.item_obj])


@app.route("/favorite/<int:item_id>", methods=["POST"])
def save_favorite(item_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    if not Favorite.query.filter_by(user_id=user.id, item_id=item_id).first():
        db.session.add(Favorite(user_id=user.id, item_id=item_id))
        db.session.commit()
    flash("Anúncio adicionado aos favoritos.")
    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/favorites/remove/<int:item_id>", methods=["POST"])
def remove_favorite(item_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    favorite = Favorite.query.filter_by(user_id=user.id, item_id=item_id).first()
    if favorite:
        db.session.delete(favorite)
        db.session.commit()
    flash("Anúncio removido dos favoritos.")
    return redirect(url_for("favorites"))


@app.route("/sales")
def sales():
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    sales_report = Purchase.query.filter_by(seller_id=user.id).order_by(Purchase.id.desc()).all()
    return render_template("sales.html", username=user.username, sales=[format_purchase(p) for p in sales_report])


@app.route("/purchases")
def purchases():
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    purchases_report = Purchase.query.filter_by(buyer_id=user.id).order_by(Purchase.id.desc()).all()
    return render_template("purchases.html", username=user.username, purchases=[format_purchase(p) for p in purchases_report])


@app.route("/admin")
def admin_dashboard():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    return render_template("admin_dashboard.html", username=user.username)


@app.route("/admin/users")
def admin_users():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    return render_template("admin_users.html", username=user.username, users=User.query.order_by(User.id).all())


@app.route("/admin/users/new", methods=["GET", "POST"])
def admin_users_new():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if not username or not email or not password:
            flash("Preencha usuário, e-mail e senha.")
            return render_template("admin_user_form.html", username=user.username, user=None, action="Criar")
        if User.query.filter_by(username=username).first() or User.query.filter_by(email=email).first():
            flash("Usuário ou e-mail já cadastrado.")
            return render_template("admin_user_form.html", username=user.username, user=None, action="Criar")
        db.session.add(User(username=username, email=email, password_hash=generate_password_hash(password)))
        db.session.commit()
        flash("Usuário criado com sucesso.")
        return redirect(url_for("admin_users"))
    return render_template("admin_user_form.html", username=user.username, user=None, action="Criar")


@app.route("/admin/users/<int:user_id>/edit", methods=["GET", "POST"])
def admin_users_edit(user_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    target = User.query.get_or_404(user_id)
    if request.method == "POST":
        target.username = request.form.get("username", "").strip()
        target.email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()
        if not target.username or not target.email:
            flash("Preencha usuário e e-mail.")
            return render_template("admin_user_form.html", username=user.username, user=target, action="Editar")
        if User.query.filter(User.username == target.username, User.id != target.id).first() or User.query.filter(User.email == target.email, User.id != target.id).first():
            flash("Usuário ou e-mail já cadastrado.")
            return render_template("admin_user_form.html", username=user.username, user=target, action="Editar")
        if password:
            target.password_hash = generate_password_hash(password)
        db.session.commit()
        flash("Usuário atualizado com sucesso.")
        return redirect(url_for("admin_users"))
    return render_template("admin_user_form.html", username=user.username, user=target, action="Editar")


@app.route("/admin/users/<int:user_id>/delete", methods=["POST"])
def admin_users_delete(user_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    target = User.query.get_or_404(user_id)
    if target.username == user.username:
        flash("Você não pode excluir o usuário atual.")
        return redirect(url_for("admin_users"))
    delete_user_tree(user_id)
    db.session.commit()
    flash("Usuário removido com sucesso.")
    return redirect(url_for("admin_users"))


@app.route("/admin/categories")
def admin_categories():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    return render_template("admin_categories.html", username=user.username, categories=Category.query.order_by(Category.name).all())


@app.route("/admin/categories/new", methods=["GET", "POST"])
def admin_categories_new():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Nome da categoria é obrigatório.")
            return render_template("admin_category_form.html", username=user.username, category=None, action="Criar")
        if Category.query.filter_by(name=name).first():
            flash("Categoria já cadastrada.")
            return render_template("admin_category_form.html", username=user.username, category=None, action="Criar")
        db.session.add(Category(name=name))
        db.session.commit()
        flash("Categoria criada com sucesso.")
        return redirect(url_for("admin_categories"))
    return render_template("admin_category_form.html", username=user.username, category=None, action="Criar")


@app.route("/admin/categories/<int:category_id>/edit", methods=["GET", "POST"])
def admin_categories_edit(category_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    category = Category.query.get_or_404(category_id)
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Nome da categoria é obrigatório.")
            return render_template("admin_category_form.html", username=user.username, category=category, action="Editar")
        if Category.query.filter(Category.name == name, Category.id != category.id).first():
            flash("Categoria já cadastrada.")
            return render_template("admin_category_form.html", username=user.username, category=category, action="Editar")
        category.name = name
        db.session.commit()
        flash("Categoria atualizada com sucesso.")
        return redirect(url_for("admin_categories"))
    return render_template("admin_category_form.html", username=user.username, category=category, action="Editar")


@app.route("/admin/categories/<int:category_id>/delete", methods=["POST"])
def admin_categories_delete(category_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    delete_category_tree(category_id)
    db.session.commit()
    flash("Categoria removida com sucesso.")
    return redirect(url_for("admin_categories"))


@app.route("/admin/items")
def admin_items():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    return render_template("admin_items.html", username=user.username, items=Item.query.order_by(Item.id.desc()).all())


@app.route("/admin/items/new", methods=["GET", "POST"])
def admin_items_new():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        price = request.form.get("price", "0").replace(",", ".")
        category_id = request.form.get("category_id", type=int)
        author_id = request.form.get("author_id", type=int)
        if not title or not category_id or not author_id:
            flash("Preencha título, categoria e autor.")
            return render_template("admin_item_form.html", username=user.username, item=None, users=User.query.order_by(User.username).all(), categories=Category.query.order_by(Category.name).all(), action="Criar")
        item = Item(
            title=title,
            description=description,
            price=float(price or 0),
            category_id=category_id,
            author_id=author_id,
            sold=False,
        )
        db.session.add(item)
        db.session.commit()
        flash("Item criado com sucesso.")
        return redirect(url_for("admin_items"))
    return render_template("admin_item_form.html", username=user.username, item=None, users=User.query.order_by(User.username).all(), categories=Category.query.order_by(Category.name).all(), action="Criar")


@app.route("/admin/items/<int:item_id>/edit", methods=["GET", "POST"])
def admin_items_edit(item_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    item = Item.query.get_or_404(item_id)
    if request.method == "POST":
        item.title = request.form.get("title", "").strip()
        item.description = request.form.get("description", "").strip()
        item.price = float(request.form.get("price", "0").replace(",", ".") or 0)
        item.category_id = request.form.get("category_id", type=int)
        item.author_id = request.form.get("author_id", type=int)
        item.sold = bool(request.form.get("sold"))
        if not item.title or not item.category_id or not item.author_id:
            flash("Preencha título, categoria e autor.")
            return render_template("admin_item_form.html", username=user.username, item=item, users=User.query.order_by(User.username).all(), categories=Category.query.order_by(Category.name).all(), action="Editar")
        db.session.commit()
        flash("Item atualizado com sucesso.")
        return redirect(url_for("admin_items"))
    return render_template("admin_item_form.html", username=user.username, item=item, users=User.query.order_by(User.username).all(), categories=Category.query.order_by(Category.name).all(), action="Editar")


@app.route("/admin/items/<int:item_id>/delete", methods=["POST"])
def admin_items_delete(item_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    delete_item_tree(item_id)
    db.session.commit()
    flash("Item removido com sucesso.")
    return redirect(url_for("admin_items"))


@app.route("/admin/questions")
def admin_questions():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    return render_template("admin_questions.html", username=user.username, questions=Question.query.order_by(Question.id.desc()).all())


@app.route("/admin/questions/new", methods=["GET", "POST"])
def admin_questions_new():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    if request.method == "POST":
        text = request.form.get("text", "").strip()
        item_id = request.form.get("item_id", type=int)
        author_id = request.form.get("author_id", type=int)
        if not text or not item_id or not author_id:
            flash("Preencha texto, item e autor.")
            return render_template("admin_question_form.html", username=user.username, question=None, items=Item.query.order_by(Item.id.desc()).all(), users=User.query.order_by(User.username).all(), action="Criar")
        db.session.add(Question(text=text, author_id=author_id, item_id=item_id))
        db.session.commit()
        flash("Pergunta criada com sucesso.")
        return redirect(url_for("admin_questions"))
    return render_template("admin_question_form.html", username=user.username, question=None, items=Item.query.order_by(Item.id.desc()).all(), users=User.query.order_by(User.username).all(), action="Criar")


@app.route("/admin/questions/<int:question_id>/edit", methods=["GET", "POST"])
def admin_questions_edit(question_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    question = Question.query.get_or_404(question_id)
    if request.method == "POST":
        question.text = request.form.get("text", "").strip()
        question.answer = request.form.get("answer", "").strip()
        question.item_id = request.form.get("item_id", type=int)
        question.author_id = request.form.get("author_id", type=int)
        if not question.text or not question.item_id or not question.author_id:
            flash("Preencha texto, item e autor.")
            return render_template("admin_question_form.html", username=user.username, question=question, items=Item.query.order_by(Item.id.desc()).all(), users=User.query.order_by(User.username).all(), action="Editar")
        db.session.commit()
        flash("Pergunta atualizada com sucesso.")
        return redirect(url_for("admin_questions"))
    return render_template("admin_question_form.html", username=user.username, question=question, items=Item.query.order_by(Item.id.desc()).all(), users=User.query.order_by(User.username).all(), action="Editar")


@app.route("/admin/questions/<int:question_id>/delete", methods=["POST"])
def admin_questions_delete(question_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    question = Question.query.get_or_404(question_id)
    db.session.delete(question)
    db.session.commit()
    flash("Pergunta removida com sucesso.")
    return redirect(url_for("admin_questions"))


@app.route("/admin/purchases")
def admin_purchases():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    return render_template("admin_purchases.html", username=user.username, purchases=Purchase.query.order_by(Purchase.id.desc()).all())


@app.route("/admin/purchases/new", methods=["GET", "POST"])
def admin_purchases_new():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    if request.method == "POST":
        item_id = request.form.get("item_id", type=int)
        buyer_id = request.form.get("buyer_id", type=int)
        seller_id = request.form.get("seller_id", type=int)
        price = request.form.get("price", "0").replace(",", ".")
        if not item_id or not buyer_id or not seller_id:
            flash("Preencha item, comprador e vendedor.")
            return render_template("admin_purchase_form.html", username=user.username, purchase=None, items=Item.query.order_by(Item.id.desc()).all(), users=User.query.order_by(User.username).all(), action="Criar")
        db.session.add(Purchase(item_id=item_id, buyer_id=buyer_id, seller_id=seller_id, price=float(price or 0)))
        db.session.commit()
        flash("Compra registrada com sucesso.")
        return redirect(url_for("admin_purchases"))
    return render_template("admin_purchase_form.html", username=user.username, purchase=None, items=Item.query.order_by(Item.id.desc()).all(), users=User.query.order_by(User.username).all(), action="Criar")


@app.route("/admin/purchases/<int:purchase_id>/edit", methods=["GET", "POST"])
def admin_purchases_edit(purchase_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    purchase = Purchase.query.get_or_404(purchase_id)
    if request.method == "POST":
        purchase.item_id = request.form.get("item_id", type=int)
        purchase.buyer_id = request.form.get("buyer_id", type=int)
        purchase.seller_id = request.form.get("seller_id", type=int)
        purchase.price = float(request.form.get("price", "0").replace(",", ".") or 0)
        if not purchase.item_id or not purchase.buyer_id or not purchase.seller_id:
            flash("Preencha item, comprador e vendedor.")
            return render_template("admin_purchase_form.html", username=user.username, purchase=purchase, items=Item.query.order_by(Item.id.desc()).all(), users=User.query.order_by(User.username).all(), action="Editar")
        db.session.commit()
        flash("Compra atualizada com sucesso.")
        return redirect(url_for("admin_purchases"))
    return render_template("admin_purchase_form.html", username=user.username, purchase=purchase, items=Item.query.order_by(Item.id.desc()).all(), users=User.query.order_by(User.username).all(), action="Editar")


@app.route("/admin/purchases/<int:purchase_id>/delete", methods=["POST"])
def admin_purchases_delete(purchase_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    purchase = Purchase.query.get_or_404(purchase_id)
    db.session.delete(purchase)
    db.session.commit()
    flash("Compra removida com sucesso.")
    return redirect(url_for("admin_purchases"))


@app.route("/admin/favorites")
def admin_favorites():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    return render_template("admin_favorites.html", username=user.username, favorites=Favorite.query.order_by(Favorite.id.desc()).all())


@app.route("/admin/favorites/new", methods=["GET", "POST"])
def admin_favorites_new():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    if request.method == "POST":
        user_id = request.form.get("user_id", type=int)
        item_id = request.form.get("item_id", type=int)
        if not user_id or not item_id:
            flash("Preencha usuário e item.")
            return render_template("admin_favorite_form.html", username=user.username, favorite=None, users=User.query.order_by(User.username).all(), items=Item.query.order_by(Item.id.desc()).all(), action="Criar")
        if Favorite.query.filter_by(user_id=user_id, item_id=item_id).first():
            flash("Esse favorito já existe.")
            return render_template("admin_favorite_form.html", username=user.username, favorite=None, users=User.query.order_by(User.username).all(), items=Item.query.order_by(Item.id.desc()).all(), action="Criar")
        db.session.add(Favorite(user_id=user_id, item_id=item_id))
        db.session.commit()
        flash("Favorito registrado com sucesso.")
        return redirect(url_for("admin_favorites"))
    return render_template("admin_favorite_form.html", username=user.username, favorite=None, users=User.query.order_by(User.username).all(), items=Item.query.order_by(Item.id.desc()).all(), action="Criar")


@app.route("/admin/favorites/<int:favorite_id>/edit", methods=["GET", "POST"])
def admin_favorites_edit(favorite_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    favorite = Favorite.query.get_or_404(favorite_id)
    if request.method == "POST":
        favorite.user_id = request.form.get("user_id", type=int)
        favorite.item_id = request.form.get("item_id", type=int)
        if not favorite.user_id or not favorite.item_id:
            flash("Preencha usuário e item.")
            return render_template("admin_favorite_form.html", username=user.username, favorite=favorite, users=User.query.order_by(User.username).all(), items=Item.query.order_by(Item.id.desc()).all(), action="Editar")
        if Favorite.query.filter(Favorite.user_id == favorite.user_id, Favorite.item_id == favorite.item_id, Favorite.id != favorite.id).first():
            flash("Esse favorito já existe.")
            return render_template("admin_favorite_form.html", username=user.username, favorite=favorite, users=User.query.order_by(User.username).all(), items=Item.query.order_by(Item.id.desc()).all(), action="Editar")
        db.session.commit()
        flash("Favorito atualizado com sucesso.")
        return redirect(url_for("admin_favorites"))
    return render_template("admin_favorite_form.html", username=user.username, favorite=favorite, users=User.query.order_by(User.username).all(), items=Item.query.order_by(Item.id.desc()).all(), action="Editar")


@app.route("/admin/favorites/<int:favorite_id>/delete", methods=["POST"])
def admin_favorites_delete(favorite_id):
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    favorite = Favorite.query.get_or_404(favorite_id)
    db.session.delete(favorite)
    db.session.commit()
    flash("Favorito removido com sucesso.")
    return redirect(url_for("admin_favorites"))


@app.route("/categories")
def categories():
    user = require_login()
    if not user:
        return redirect(url_for("login"))
    categories_list = Category.query.order_by(Category.name).all()
    return render_template("categories.html", username=user.username, categories=categories_list)


@app.route("/relatorio-pdf")
def relatorio_pdf():
    user = require_login()
    if not user:
        return redirect(url_for("login"))

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=40,
        leftMargin=40,
        topMargin=40,
        bottomMargin=40,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("TitleStyle", parent=styles["Title"], fontSize=18, leading=22, spaceAfter=18)
    normal_style = styles["BodyText"]

    elements = []
    elements.append(Paragraph("Relatório do Projeto RBB", title_style))
    elements.append(Paragraph("O sistema foi desenvolvido em Flask com banco de dados em MySQL e funcionalidades de CRUD para usuários, categorias, itens, perguntas e compras.", normal_style))
    elements.append(Spacer(1, 18))

    quantidades = [
        ["Entidade", "Quantidade"],
        ["Usuários", str(User.query.count())],
        ["Categorias", str(Category.query.count())],
        ["Itens", str(Item.query.count())],
        ["Perguntas", str(Question.query.count())],
        ["Compras", str(Purchase.query.count())],
        ["Favoritos", str(Favorite.query.count())],
    ]
    table = Table(quantidades, colWidths=[220, 120])
    table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b6fbf")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 1, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.white]),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ALIGN", (1, 1), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ])
    )
    elements.append(table)
    elements.append(Spacer(1, 18))

    elements.append(Paragraph("Justificativa das ações conforme as aulas:", title_style))
    elements.append(Paragraph("1. O modelo relacional foi estruturado por entidades e relacionamentos, refletindo o MER do projeto e evitando redundância de dados.", normal_style))
    elements.append(Paragraph("2. Os CRUDs foram implementados com Flask-SQLAlchemy, seguindo a abordagem de persistência em banco de dados e manipulação dos registros por meio de classes ORM.", normal_style))
    elements.append(Paragraph("3. A autenticação foi construída com hash de senha e cookies de sessão, demonstrando uso de segurança e controle de acesso para usuários autenticados.", normal_style))
    elements.append(Paragraph("4. O sistema de anúncios, perguntas, respostas e compras segue a lógica de transações e relacionamento entre entidades, conforme os princípios de modelagem apresentados em aula.", normal_style))
    elements.append(Paragraph("5. A migração do armazenamento em JSON para MySQL foi necessária para atender ao requisito da atividade de banco relacional, mantendo integridade e escalabilidade.", normal_style))

    doc.build(elements)
    pdf = buffer.getvalue()
    response = make_response(pdf)
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = 'attachment; filename="relatorio_rbb.pdf"'
    return response


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
