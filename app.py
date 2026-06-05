from flask import Flask, render_template, request, redirect, session, flash, send_file
from pymongo import MongoClient, errors
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from bson.objectid import ObjectId
from datetime import datetime, timedelta
import os
from functools import wraps

app = Flask(__name__)
app.secret_key = "simple-secret-key-change-in-production"
app.permanent_session_lifetime = timedelta(days=1)

# Configuration
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'xls', 'xlsx', 'txt', 'jpg', 'jpeg', 'png'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB

# Create upload folder safely
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# MongoDB Connection (with error safety)
try:
    client = MongoClient('mongodb://localhost:27017/')
    db = client['document_app']
    users = db['users']
    documents = db['documents']
    grades = db['grades']
    users.create_index('email', unique=True)
    print("✅ Connected to MongoDB")
except Exception as e:
    print("❌ MongoDB Connection Error:", e)

# ---------------- Helper Functions ----------------
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login first', 'error')
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def get_current_user():
    """Safe user fetch to prevent ObjectId crash"""
    try:
        return users.find_one({'_id': ObjectId(session['user_id'])})
    except:
        session.clear()
        return None

# ---------------- Routes ----------------
@app.route('/')
def home():
    if 'user_id' in session:
        return redirect('/dashboard')
    return render_template('index.html')


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        try:
            username = request.form.get('username', '').strip()
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '')

            if not username or not email or not password:
                flash('All fields are required', 'error')
                return redirect('/signup')

            if users.find_one({'email': email}):
                flash('Email already registered', 'error')
                return redirect('/signup')

            user = {
                'username': username,
                'email': email,
                'password': generate_password_hash(password),
                'full_name': '',
                'created_at': datetime.utcnow()
            }

            result = users.insert_one(user)

            # Create default grades with sample values
            grades.insert_one({
                'user_id': str(result.inserted_id),
                'math': 85,
                'science': 78,
                'english': 92,
                'history': 88
            })

            flash('Registration successful! Please login', 'success')
            return redirect('/login')

        except errors.DuplicateKeyError:
            flash('Email already exists', 'error')
            return redirect('/signup')
        except Exception as e:
            print("Signup Error:", e)
            flash('Something went wrong during signup', 'error')
            return redirect('/signup')

    return render_template('signup.html')


@app.route('/change-password', methods=['POST'])
@login_required
def change_password():
    try:
        current = request.form.get('current_password', '')
        new = request.form.get('new_password', '')
        confirm = request.form.get('confirm_password', '')
        
        if new != confirm:
            flash('New passwords do not match', 'error')
            return redirect('/profile')
        
        if len(new) < 4:
            flash('Password must be at least 4 characters', 'error')
            return redirect('/profile')
        
        user = users.find_one({'_id': ObjectId(session['user_id'])})
        
        if not check_password_hash(user['password'], current):
            flash('Current password is incorrect', 'error')
            return redirect('/profile')
        
        users.update_one(
            {'_id': ObjectId(session['user_id'])},
            {'$set': {'password': generate_password_hash(new)}}
        )
        
        flash('Password changed successfully', 'success')
        return redirect('/profile')
        
    except Exception as e:
        print("Change Password Error:", e)
        flash('Error changing password', 'error')
        return redirect('/profile')



@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        try:
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '')

            user = users.find_one({'email': email})

            if user and check_password_hash(user['password'], password):
                session.permanent = True
                session['user_id'] = str(user['_id'])
                session['username'] = user['username']
                flash(f'Welcome back, {user["username"]}!', 'success')
                return redirect('/dashboard')

            flash('Invalid email or password', 'error')
            return redirect('/login')

        except Exception as e:
            print("Login Error:", e)
            flash('Login failed', 'error')
            return redirect('/login')

    return render_template('login.html')


@app.route('/dashboard')
@login_required
def dashboard():
    try:
        user = get_current_user()
        if not user:
            return redirect('/login')

        user_docs = list(
            documents.find({'user_id': session['user_id']})
            .sort('uploaded_at', -1)
            .limit(5)
        )

        grade = grades.find_one({'user_id': session['user_id']})
        if not grade:
            grade = {
                'user_id': session['user_id'],
                'math': 85,
                'science': 78,
                'english': 92,
                'history': 88
            }
            grades.insert_one(grade)

        return render_template('dashboard.html', user=user, documents=user_docs, grade=grade)

    except Exception as e:
        print("Dashboard Error:", e)
        flash('Error loading dashboard', 'error')
        return redirect('/login')


