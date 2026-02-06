# app.py
from flask import Flask, request, jsonify, render_template, session
import mysql.connector
from mysql.connector import Error
import os
import json
from datetime import datetime, timedelta
import uuid
from dotenv import load_dotenv

load_dotenv()  # Load environment variables

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'supersecretkey123!@#')

# MySQL Configuration
DB_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'user': os.getenv('DB_USER', 'root'),
    'password': os.getenv('DB_PASSWORD', ''),
    'database': os.getenv('DB_NAME', 'attendance_system')
}

def get_db_connection():
    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        return connection
    except Error as e:
        print(f"Error connecting to MySQL: {e}")
        raise

# Initialize database
def init_db():
    try:
        # First create database if it doesn't exist
        connection = mysql.connector.connect(
            host=DB_CONFIG['host'],
            user=DB_CONFIG['user'],
            password=DB_CONFIG['password']
        )
        cursor = connection.cursor()
        
        # Create database if not exists
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DB_CONFIG['database']}")
        cursor.execute(f"USE {DB_CONFIG['database']}")
        
        # Create users table
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id VARCHAR(36) PRIMARY KEY,
            username VARCHAR(255) UNIQUE NOT NULL,
            credential_id VARCHAR(255),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        
        # Create attendance table
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS attendance (
            id VARCHAR(36) PRIMARY KEY,
            user_id VARCHAR(36) NOT NULL,
            marks INT DEFAULT 0,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        ''')
        
        # Create class sessions table
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS class_sessions (
            id INT AUTO_INCREMENT PRIMARY KEY,
            start_time DATETIME NOT NULL,
            is_active BOOLEAN DEFAULT TRUE
        )
        ''')
        
        connection.commit()
    except Error as e:
        print(f"Error initializing database: {e}")
        raise
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

# Routes
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'GET':
        return render_template('register.html')
    
    data = request.json
    user_id = str(uuid.uuid4())
    username = data['username']
    credential_id = data['credentialId']
    
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        
        cursor.execute(
            "INSERT INTO users (id, username, credential_id) VALUES (%s, %s, %s)",
            (user_id, username, credential_id)
        )
        connection.commit()
        return jsonify({"success": True, "message": "User registered successfully"})
    except mysql.connector.IntegrityError:
        return jsonify({"success": False, "message": "Username already exists"}), 400
    except Error as e:
        return jsonify({"success": False, "message": f"Database error: {str(e)}"}), 500
    finally:
        if 'connection' in locals() and connection.is_connected():
            cursor.close()
            connection.close()

@app.route('/mark-attendance', methods=['POST'])
def mark_attendance():
    data = request.json
    credential_id = data['credentialId']
    
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        
        # Find user by credential ID
        cursor.execute("SELECT id, username FROM users WHERE credential_id = %s", (credential_id,))
        user = cursor.fetchone()
        
        if not user:
            return jsonify({"success": False, "message": "User not found"}), 404
        
        # Get the latest active class start time
        cursor.execute("SELECT start_time FROM class_sessions WHERE is_active = TRUE ORDER BY id DESC LIMIT 1")
        class_session = cursor.fetchone()
        if not class_session:
            return jsonify({"success": False, "message": "Class has not started yet."}), 400
        class_start = class_session[0]
        
        now = datetime.now()
        # Attendance logic: 2 marks for coming during class, 1 mark for late coming
        if now <= class_start + timedelta(minutes=30):
            marks = 2  # On time (during class)
        else:
            marks = 1  # Late coming (after 30 minutes)
        
        # Mark attendance with marks
        attendance_id = str(uuid.uuid4())
        cursor.execute(
            "INSERT INTO attendance (id, user_id, marks) VALUES (%s, %s, %s)",
            (attendance_id, user[0], marks)
        )
        connection.commit()
        
        # Get the timestamp of the attendance just marked
        cursor.execute("SELECT timestamp, marks FROM attendance WHERE id = %s", (attendance_id,))
        attendance_record = cursor.fetchone()
        timestamp = attendance_record[0] if attendance_record else now
        marks = attendance_record[1] if attendance_record else marks
        
        return jsonify({
            "success": True, 
            "message": "Attendance marked successfully",
            "username": user[1],
            "timestamp": timestamp.isoformat() if hasattr(timestamp, 'isoformat') else str(timestamp),
            "marks": marks
        })
    except Error as e:
        return jsonify({"success": False, "message": f"Database error: {str(e)}"}), 500
    finally:
        if 'connection' in locals() and connection.is_connected():
            cursor.close()
            connection.close()

@app.route('/attendance-list')
def attendance_list():
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        
        cursor.execute('''
        SELECT u.username, a.timestamp, a.marks
        FROM attendance a
        JOIN users u ON a.user_id = u.id
        ORDER BY a.timestamp DESC
        ''')
        
        attendance_records = cursor.fetchall()
        return render_template('attendance.html', records=attendance_records)
    except Error as e:
        return jsonify({"success": False, "message": f"Database error: {str(e)}"}), 500
    finally:
        if 'connection' in locals() and connection.is_connected():
            cursor.close()
            connection.close()

@app.route('/start-class', methods=['POST'])
def start_class():
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        now = datetime.now()
        # Deactivate any previous session
        cursor.execute("UPDATE class_sessions SET is_active = FALSE WHERE is_active = TRUE")
        # Start new session
        cursor.execute("INSERT INTO class_sessions (start_time, is_active) VALUES (%s, TRUE)", (now,))
        connection.commit()
        # Optionally, store in session for quick access
        session['class_start_time'] = now.strftime('%Y-%m-%d %H:%M:%S')
        return jsonify({"success": True, "start_time": now.strftime('%Y-%m-%d %H:%M:%S')})
    except Error as e:
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        if 'connection' in locals() and connection.is_connected():
            cursor.close()
            connection.close()

@app.route('/current-class-start')
def current_class_start():
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT start_time FROM class_sessions WHERE is_active = TRUE ORDER BY id DESC LIMIT 1")
        class_session = cursor.fetchone()
        if not class_session:
            return jsonify({"active": False})
        return jsonify({"active": True, "start_time": class_session[0].strftime('%Y-%m-%dT%H:%M:%S')})
    except Error as e:
        return jsonify({"active": False, "message": str(e)}), 500
    finally:
        if 'connection' in locals() and connection.is_connected():
            cursor.close()
            connection.close()

@app.route('/end-class', methods=['POST'])
def end_class():
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        # Deactivate any active class session
        cursor.execute("UPDATE class_sessions SET is_active = FALSE WHERE is_active = TRUE")
        connection.commit()
        return jsonify({"success": True, "message": "Class ended."})
    except Error as e:
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        if 'connection' in locals() and connection.is_connected():
            cursor.close()
            connection.close()

if __name__ == '__main__':
    init_db()
    app.run(debug=True, ssl_context='adhoc')  # Using adhoc SSL for WebAuthn