from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from pymongo import MongoClient
from werkzeug.security import generate_password_hash, check_password_hash
import pdfplumber
import json
from datetime import datetime, timedelta
from functools import wraps

# ---------------- APP SETUP ----------------
app = Flask(__name__, template_folder="Front-end")
app.secret_key = "mysecretkey"

# MongoDB setup
client = MongoClient("mongodb://localhost:27017/")
db = client["userDB"]
users = db["users"]
schedules = db["schedules"]  # collection for storing schedules

# ---------------- ADMIN DECORATOR ----------------
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "username" not in session or session.get("role") != "admin":
            flash("⚠️ Admin access only.", "danger")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

# ---------------- AUTH ROUTES ----------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        email = request.form["email"]
        password = request.form["password"]

        if users.find_one({"username": username}):
            flash("⚠️ Username already exists!")
            return redirect(url_for("register"))
        if users.find_one({"email": email}):
            flash("⚠️ Email already registered!")
            return redirect(url_for("register"))

        hashed_pw = generate_password_hash(password)
        users.insert_one({"username": username, "email": email, "password": hashed_pw, "role": "student"})

        flash("✅ Registration successful! Please log in.")
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        user = users.find_one({"username": username})

        if user and check_password_hash(user["password"], password):
            session["username"] = username
            session["role"] = user.get("role", "student")
            flash("✅ Login successful!", "success")

            if session["role"] == "admin":
                return redirect(url_for("admin_dashboard"))
            else:
                return redirect(url_for("home"))
        else:
            flash("❌ Invalid username or password!", "danger")
            return redirect(url_for("login"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.pop("username", None)
    session.pop("role", None)
    flash("👋 You have been logged out.")
    return redirect(url_for("login"))

# ---------------- STUDENT PAGES ----------------
@app.route('/home')
def home():
    if "username" in session:
        return render_template("home.html", username=session["username"])
    else:
        return redirect(url_for("login"))

@app.route("/syllabus")
def syllabus():
    if "username" not in session:
        flash("⚠️ Please log in first.")
        return redirect(url_for("login"))
    return render_template("syllabus.html")

@app.route("/mark")
def mark():
    if "username" not in session:
        flash("⚠️ Please log in first.")
        return redirect(url_for("login"))

    latest_schedule_doc = schedules.find_one(
        {"username": session["username"]},
        sort=[("_id", -1)]
    )

    if not latest_schedule_doc:
        flash("⚠️ No schedule found. Please create a schedule first.")
        return redirect(url_for("syllabus"))

    schedule = latest_schedule_doc.get("schedule", [])
    for entry in schedule:
        if "completed" not in entry:
            entry["completed"] = False

    return render_template("mark.html", schedule=schedule)

@app.route("/save_marks", methods=["POST"])
def save_marks():
    if "username" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json()
    completed_indexes = data.get("completed_indexes", [])

    latest_schedule_doc = schedules.find_one(
        {"username": session["username"]},
        sort=[("_id", -1)]
    )

    if not latest_schedule_doc:
        return jsonify({"error": "No schedule found"}), 400

    schedule = latest_schedule_doc.get("schedule", [])
    for i, entry in enumerate(schedule):
        entry["completed"] = i in completed_indexes

    schedules.update_one(
        {"_id": latest_schedule_doc["_id"]},
        {"$set": {"schedule": schedule}}
    )

    return jsonify({"success": True})

@app.route("/progress")
def progress():
    if "username" not in session:
        flash("⚠️ Please log in first.")
        return redirect(url_for("login"))

    latest_schedule_doc = schedules.find_one(
        {"username": session["username"]},
        sort=[("_id", -1)]
    )

    if not latest_schedule_doc:
        flash("⚠️ No schedule found. Please create a schedule first.")
        return redirect(url_for("syllabus"))

    schedule = latest_schedule_doc.get("schedule", [])
    progress_list = []

    total_units = 0
    completed_units = 0

    for entry in schedule:
        day_units = len(entry["units"])
        day_completed = day_units if entry.get("completed") else 0
        total_units += day_units
        completed_units += day_completed

        progress_list.append({
            "date": entry["date"],
            "day_units": day_units,
            "completed": day_completed,
            "day_progress": round((day_completed / day_units) * 100, 2) if day_units else 0
        })

    overall_progress = round((completed_units / total_units) * 100, 2) if total_units else 0

    return render_template("progress.html", progress_list=progress_list, overall_progress=overall_progress)

# ---------------- SYLLABUS LOGIC ----------------
def extract_text_from_pdf(pdf_file):
    text = ""
    with pdfplumber.open(pdf_file) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
    if not text.strip():
        raise ValueError("No text found in PDF")
    return text

def split_units(text):
    lines = text.split("\n")
    units = []
    current_unit = 1
    for line in lines:
        line = line.strip()
        if line:
            units.append({"unit": f"Unit {current_unit}", "content": line})
            current_unit += 1
    return units

def create_schedule(units, deadline_str):
    try:
        deadline = datetime.strptime(deadline_str, "%Y-%m-%d")
    except:
        deadline = datetime.now() + timedelta(days=7)

    n_units = len(units)
    days_available = max((deadline - datetime.now()).days, 1)
    units_per_day = max(n_units // days_available, 1)

    schedule = []
    day_counter = 0
    for i in range(0, n_units, units_per_day):
        day = datetime.now() + timedelta(days=day_counter)
        schedule.append({
            "date": day.strftime("%Y-%m-%d"),
            "units": units[i:i+units_per_day]
        })
        day_counter += 1
    return schedule

@app.route("/submit_syllabus", methods=["POST"])
def submit_syllabus():
    if "username" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    deadline = request.form.get("deadline")
    entry_type = request.form.get("entryType")
    if not deadline or not entry_type:
        return jsonify({"error": "Deadline or entry type missing"}), 400

    schedule = []

    if entry_type == "upload":
        pdf_file = request.files.get("pdfUpload")
        if not pdf_file:
            return jsonify({"error": "PDF file missing"}), 400
        try:
            text = extract_text_from_pdf(pdf_file)
            units = split_units(text)
            schedule = create_schedule(units, deadline)
        except Exception as e:
            return jsonify({"error": f"PDF processing failed: {str(e)}"}), 400

    elif entry_type == "manual":
        subjects_json = request.form.get("subjects")
        if not subjects_json:
            return jsonify({"error": "Subjects missing"}), 400
        try:
            subjects = json.loads(subjects_json)
        except:
            return jsonify({"error": "Invalid subjects format"}), 400

        units = []
        for subj in subjects:
            for i in range(1, int(subj["units"]) + 1):
                units.append({"unit": f"{subj['name']} - Unit {i}", "content": "manual entry"})
        schedule = create_schedule(units, deadline)

    else:
        return jsonify({"error": "Invalid entry type"}), 400

    schedules.insert_one({
        "username": session["username"],
        "method": entry_type,
        "deadline": deadline,
        "schedule": schedule
    })

    return jsonify({"schedule": schedule})

# ---------------- ADMIN ROUTES ----------------
@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    total_users = users.count_documents({})
    total_schedules = schedules.count_documents({})
    return render_template("admin_dashboard.html", total_users=total_users, total_schedules=total_schedules)

@app.route("/admin/users")
@admin_required
def admin_users():
    all_users = list(users.find({}, {"password": 0}))
    return render_template("admin_users.html", users=all_users)

@app.route("/admin/courses")
@admin_required
def admin_courses():
    all_schedules = list(schedules.find({}, {"_id": 0}))
    return render_template("admin_courses.html", schedules=all_schedules)

# ---------------- ROOT REDIRECT ----------------
@app.route("/")
def index():
    return redirect(url_for("login"))

# ---------------- RUN ----------------
if __name__ == "__main__":
    app.run(debug=True)
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from pymongo import MongoClient
from werkzeug.security import generate_password_hash, check_password_hash
import pdfplumber
import json
from datetime import datetime, timedelta
from functools import wraps

# ---------------- APP SETUP ----------------
app = Flask(__name__, template_folder="Front-end")
app.secret_key = "mysecretkey"

# MongoDB setup
client = MongoClient("mongodb://localhost:27017/")
db = client["userDB"]
users = db["users"]
schedules = db["schedules"]  # collection for storing schedules

# ---------------- ADMIN DECORATOR ----------------
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "username" not in session or session.get("role") != "admin":
            flash("⚠️ Admin access only.", "danger")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

# ---------------- AUTH ROUTES ----------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        email = request.form["email"]
        password = request.form["password"]

        if users.find_one({"username": username}):
            flash("⚠️ Username already exists!")
            return redirect(url_for("register"))
        if users.find_one({"email": email}):
            flash("⚠️ Email already registered!")
            return redirect(url_for("register"))

        hashed_pw = generate_password_hash(password)
        users.insert_one({"username": username, "email": email, "password": hashed_pw, "role": "student"})

        flash("✅ Registration successful! Please log in.")
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        user = users.find_one({"username": username})

        if user and check_password_hash(user["password"], password):
            session["username"] = username
            session["role"] = user.get("role", "student")
            flash("✅ Login successful!", "success")

            if session["role"] == "admin":
                return redirect(url_for("admin_dashboard"))
            else:
                return redirect(url_for("home"))
        else:
            flash("❌ Invalid username or password!", "danger")
            return redirect(url_for("login"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.pop("username", None)
    session.pop("role", None)
    flash("👋 You have been logged out.")
    return redirect(url_for("login"))

# ---------------- STUDENT PAGES ----------------
@app.route('/home')
def home():
    if "username" in session:
        return render_template("home.html", username=session["username"])
    else:
        return redirect(url_for("login"))

@app.route("/syllabus")
def syllabus():
    if "username" not in session:
        flash("⚠️ Please log in first.")
        return redirect(url_for("login"))
    return render_template("syllabus.html")

@app.route("/mark")
def mark():
    if "username" not in session:
        flash("⚠️ Please log in first.")
        return redirect(url_for("login"))

    latest_schedule_doc = schedules.find_one(
        {"username": session["username"]},
        sort=[("_id", -1)]
    )

    if not latest_schedule_doc:
        flash("⚠️ No schedule found. Please create a schedule first.")
        return redirect(url_for("syllabus"))

    schedule = latest_schedule_doc.get("schedule", [])
    for entry in schedule:
        if "completed" not in entry:
            entry["completed"] = False

    return render_template("mark.html", schedule=schedule)

@app.route("/save_marks", methods=["POST"])
def save_marks():
    if "username" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json()
    completed_indexes = data.get("completed_indexes", [])

    latest_schedule_doc = schedules.find_one(
        {"username": session["username"]},
        sort=[("_id", -1)]
    )

    if not latest_schedule_doc:
        return jsonify({"error": "No schedule found"}), 400

    schedule = latest_schedule_doc.get("schedule", [])
    for i, entry in enumerate(schedule):
        entry["completed"] = i in completed_indexes

    schedules.update_one(
        {"_id": latest_schedule_doc["_id"]},
        {"$set": {"schedule": schedule}}
    )

    return jsonify({"success": True})

@app.route("/progress")
def progress():
    if "username" not in session:
        flash("⚠️ Please log in first.")
        return redirect(url_for("login"))

    latest_schedule_doc = schedules.find_one(
        {"username": session["username"]},
        sort=[("_id", -1)]
    )

    if not latest_schedule_doc:
        flash("⚠️ No schedule found. Please create a schedule first.")
        return redirect(url_for("syllabus"))

    schedule = latest_schedule_doc.get("schedule", [])
    progress_list = []

    total_units = 0
    completed_units = 0

    for entry in schedule:
        day_units = len(entry["units"])
        day_completed = day_units if entry.get("completed") else 0
        total_units += day_units
        completed_units += day_completed

        progress_list.append({
            "date": entry["date"],
            "day_units": day_units,
            "completed": day_completed,
            "day_progress": round((day_completed / day_units) * 100, 2) if day_units else 0
        })

    overall_progress = round((completed_units / total_units) * 100, 2) if total_units else 0

    return render_template("progress.html", progress_list=progress_list, overall_progress=overall_progress)

# ---------------- SYLLABUS LOGIC ----------------
def extract_text_from_pdf(pdf_file):
    text = ""
    with pdfplumber.open(pdf_file) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
    if not text.strip():
        raise ValueError("No text found in PDF")
    return text

def split_units(text):
    lines = text.split("\n")
    units = []
    current_unit = 1
    for line in lines:
        line = line.strip()
        if line:
            units.append({"unit": f"Unit {current_unit}", "content": line})
            current_unit += 1
    return units

def create_schedule(units, deadline_str):
    try:
        deadline = datetime.strptime(deadline_str, "%Y-%m-%d")
    except:
        deadline = datetime.now() + timedelta(days=7)

    n_units = len(units)
    days_available = max((deadline - datetime.now()).days, 1)
    units_per_day = max(n_units // days_available, 1)

    schedule = []
    day_counter = 0
    for i in range(0, n_units, units_per_day):
        day = datetime.now() + timedelta(days=day_counter)
        schedule.append({
            "date": day.strftime("%Y-%m-%d"),
            "units": units[i:i+units_per_day]
        })
        day_counter += 1
    return schedule

@app.route("/submit_syllabus", methods=["POST"])
def submit_syllabus():
    if "username" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    deadline = request.form.get("deadline")
    entry_type = request.form.get("entryType")
    if not deadline or not entry_type:
        return jsonify({"error": "Deadline or entry type missing"}), 400

    schedule = []

    if entry_type == "upload":
        pdf_file = request.files.get("pdfUpload")
        if not pdf_file:
            return jsonify({"error": "PDF file missing"}), 400
        try:
            text = extract_text_from_pdf(pdf_file)
            units = split_units(text)
            schedule = create_schedule(units, deadline)
        except Exception as e:
            return jsonify({"error": f"PDF processing failed: {str(e)}"}), 400

    elif entry_type == "manual":
        subjects_json = request.form.get("subjects")
        if not subjects_json:
            return jsonify({"error": "Subjects missing"}), 400
        try:
            subjects = json.loads(subjects_json)
        except:
            return jsonify({"error": "Invalid subjects format"}), 400

        units = []
        for subj in subjects:
            for i in range(1, int(subj["units"]) + 1):
                units.append({"unit": f"{subj['name']} - Unit {i}", "content": "manual entry"})
        schedule = create_schedule(units, deadline)

    else:
        return jsonify({"error": "Invalid entry type"}), 400

    schedules.insert_one({
        "username": session["username"],
        "method": entry_type,
        "deadline": deadline,
        "schedule": schedule
    })

    return jsonify({"schedule": schedule})

# ---------------- ADMIN ROUTES ----------------
@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    total_users = users.count_documents({})
    total_schedules = schedules.count_documents({})
    return render_template("admin_dashboard.html", total_users=total_users, total_schedules=total_schedules)

@app.route("/admin/users")
@admin_required
def admin_users():
    all_users = list(users.find({}, {"password": 0}))
    return render_template("admin_users.html", users=all_users)

@app.route("/admin/courses")
@admin_required
def admin_courses():
    all_schedules = list(schedules.find({}, {"_id": 0}))
    return render_template("admin_courses.html", schedules=all_schedules)

# ---------------- ROOT REDIRECT ----------------
@app.route("/")
def index():
    return redirect(url_for("login"))

# ---------------- RUN ----------------
if __name__ == "__main__":
    app.run(debug=True)