# ✅ GRADES ROUTE - View-only grades page
@app.route('/grades')
@login_required
def view_grades():
    try:
        user = get_current_user()
        if not user:
            return redirect('/login')
        
        # Try to find existing grades
        grade = grades.find_one({'user_id': session['user_id']})
        
        # If no grades exist, create sample grades
        if not grade:
            grade = {
                'user_id': session['user_id'],
                'math': 85,
                'science': 78,
                'english': 92,
                'history': 88
            }
            grades.insert_one(grade)
        
        return render_template('grades.html', user=user, grade=grade)
    
    except Exception as e:
        print("Grades Error:", e)
        flash('Error loading grades', 'error')
        return redirect('/dashboard')


@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    try:
        user = get_current_user()
        if not user:
            return redirect('/login')

        if request.method == 'POST':
            full_name = request.form.get('full_name', '').strip()
            username = request.form.get('username', '').strip()

            users.update_one(
                {'_id': ObjectId(session['user_id'])},
                {'$set': {'full_name': full_name, 'username': username}}
            )

            session['username'] = username
            flash('Profile updated', 'success')
            return redirect('/profile')

        return render_template('profile.html', user=user)

    except Exception as e:
        print("Profile Error:", e)
        flash('Error updating profile', 'error')
        return redirect('/dashboard')


@app.route('/documents')
@login_required
def list_documents():
    try:
        user_docs = list(
            documents.find({'user_id': session['user_id']})
            .sort('uploaded_at', -1)
        )
        return render_template('documents.html', documents=user_docs)
    except Exception as e:
        print("Documents Error:", e)
        flash('Error loading documents', 'error')
        return redirect('/dashboard')


@app.route('/upload', methods=['POST'])
@login_required
def upload():
    try:
        if 'file' not in request.files:
            flash('No file selected', 'error')
            return redirect('/documents')

        file = request.files['file']
        title = request.form.get('title', '').strip()

        if file.filename == '' or not title:
            flash('File and title are required', 'error')
            return redirect('/documents')

        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)

            user_folder = os.path.join(UPLOAD_FOLDER, session['user_id'])
            os.makedirs(user_folder, exist_ok=True)

            timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
            saved_name = f"{timestamp}_{filename}"
            file_path = os.path.join(user_folder, saved_name)
            file.save(file_path)

            size = os.path.getsize(file_path)
            if size < 1024:
                size_display = f"{size} B"
            elif size < 1024*1024:
                size_display = f"{size/1024:.1f} KB"
            else:
                size_display = f"{size/(1024*1024):.1f} MB"

            documents.insert_one({
                'user_id': session['user_id'],
                'title': title,
                'filename': filename,
                'saved_name': saved_name,
                'file_path': file_path,
                'size': size_display,
                'uploaded_at': datetime.utcnow()
            })

            flash('File uploaded successfully', 'success')
        else:
            flash('File type not allowed. Allowed: PDF, Word, Excel, Images', 'error')

        return redirect('/documents')

    except Exception as e:
        print("Upload Error:", e)
        flash('Upload failed', 'error')
        return redirect('/documents')


@app.route('/download/<doc_id>')
@login_required
def download(doc_id):
    try:
        doc = documents.find_one({
            '_id': ObjectId(doc_id),
            'user_id': session['user_id']
        })

        if not doc or not os.path.exists(doc['file_path']):
            flash('Document not found', 'error')
            return redirect('/documents')

        return send_file(doc['file_path'], as_attachment=True, download_name=doc['filename'])

    except Exception as e:
        print("Download Error:", e)
        flash('Download failed', 'error')
        return redirect('/documents')


@app.route('/delete/<doc_id>')
@login_required
def delete(doc_id):
    try:
        doc = documents.find_one({
            '_id': ObjectId(doc_id),
            'user_id': session['user_id']
        })

        if not doc:
            flash('Document not found', 'error')
            return redirect('/documents')

        if os.path.exists(doc['file_path']):
            os.remove(doc['file_path'])

        documents.delete_one({'_id': ObjectId(doc_id)})
        flash('Document deleted', 'success')
        return redirect('/documents')

    except Exception as e:
        print("Delete Error:", e)
        flash('Delete failed', 'error')
        return redirect('/documents')


@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully', 'info')
    return redirect('/')


# Global Error Handler (Prevents Internal Server Error Page)
@app.errorhandler(500)
def internal_error(error):
    print("Internal Server Error:", error)
    flash("Something went wrong. Please try again.", "error")
    return redirect('/')

if __name__ == '__main__':
    app.run(debug=True)