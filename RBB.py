from flask import Flask, render_template, request, make_response, redirect, url_for, flash
import os
import json
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import uuid

app = Flask(__name__)
app.secret_key = os.environ.get('RBB_SECRET', 'dev-secret')

DATA_DIR = os.path.join(os.path.dirname(__file__), 'data')
USERS_FILE = os.path.join(DATA_DIR, 'users.json')
ITEMS_FILE = os.path.join(DATA_DIR, 'items.json')
CATEGORIES_FILE = os.path.join(DATA_DIR, 'categories.json')
PURCHASES_FILE = os.path.join(DATA_DIR, 'purchases.json')
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), 'static', 'uploads')


def ensure_data_dir():
    if not os.path.exists(DATA_DIR):
        os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(USERS_FILE):
        with open(USERS_FILE, 'w', encoding='utf-8') as f:
            json.dump({}, f)
    if not os.path.exists(ITEMS_FILE):
        with open(ITEMS_FILE, 'w', encoding='utf-8') as f:
            json.dump([], f)
    if not os.path.exists(CATEGORIES_FILE):
        with open(CATEGORIES_FILE, 'w', encoding='utf-8') as f:
            json.dump(["Eletrônicos", "Moda", "Esportes", "Móveis", "Serviços"], f)
    if not os.path.exists(PURCHASES_FILE):
        with open(PURCHASES_FILE, 'w', encoding='utf-8') as f:
            json.dump([], f)
    if not os.path.exists(UPLOAD_DIR):
        os.makedirs(UPLOAD_DIR, exist_ok=True)


