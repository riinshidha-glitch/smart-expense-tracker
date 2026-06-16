from flask import Flask, render_template, request, redirect, url_for, flash, Response
from flask import Flask, render_template, request, redirect, url_for, flash, Response
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import pdfkit
import csv
import io
import os

app = Flask(__name__)
app.config['SECRET_KEY'] = 'my-secret-key-123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///expenses.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'static/profile_pics'

db = SQLAlchemy(app)

login_manager = LoginManager()
login_manager.login_view = 'login' 
login_manager.init_app(app)

# --- MODELS ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    budget_limit = db.Column(db.Float, default=100000.0) 
    expenses = db.relationship('Expense', backref='author', lazy=True)

class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.DateTime, default=datetime.utcnow)    
    category = db.Column(db.String(50), nullable=False, default='General')
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

with app.app_context():
    if not os.path.exists(app.config['UPLOAD_FOLDER']):
        os.makedirs(app.config['UPLOAD_FOLDER'])
    db.create_all()

# --- ROUTES ---

@app.route('/')
@login_required
def index():
    page = request.args.get('page', 1, type=int)
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    category_filter = request.args.get('category')

    query = Expense.query.filter_by(user_id=current_user.id)

    if start_date:
        query = query.filter(Expense.date >= datetime.strptime(start_date, '%Y-%m-%d'))
    if end_date:
        query = query.filter(Expense.date <= datetime.strptime(end_date, '%Y-%m-%d'))
    if category_filter:
        query = query.filter(Expense.category == category_filter)

    pagination = query.order_by(Expense.date.desc()).paginate(page=page, per_page=10)
    expenses = pagination.items

    all_expenses = query.all()
    total = round(sum(exp.amount for exp in all_expenses), 2)
    over_budget = total > current_user.budget_limit
    
    category_data = {}
    for exp in all_expenses:
        category_data[exp.category] = category_data.get(exp.category, 0) + exp.amount

    return render_template('index.html', 
                           expenses=expenses, 
                           pagination=pagination,
                           total=total, 
                           over_budget=over_budget, 
                           budget_limit=current_user.budget_limit,
                           labels=list(category_data.keys()),
                           values=list(category_data.values()))

@app.route('/add', methods=['POST'])
@login_required
def add():
    item = request.form.get('item')
    amount = request.form.get('amount')
    category = request.form.get('category')
    if item and amount:
        new_expense = Expense(item=item, amount=float(amount), category=category, user_id=current_user.id)
        db.session.add(new_expense)
        db.session.commit()
    return redirect(url_for('index'))

@app.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    expense = Expense.query.get_or_404(id)
    if expense.user_id != current_user.id:
        return redirect(url_for('index'))
    if request.method == 'POST':
        expense.item = request.form.get('item')
        expense.amount = float(request.form.get('amount'))
        expense.category = request.form.get('category') # കാറ്റഗറി കൂടി എഡിറ്റ് ചെയ്യാം
        db.session.commit()
        return redirect(url_for('index'))
    
    return render_template('edit.html', expense=expense)

@app.route('/delete/<int:id>')
@login_required
def delete(id):
    expense = Expense.query.get_or_404(id)
    if expense.user_id == current_user.id:
        db.session.delete(expense)
        db.session.commit()
    return redirect(url_for('index'))

@app.route('/export/csv')
@login_required
def export_csv():
    expenses = Expense.query.filter_by(user_id=current_user.id).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Item', 'Category', 'Amount', 'Date'])
    for exp in expenses:
        writer.writerow([exp.item, exp.category, exp.amount, exp.date.strftime('%Y-%m-%d')])
    
    output.seek(0)
    return Response(output, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=expenses.csv"})

@app.route('/delete_all')
@login_required
def delete_all():
    Expense.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    return redirect(url_for('index'))

@app.route('/update_budget', methods=['POST'])
@login_required
def update_budget():
    new_budget = request.form.get('budget') 
    if new_budget:
        current_user.budget_limit = float(new_budget)
        db.session.commit()
    return redirect(url_for('index'))

@app.route('/upload_profile', methods=['POST'])
@login_required
def upload_profile():
    if 'profile_pix' in request.files:
        file = request.files['profile_pix']
        if file.filename != '':
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], 'user_profile.jpg'))
    return redirect(url_for('index'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if not user:
            hashed_pw = generate_password_hash(request.form['password'])
            user = User(username=request.form['username'], password=hashed_pw)
            db.session.add(user)
            db.session.commit()
        
        if check_password_hash(user.password, request.form['password']):
            login_user(user)
            return redirect(url_for('index'))
    return render_template('login.html')

@app.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        username = request.form.get('username')
        new_password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user:
            user.password = generate_password_hash(new_password)
            db.session.commit()
            flash('Password updated successfully! Please login.')
            return redirect(url_for('login'))
        else:
            flash('User not found!')
            
    return render_template('forgot_password.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        if User.query.filter_by(username=username).first():
            flash('Username already exists!')
        else:
            hashed_pw = generate_password_hash(password)
            new_user = User(username=username, password=hashed_pw)
            db.session.add(new_user)
            db.session.commit()
            flash('Account created! Please login.')
            return redirect(url_for('login'))
            
    return render_template('signup.html')

@app.route('/download_pdf')
@login_required
def download_pdf():
    expenses = Expense.query.filter_by(user_id=current_user.id).all()
    total = sum(exp.amount for exp in expenses)
    rendered = render_template('pdf_template.html', expenses=expenses, total=total)

    path_wkhtmltopdf = r'C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe'
    config = pdfkit.configuration(wkhtmltopdf=path_wkhtmltopdf)

    try:
        pdf = pdfkit.from_string(rendered, False, configuration=config)
        return Response(pdf, mimetype="application/pdf", 
                        headers={"Content-Disposition": "attachment; filename=expenses.pdf"})
    except Exception as e:
        return f"PDF Error: {str(e)}"

if __name__ == "__main__":
    app.run(debug=True)