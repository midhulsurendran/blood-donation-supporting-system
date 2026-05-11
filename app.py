import sqlite3
import os
from flask import Flask, render_template, request, redirect, session, url_for, flash

app = Flask(__name__)
app.secret_key = "super_secret_key_for_session"

# -------------------------------------------------------------------------
# 1. DATABASE SETUP & INITIALIZATION
# -------------------------------------------------------------------------
def get_db_connection():
    conn = sqlite3.connect('database.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    
    conn.execute('''CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password TEXT NOT NULL,
                    role TEXT NOT NULL,
                    blood_group TEXT,
                    contact TEXT NOT NULL)''')
    
    # UPDATED: Added address and district columns to the requests table
    conn.execute('''CREATE TABLE IF NOT EXISTS requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    patient_name TEXT NOT NULL,
                    blood_group TEXT NOT NULL,
                    address TEXT NOT NULL,
                    district TEXT NOT NULL,
                    status TEXT DEFAULT 'Pending')''')

    conn.execute('''CREATE TABLE IF NOT EXISTS blood_inventory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    hospital_name TEXT NOT NULL,
                    location TEXT NOT NULL,
                    blood_group TEXT NOT NULL,
                    quantity INTEGER DEFAULT 1)''')
    
    if conn.execute("SELECT count(*) FROM blood_inventory").fetchone()[0] == 0:
        conn.execute("INSERT INTO blood_inventory (hospital_name, location, blood_group, quantity) VALUES (?, ?, ?, ?)",
                     ('City General Hospital', 'Downtown', 'A+', 10))
        conn.execute("INSERT INTO blood_inventory (hospital_name, location, blood_group, quantity) VALUES (?, ?, ?, ?)",
                     ('Red Cross Center', 'North Wing', 'O-', 5))

    conn.execute('''INSERT OR IGNORE INTO users (username, password, role, blood_group, contact) 
                    VALUES (?, ?, ?, ?, ?)''', 
                    ('admin', 'admin123', 'admin', 'N/A', 'Admin Contact'))
    
    conn.commit()
    conn.close()

init_db()

# -------------------------------------------------------------------------
# 2. CORE ROUTES
# -------------------------------------------------------------------------
@app.route('/')
def welcome():
    return render_template('welcome.html')

@app.route('/register/<role>', methods=['GET', 'POST'])
def register(role):
    if role not in ['donor', 'requester']: return redirect(url_for('welcome'))
    if request.method == 'POST':
        try:
            username = request.form['username']
            password = request.form['password']
            blood_group = request.form.get('blood_group', '')
            contact = request.form['contact']
            
            if username.lower() == 'admin':
                flash("You cannot register as 'admin'.", "error")
                return redirect(url_for('register', role=role))

            conn = get_db_connection()
            conn.execute("INSERT INTO users (username, password, role, blood_group, contact) VALUES (?, ?, ?, ?, ?)",
                         (username, password, role, blood_group, contact))
            conn.commit()
            conn.close()
            flash(f"Registered successfully as {role.capitalize()}! Please Login.", "success")
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash("Username already exists! Please try another.", "error")
    return render_template('register.html', reg_role=role)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE username = ? AND password = ?', (username, password)).fetchone()
        conn.close()
        
        if user:
            session['user_id'] = user['id']
            session['role'] = user['role']
            session['username'] = user['username']
            if user['role'] == 'admin': return redirect(url_for('admin_dashboard'))
            elif user['role'] == 'donor': return redirect(url_for('donor_dashboard'))
            elif user['role'] == 'requester': return redirect(url_for('requester_dashboard'))
        else:
            flash("Invalid Credentials. Please try again.", "error")
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully.", "info")
    return redirect(url_for('login'))

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        username = request.form['username']
        contact = request.form['contact']
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE username = ? AND contact = ?', (username, contact)).fetchone()
        conn.close()
        if user:
            session['reset_user_id'] = user['id']
            return redirect(url_for('reset_password'))
        else:
            flash("Details do not match our records.", "error")
    return render_template('forgot_password.html')

@app.route('/reset_password', methods=['GET', 'POST'])
def reset_password():
    if 'reset_user_id' not in session: return redirect(url_for('login'))
    if request.method == 'POST':
        new_password = request.form['new_password']
        user_id = session['reset_user_id']
        conn = get_db_connection()
        conn.execute('UPDATE users SET password = ? WHERE id = ?', (new_password, user_id))
        conn.commit()
        conn.close()
        session.pop('reset_user_id', None)
        flash("Password updated successfully!", "success")
        return redirect(url_for('login'))
    return render_template('reset_password.html')

# -------------------------------------------------------------------------
# 3. DONOR DASHBOARD
# -------------------------------------------------------------------------
@app.route('/donor_dashboard')
def donor_dashboard():
    if session.get('role') != 'donor': return redirect(url_for('welcome'))
    
    conn = get_db_connection()
    inventory = conn.execute("SELECT * FROM blood_inventory ORDER BY blood_group").fetchall()
    
    # UPDATED: Fetch address and district for donors to see
    query = """
        SELECT r.patient_name, r.blood_group, r.address, r.district, r.status, u.contact as requester_contact
        FROM requests r
        JOIN users u ON r.user_id = u.id
        WHERE r.status != 'Rejected'
    """
    active_requests = conn.execute(query).fetchall()
    conn.close()
    return render_template('donor_dashboard.html', user=session['username'], inventory=inventory, requests=active_requests)

# -------------------------------------------------------------------------
# 4. REQUESTER DASHBOARD
# -------------------------------------------------------------------------
@app.route('/requester_dashboard')
def requester_dashboard():
    if session.get('role') != 'requester': return redirect(url_for('welcome'))
    
    user_id = session['user_id']
    conn = get_db_connection()
    my_requests = conn.execute("SELECT * FROM requests WHERE user_id = ?", (user_id,)).fetchall()
    inventory = conn.execute("SELECT * FROM blood_inventory ORDER BY blood_group").fetchall()

    approved_groups = [req['blood_group'] for req in my_requests if req['status'] == 'Approved']
    matched_donors = []
    if approved_groups:
        placeholders = ', '.join(['?'] * len(approved_groups))
        query = f"SELECT * FROM users WHERE role='donor' AND blood_group IN ({placeholders})"
        matched_donors = conn.execute(query, approved_groups).fetchall()

    conn.close()
    return render_template('requester_dashboard.html', user=session['username'], my_requests=my_requests, inventory=inventory, matched_donors=matched_donors)

@app.route('/add_request', methods=['POST'])
def add_request():
    if session.get('role') != 'requester': return redirect(url_for('welcome'))

    user_id = session['user_id']
    patient_name = request.form['patient_name']
    blood_group = request.form['blood_group']
    address = request.form['address']     # NEW
    district = request.form['district']   # NEW

    conn = get_db_connection()
    conn.execute("INSERT INTO requests (user_id, patient_name, blood_group, address, district, status) VALUES (?, ?, ?, ?, ?, ?)",
                 (user_id, patient_name, blood_group, address, district, 'Pending'))
    conn.commit()
    conn.close()
    
    flash("Blood Request Submitted Successfully! Waiting for Admin approval.", "success")
    return redirect(url_for('requester_dashboard'))

# -------------------------------------------------------------------------
# 5. ADMIN DASHBOARD
# -------------------------------------------------------------------------
# -------------------------------------------------------------------------
# 5. ADMIN DASHBOARD (UPDATED)
# -------------------------------------------------------------------------
@app.route('/admin_dashboard', methods=['GET', 'POST'])
def admin_dashboard():
    if session.get('role') != 'admin': return redirect(url_for('welcome'))
    
    conn = get_db_connection()
    
    # 1. Fetch Registered Donors
    donors = conn.execute("SELECT * FROM users WHERE role = 'donor'").fetchall()
    
    # 2. Fetch Registered Requesters
    requesters = conn.execute("SELECT * FROM users WHERE role = 'requester'").fetchall()

    # 3. Fetch All Requests (with address, district, and requester's contact)
    query = """
        SELECT r.id, r.patient_name, r.blood_group, r.address, r.district, r.status, 
               u.username as requester_name, u.contact as requester_contact
        FROM requests r
        JOIN users u ON r.user_id = u.id
    """
    requests_list = conn.execute(query).fetchall()
    
    # 4. Fetch Hospital Inventory
    inventory = conn.execute("SELECT * FROM blood_inventory").fetchall()
    
    conn.close()
    
    return render_template('admin_dashboard.html', 
                           donors=donors, 
                           requesters=requesters, 
                           requests=requests_list, 
                           inventory=inventory)

@app.route('/update_status/<int:request_id>/<action>')
def update_status(request_id, action):
    if session.get('role') != 'admin': return redirect(url_for('welcome'))
    new_status = "Approved" if action == 'approve' else "Rejected"
    conn = get_db_connection()
    conn.execute("UPDATE requests SET status = ? WHERE id = ?", (new_status, request_id))
    conn.commit()
    conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/add_inventory', methods=['POST'])
def add_inventory():
    if session.get('role') != 'admin': return redirect(url_for('welcome'))
    conn = get_db_connection()
    conn.execute("INSERT INTO blood_inventory (hospital_name, location, blood_group, quantity) VALUES (?, ?, ?, ?)",
                 (request.form['hospital_name'], request.form['location'], request.form['blood_group'], request.form['quantity']))
    conn.commit()
    conn.close()
    flash("Hospital Inventory Added Successfully!", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/delete_inventory/<int:id>')
def delete_inventory(id):
    if session.get('role') != 'admin': return redirect(url_for('welcome'))
    conn = get_db_connection()
    conn.execute("DELETE FROM blood_inventory WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    flash("Inventory Entry Removed.", "info")
    return redirect(url_for('admin_dashboard'))

if __name__ == '__main__':
    app.run(debug=True)