def load_users():
    ensure_data_dir()
    with open(USERS_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_users(users):
    ensure_data_dir()
    with open(USERS_FILE, 'w', encoding='utf-8') as f:
        json.dump(users, f)


def load_items():
    ensure_data_dir()
    with open(ITEMS_FILE, 'r', encoding='utf-8') as f:
        items = json.load(f)
    patched = False
    for item in items:
        if 'id' not in item:
            item['id'] = uuid.uuid4().hex
            patched = True
        item.setdefault('category', 'Outros')
        item.setdefault('price', 0.0)
        item.setdefault('questions', [])
        item.setdefault('sold', False)
        item.setdefault('sold_to', None)
        item.setdefault('sold_at', None)
    if patched:
        save_items(items)
    return items


def save_items(items):
    ensure_data_dir()
    with open(ITEMS_FILE, 'w', encoding='utf-8') as f:
        json.dump(items, f)


def load_categories():
    ensure_data_dir()
    with open(CATEGORIES_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)


def load_purchases():
    ensure_data_dir()
    with open(PURCHASES_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_purchases(purchases):
    ensure_data_dir()
    with open(PURCHASES_FILE, 'w', encoding='utf-8') as f:
        json.dump(purchases, f)


def require_login():
    return request.cookies.get('Ray')


def find_item(item_id):
    for item in load_items():
        if item.get('id') == item_id:
            return item
    return None


def format_purchase(purchase):
    return f"{purchase['title']} - R$ {purchase['price']:.2f} | comprador: {purchase['buyer']} | vendedor: {purchase['seller']} | em {purchase['created_at']}"


@app.route("/")
def index():
    username = request.cookies.get("Ray")
    if username:
        return redirect(url_for('dashboard'))
    return render_template('home.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or not password:
            flash('Preencha usuário e senha')
            return render_template('register.html')
        users = load_users()
        if username in users:
            flash('Usuário já existe')
            return render_template('register.html')
        users[username] = generate_password_hash(password)
        save_users(users)
        resp = make_response(redirect(url_for('dashboard')))
        resp.set_cookie('Ray', username)
        return resp
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        users = load_users()
        pw_hash = users.get(username)
        if pw_hash and check_password_hash(pw_hash, password):
            resp = make_response(redirect(url_for('dashboard')))
            resp.set_cookie('Ray', username)
            return resp
        flash('Usuário ou senha inválidos')
        return render_template('login.html')
    return render_template('login.html')


@app.route('/logout')
def logout():
    resp = make_response(redirect(url_for('index')))
    resp.delete_cookie('Ray')
    return resp


def require_login():
    username = request.cookies.get('Ray')
    return username


@app.route('/add', methods=['GET', 'POST'])
def add_item():
    username = require_login()
    if not username:
        return redirect(url_for('login'))
    categories = load_categories()
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        content = request.form.get('content', '').strip()
        category = request.form.get('category', '')
        price = request.form.get('price', '0').replace(',', '.').strip()
        image_file = request.files.get('image')
        image_url = None
        if image_file and image_file.filename:
            filename = secure_filename(image_file.filename)
            unique_name = f"{uuid.uuid4().hex}_{filename}"
            dest = os.path.join(UPLOAD_DIR, unique_name)
            image_file.save(dest)
            image_url = f"/static/uploads/{unique_name}"
        try:
            price_value = float(price) if price else 0.0
        except ValueError:
            price_value = 0.0
        if not title:
            flash('Título é obrigatório')
        else:
            items = load_items()
            item = {
                'id': uuid.uuid4().hex,
                'title': title,
                'content': content,
                'author': username,
                'category': category or 'Outros',
                'price': price_value,
                'image': image_url,
                'questions': [],
                'sold': False,
                'sold_to': None,
                'sold_at': None
            }
            items.append(item)
            save_items(items)
            return redirect(url_for('items'))
    return render_template('add.html', categories=categories)


@app.route('/items')
def items():
    username = require_login()
    if not username:
        return redirect(url_for('login'))
    items = [item for item in load_items() if not item.get('sold')]
    return render_template('items.html', items=items, username=username)


@app.route('/items/<item_id>')
def item_detail(item_id):
    username = require_login()
    if not username:
        return redirect(url_for('login'))
    item = find_item(item_id)
    if not item:
        flash('Anúncio não encontrado')
        return redirect(url_for('items'))
    return render_template('item.html', item=item, username=username)


@app.route('/items/<item_id>/question', methods=['POST'])
def add_question(item_id):
    username = require_login()
    if not username:
        return redirect(url_for('login'))
    item = find_item(item_id)
    if not item or item.get('sold'):
        flash('Não é possível enviar pergunta para este anúncio')
        return redirect(url_for('item_detail', item_id=item_id))
    text = request.form.get('question', '').strip()
    if not text:
        flash('Pergunta não pode ficar em branco')
        return redirect(url_for('item_detail', item_id=item_id))
    items = load_items()
    for it in items:
        if it['id'] == item_id:
            question = {'id': uuid.uuid4().hex, 'author': username, 'text': text, 'answer': None}
            it.setdefault('questions', []).append(question)
            save_items(items)
            break
    return redirect(url_for('item_detail', item_id=item_id))


@app.route('/items/<item_id>/answer/<question_id>', methods=['POST'])
def answer_question(item_id, question_id):
    username = require_login()
    if not username:
        return redirect(url_for('login'))
    items = load_items()
    for it in items:
        if it['id'] == item_id and it['author'] == username:
            for q in it.get('questions', []):
                if q['id'] == question_id:
                    answer = request.form.get('answer', '').strip()
                    if answer:
                        q['answer'] = answer
                        save_items(items)
                    break
            break
    return redirect(url_for('item_detail', item_id=item_id))


@app.route('/buy/<item_id>', methods=['POST'])
def buy_item(item_id):
    username = require_login()
    if not username:
        return redirect(url_for('login'))
    items = load_items()
    purchases = load_purchases()
    result_message = None
    for it in items:
        if it['id'] == item_id:
            if it['author'] == username:
                result_message = 'Você não pode comprar seu próprio anúncio.'
            elif it.get('sold'):
                result_message = 'Anúncio indisponível: já foi vendido.'
            else:
                it['sold'] = True
                it['sold_to'] = username
                it['sold_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                purchase = {
                    'item_id': it['id'],
                    'title': it['title'],
                    'price': it['price'],
                    'buyer': username,
                    'seller': it['author'],
                    'created_at': it['sold_at']
                }
                purchases.append(purchase)
                save_items(items)
                save_purchases(purchases)
                result_message = 'Compra realizada com sucesso!'
            break
    if result_message is None:
        result_message = 'Anúncio não encontrado.'
    flash(result_message)
    return redirect(url_for('item_detail', item_id=item_id))


@app.route('/dashboard')
def dashboard():
    username = require_login()
    if not username:
        return redirect(url_for('index'))
    items = load_items()
    return render_template('dashboard.html', username=username, items=items)


@app.route('/favorites')
def favorites():
    username = require_login()
    if not username:
        return redirect(url_for('login'))
    favorites_list = []
    return render_template('favorites.html', username=username, favorites=favorites_list)


@app.route('/sales')
def sales():
    username = require_login()
    if not username:
        return redirect(url_for('login'))
    purchases = load_purchases()
    sales_report = [format_purchase(p) for p in purchases if p['seller'] == username]
    return render_template('sales.html', username=username, sales=sales_report)


@app.route('/purchases')
def purchases():
    username = require_login()
    if not username:
        return redirect(url_for('login'))
    purchases_data = load_purchases()
    purchases_report = [format_purchase(p) for p in purchases_data if p['buyer'] == username]
    return render_template('purchases.html', username=username, purchases=purchases_report)


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
