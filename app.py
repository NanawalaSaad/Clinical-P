from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from datetime import datetime
import json
import os

from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__, template_folder=".")
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(32)

# --- PERMANENT JSON DATABASE SETUP ---
BASE = os.path.dirname(os.path.abspath(__file__))
USERS_FILE = os.path.join(BASE, 'users.json')
PATIENTS_FILE = os.path.join(BASE, 'patients.json')

# Agar database files nahi hain, toh automatically bana dega
if not os.path.exists(USERS_FILE):
    with open(USERS_FILE, 'w') as f:
        json.dump({"demo": generate_password_hash("demo123")}, f) # Default User

if not os.path.exists(PATIENTS_FILE):
    with open(PATIENTS_FILE, 'w') as f:
        json.dump([], f) # Khali patient list

# Helper Functions for Database
def get_users():
    with open(USERS_FILE, 'r') as f: return json.load(f)

def save_user(username, password):
    users = get_users()
    users[username] = generate_password_hash(password)
    with open(USERS_FILE, 'w') as f: json.dump(users, f)

def get_patients():
    with open(PATIENTS_FILE, 'r') as f: return json.load(f)

def save_patient(patient_data):
    patients = get_patients()
    patients.append(patient_data)
    with open(PATIENTS_FILE, 'w') as f: json.dump(patients, f)


@app.before_request
def check_login_status():
    public_routes = ['login', 'signup', 'static']
    if 'user' not in session and request.endpoint not in public_routes:
        return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        users_db = get_users()
        
        if username in users_db and check_password_hash(users_db[username], password or ""):
            session['user'] = username
            return redirect(url_for('home'))
        else:
            error = "Invalid Credentials! Name ya password galat hai."
    return render_template('login.html', error=error)

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        users_db = get_users()
        
        if not username or not password:
            error = "Username aur password dono bharo."
        elif username in users_db:
            error = "User already exists! Login page pe jao."
        else:
            save_user(username, password) # Save to permanent DB
            session['user'] = username
            return redirect(url_for('home'))
    return render_template('signup.html', error=error)

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect(url_for('login'))

@app.route('/')
def home(): return render_template('index.html')

@app.route('/predict_disease')
def predict_disease(): return render_template('predict.html')

@app.route('/patients')
def patients(): 
    # Fetch permanent data from file
    all_patients = [p for p in get_patients() if p['name'] == session['user']]
    return render_template('patients.html', patients=all_patients)

@app.route('/guide')
def guide(): return render_template('guide.html')

@app.route('/contact')
def contact(): return render_template('contact.html')

@app.route('/about')
def about(): return render_template('about.html')

# --- RULE-BASED TRIAGE (ML model nahi hai) ---
LEVELS = ["Low", "Moderate", "High", "EMERGENCY"]
LIMITS = {"age": (1, 120), "bp": (50, 260), "glucose": (30, 700), "cholesterol": (80, 600), "bmi": (10, 80), "creatinine": (0.1, 20)}
SYMPTOMS = {
    "fever_chills": (1, "Possible infection (dengue / malaria / typhoid / flu)", "Fever with chills needs blood tests to find the cause."),
    "cough_breath": (2, "Possible respiratory illness (asthma / bronchitis / pneumonia)", "Cough with breathlessness needs an oxygen level and chest check."),
    "headache_nausea": (1, "Headache with nausea (migraine is one possibility)", "Headache with dizziness should be reviewed if it is new, sudden or repeated."),
    "sad_anxious": (1, "Possible depression / anxiety", "Persistent sadness and poor sleep are worth discussing with a counsellor or doctor."),
}

def assess(v, symptom):
    found = []  # (level, condition, reason)
    if symptom in SYMPTOMS: found.append(SYMPTOMS[symptom])
    if v["bp"] >= 180: found.append((3, "Hypertensive crisis range", f"Systolic BP {v['bp']:g} mmHg is critically high."))
    elif v["bp"] >= 140: found.append((2, "High blood pressure", f"Systolic BP {v['bp']:g} mmHg is above 140."))
    elif v["bp"] < 90: found.append((2, "Low blood pressure", f"Systolic BP {v['bp']:g} mmHg is below 90."))
    if v["glucose"] < 70: found.append((3, "Low blood sugar", f"Glucose {v['glucose']:g} mg/dL is below 70."))
    elif v["glucose"] >= 126: found.append((2, "Diabetes-range fasting glucose", f"Glucose {v['glucose']:g} mg/dL is 126 or more; confirm with a repeat test."))
    elif v["glucose"] >= 100: found.append((1, "Pre-diabetes-range glucose", f"Glucose {v['glucose']:g} mg/dL is 100-125."))
    if v["cholesterol"] >= 240: found.append((2, "High cholesterol", f"Total cholesterol {v['cholesterol']:g} mg/dL."))
    if v["creatinine"] > 1.3: found.append((2, "Possible kidney function problem", f"Creatinine {v['creatinine']:g} mg/dL is raised."))
    if v["bmi"] >= 30: found.append((1, "Obesity-range BMI", f"BMI {v['bmi']:g}."))
    return found

@app.route('/predict_data', methods=['POST'])
def predict_data():
    data = request.get_json(silent=True) or {}
    try:
        v = {k: float(data[k]) for k in LIMITS}
    except (KeyError, TypeError, ValueError):
        return jsonify({'error': 'Saari values number mein bharo.'}), 400
    for k, (lo, hi) in LIMITS.items():
        if not lo <= v[k] <= hi:
            return jsonify({'error': f'{k} {lo} se {hi} ke beech hona chahiye.'}), 400
    found = sorted(assess(v, data.get('symptoms')), key=lambda x: -x[0])
    level = found[0][0] if found else 0
    disease = " + ".join(f[1] for f in found[:3]) or "No warning signs in entered values"
    reasoning = " ".join(f[2] for f in found) or "All entered values are within the screening limits used here."
    action = [
        "Keep a healthy routine and regular check-ups. See a doctor if you feel unwell.",
        "Book a doctor's appointment in the next few days.",
        "See a doctor soon (today or tomorrow). Call 112 if you have chest pain or severe breathlessness.",
        "EMERGENCY: call 112 or go to the nearest hospital now.",
    ][level]
    patients = get_patients()
    save_patient({"id": f"P{len(patients)+1:03d}", "name": session['user'], "age": v['age'], "bp": v['bp'],
                  "disease": disease, "severity": LEVELS[level], "date": datetime.now().strftime("%Y-%m-%d")})
    return jsonify({'disease': disease, 'severity': LEVELS[level], 'action': action, 'reasoning': reasoning})

if __name__ == '__main__':
    app.run()
