import os
import sqlite3
import qrcode
import io
import base64
from flask import (
    Flask, request, render_template, redirect, url_for,
    session, g, flash, send_from_directory
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# --- App Configuration ---

app = Flask(__name__)
# Set a secret key for session management
app.config['SECRET_KEY'] = 'your-very-secret-key-change-this'
# Set the database name
app.config['DATABASE'] = 'database.db'
# Configure the upload folder
app.config['UPLOAD_FOLDER'] = 'static/uploads'
# Allowed extensions for profile pictures
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif'}

# Ensure the upload folder exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# --- Database Setup ---

def get_db():
    """Get a database connection from the global context."""
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(app.config['DATABASE'])
        # Use Row factory to access columns by name
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    """Close the database connection at the end of the request."""
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    """Initialize the database and create tables if they don't exist."""
    with app.app_context():
        db = get_db()
        cursor = db.cursor()
        
        # Create users table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL
            )
        ''')
        
        # Create profiles table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER UNIQUE NOT NULL,
                bio TEXT,
                theme_color TEXT DEFAULT '#3498db',
                profile_pic TEXT,
                linkedin TEXT,
                facebook TEXT,
                instagram TEXT,
                tiktok TEXT,
                twitter TEXT,
                telegram TEXT,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        db.commit()

# --- Helper Functions ---

def allowed_file(filename):
    """Check if the uploaded file has an allowed extension."""
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

# --- Routes ---

@app.route('/')
def index():
    """Homepage: Shows Sign Up and Login buttons."""
    return render_template('index.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    """Sign Up Page: Handle user registration."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        cursor = db.cursor()
        
        # Check if username already exists
        cursor.execute('SELECT id FROM users WHERE username = ?', (username,))
        if cursor.fetchone():
            flash('Username already exists. Please choose another.', 'error')
            return redirect(url_for('signup'))
        
        # Hash password and insert new user
        hashed_password = generate_password_hash(password)
        cursor.execute('INSERT INTO users (username, password) VALUES (?, ?)',
                       (username, hashed_password))
        db.commit()
        
        flash('Account created successfully! Please log in.', 'success')
        return redirect(url_for('login'))
        
    return render_template('signup.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Login Page: Handle user authentication."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        cursor = db.cursor()
        
        cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
        user = cursor.fetchone()
        
        if user and check_password_hash(user['password'], password):
            # Store user in session
            session['user_id'] = user['id']
            session['username'] = user['username']
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password.', 'error')
            
    return render_template('login.html')

@app.route('/logout')
def logout():
    """Logout: Clear the session."""
    session.clear()
    return redirect(url_for('index'))

@app.route('/dashboard', methods=['GET', 'POST'])
def dashboard():
    """Dashboard: User profile customization."""
    # Protect the route
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    db = get_db()
    
    if request.method == 'POST':
        # Get data from form
        bio = request.form['bio']
        theme_color = request.form['theme_color']
        linkedin = request.form['linkedin']
        facebook = request.form['facebook']
        instagram = request.form['instagram']
        tiktok = request.form['tiktok']
        twitter = request.form['twitter']
        telegram = request.form['telegram']
        
        profile_pic_filename = None
        
        # Handle file upload
        if 'profile_pic' in request.files:
            file = request.files['profile_pic']
            if file and file.filename and allowed_file(file.filename):
                # Secure filename and add user_id prefix to make it unique
                filename = secure_filename(file.filename)
                profile_pic_filename = f"{user_id}_{filename}"
                file_path = os.path.join(app.config['UPLOAD_FOLDER'], profile_pic_filename)
                file.save(file_path)

        # Use UPSERT (INSERT OR REPLACE) logic
        cursor = db.cursor()
        
        # Get current pic filename if a new one isn't uploaded
        if not profile_pic_filename:
            cursor.execute('SELECT profile_pic FROM profiles WHERE user_id = ?', (user_id,))
            current_profile = cursor.fetchone()
            if current_profile:
                profile_pic_filename = current_profile['profile_pic']

        # This will INSERT a new row or UPDATE the existing row if user_id conflicts.
        cursor.execute('''
            INSERT INTO profiles (
                user_id, bio, theme_color, profile_pic, linkedin, facebook, 
                instagram, tiktok, twitter, telegram
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                bio = excluded.bio,
                theme_color = excluded.theme_color,
                profile_pic = excluded.profile_pic,
                linkedin = excluded.linkedin,
                facebook = excluded.facebook,
                instagram = excluded.instagram,
                tiktok = excluded.tiktok,
                twitter = excluded.twitter,
                telegram = excluded.telegram
        ''', (user_id, bio, theme_color, profile_pic_filename, linkedin, facebook,
              instagram, tiktok, twitter, telegram))
        
        db.commit()
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('dashboard'))

    # GET Request: Fetch existing data
    cursor = db.cursor()
    cursor.execute('SELECT * FROM profiles WHERE user_id = ?', (user_id,))
    profile_data = cursor.fetchone()
    
    # Generate public URL and QR code
    public_url = url_for('public_profile', username=session['username'], _external=True)
    
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(public_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    
    # Save QR code to a bytes buffer and encode as Base64
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    qr_img_base64 = base64.b64encode(buf.getvalue()).decode('utf-8')

    return render_template(
        'dashboard.html',
        profile=profile_data,
        public_url=public_url,
        qr_code=qr_img_base64
    )

@app.route('/u/<username>')
def public_profile(username):
    """Public Profile Page: Displays the user's links."""
    db = get_db()
    cursor = db.cursor()
    
    # Join users and profiles tables to get profile data by username
    cursor.execute('''
        SELECT p.*, u.username 
        FROM profiles p
        JOIN users u ON p.user_id = u.id
        WHERE u.username = ?
    ''', (username,))
    
    profile_data = cursor.fetchone()
    
    if not profile_data:
        return "Profile not found", 404
        
    return render_template('profile.html', profile=profile_data)

# --- Run the App ---

if __name__ == '__main__':
    # Initialize the database on first run
    init_db()
    # Run the app
    app.run(debug=True)