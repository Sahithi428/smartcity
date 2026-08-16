import os, uuid, re
from datetime import datetime
from functools import wraps
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
import mysql.connector
from mysql.connector import Error
from PIL import Image

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-me")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": os.getenv("MYSQL_PASSWORD", ""),
    "database": os.getenv("MYSQL_DATABASE", "smart_city"),
}

def db():
    return mysql.connector.connect(**DB_CONFIG)

def query(sql, params=(), fetchone=False, commit=False):
    conn = db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        if commit:
            conn.commit()
            return cur.lastrowid
        return cur.fetchone() if fetchone else cur.fetchall()
    finally:
        cur.close()
        conn.close()

def execute_many(sql, rows):
    conn = db()
    cur = conn.cursor()
    try:
        cur.executemany(sql, rows)
        conn.commit()
    finally:
        cur.close()
        conn.close()

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "warning")
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper

def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                flash("You are not authorized to access that page.", "danger")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def save_image(file):
    if not file or not file.filename or not allowed_file(file.filename):
        return None
    ext = file.filename.rsplit(".", 1)[1].lower()
    name = f"{uuid.uuid4().hex}.{ext}"
    path = UPLOAD_DIR / secure_filename(name)
    file.save(path)
    try:
        with Image.open(path) as img:
            img.verify()
    except Exception:
        path.unlink(missing_ok=True)
        return None
    return name

def classify_complaint(text):
    t = text.lower()
    rules = {
        "Garbage": ["garbage","waste","trash","litter","dustbin","dirty","sanitation"],
        "Roads": ["pothole","road","street","asphalt","traffic","crack","damaged road"],
        "Electricity": ["streetlight","street light","electric","electricity","lamp","power"],
        "Water": ["water","leak","leakage","pipe","drain","sewage","flood"],
        "Public Works": ["park","footpath","sidewalk","building","public toilet","infrastructure"]
    }
    scores = {k: sum(1 for word in v if word in t) for k,v in rules.items()}
    category = max(scores, key=scores.get)
    if scores[category] == 0:
        category = "Public Works"
    priority = "Medium"
    critical_words = ["hospital","school","accident","flooding","burst","dangerous","fire","open manhole"]
    high_words = ["major","large","severe","urgent","blocked","overflow"]
    if any(w in t for w in critical_words):
        priority = "Critical"
    elif any(w in t for w in high_words):
        priority = "High"
    elif len(t) < 40:
        priority = "Low"
    return category, priority

def department_id_for(category):
    row = query("SELECT id FROM departments WHERE name=%s", (category,), True)
    if row:
        return row["id"]
    return query("SELECT id FROM departments WHERE name='Public Works'", fetchone=True)["id"]

def notify(user_id, title, message, complaint_id=None):
    query("""INSERT INTO notifications(user_id,complaint_id,title,message)
             VALUES(%s,%s,%s,%s)""", (user_id, complaint_id, title, message), commit=True)

@app.context_processor
def inject_globals():
    count = 0
    if session.get("user_id"):
        row = query("SELECT COUNT(*) c FROM notifications WHERE user_id=%s AND is_read=0",
                    (session["user_id"],), True)
        count = row["c"]
    return {"notification_count": count, "current_year": datetime.now().year}

@app.route("/")
def index():
    stats = query("""SELECT
        COUNT(*) total,
        SUM(status='Resolved') resolved,
        SUM(status IN ('Submitted','Under Review','Assigned','In Progress','Reopened')) active
        FROM complaints""", fetchone=True)
    stats = stats or {"total":0,"resolved":0,"active":0}
    return render_template("index.html", stats=stats)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name","").strip()
        email = request.form.get("email","").strip().lower()
        phone = request.form.get("phone","").strip()
        password = request.form.get("password","")
        confirm = request.form.get("confirm_password","")
        if not name or not email or len(password) < 8:
            flash("Name, valid email and password of at least 8 characters are required.", "danger")
            return render_template("auth/register.html")
        if password != confirm:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register.html")
        try:
            query("""INSERT INTO users(name,email,password,phone,role)
                     VALUES(%s,%s,%s,%s,'citizen')""",
                  (name,email,generate_password_hash(password),phone), commit=True)
            flash("Registration successful. Please log in.", "success")
            return redirect(url_for("login"))
        except Error as e:
            if "Duplicate" in str(e):
                flash("Email is already registered.", "danger")
            else:
                flash("Registration failed. Check your database connection.", "danger")
    return render_template("auth/register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        user = query("SELECT * FROM users WHERE email=%s AND is_active=1", (email,), True)
        if user and check_password_hash(user["password"], password):
            session.clear()
            session.update(user_id=user["id"], name=user["name"], role=user["role"], email=user["email"])
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "danger")
    return render_template("auth/login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))

@app.route("/dashboard")
@login_required
def dashboard():
    if session["role"] == "admin":
        return redirect(url_for("admin_dashboard"))
    if session["role"] == "officer":
        return redirect(url_for("officer_dashboard"))
    return redirect(url_for("citizen_dashboard"))

@app.route("/citizen")
@role_required("citizen")
def citizen_dashboard():
    uid = session["user_id"]
    stats = query("""SELECT
        COUNT(*) total,
        SUM(status IN ('Submitted','Under Review','Assigned','In Progress','Reopened')) pending,
        SUM(status='Resolved') resolved
        FROM complaints WHERE user_id=%s""", (uid,), True)
    complaints = query("""SELECT c.*, d.name department FROM complaints c
                          LEFT JOIN departments d ON d.id=c.department_id
                          WHERE c.user_id=%s ORDER BY c.created_at DESC LIMIT 8""", (uid,))
    return render_template("citizen/dashboard.html", stats=stats, complaints=complaints)

@app.route("/complaints")
@login_required
def complaints():
    uid, role = session["user_id"], session["role"]
    q = request.args.get("q","").strip()
    status = request.args.get("status","")
    category = request.args.get("category","")
    page = max(int(request.args.get("page",1)),1)
    per_page = 10
    where, params = [], []
    if role == "citizen":
        where.append("c.user_id=%s"); params.append(uid)
    elif role == "officer":
        where.append("""EXISTS (SELECT 1 FROM officer_assignments oa
                         WHERE oa.complaint_id=c.id AND oa.officer_id=%s)"""); params.append(uid)
    if q:
        where.append("(c.title LIKE %s OR c.description LIKE %s OR c.id LIKE %s)")
        params += [f"%{q}%",f"%{q}%",f"%{q}%"]
    if status:
        where.append("c.status=%s"); params.append(status)
    if category:
        where.append("c.category=%s"); params.append(category)
    clause = " WHERE " + " AND ".join(where) if where else ""
    total = query(f"SELECT COUNT(*) c FROM complaints c{clause}", tuple(params), True)["c"]
    offset = (page-1)*per_page
    rows = query(f"""SELECT c.*, d.name department, u.name citizen
                     FROM complaints c
                     LEFT JOIN departments d ON d.id=c.department_id
                     JOIN users u ON u.id=c.user_id
                     {clause} ORDER BY c.created_at DESC LIMIT %s OFFSET %s""",
                 tuple(params+[per_page,offset]))
    return render_template("citizen/complaints.html" if role=="citizen" else
                           ("officer/complaints.html" if role=="officer" else "admin/complaints.html"),
                           complaints=rows, page=page,
                           pages=max((total+per_page-1)//per_page,1),
                           q=q,status=status,category=category)

@app.route("/complaint/new", methods=["GET","POST"])
@role_required("citizen")
def new_complaint():
    if request.method == "POST":
        title = request.form.get("title","").strip()
        description = request.form.get("description","").strip()
        address = request.form.get("address","").strip()
        try:
            lat = float(request.form.get("latitude")) if request.form.get("latitude") else None
            lng = float(request.form.get("longitude")) if request.form.get("longitude") else None
        except ValueError:
            lat = lng = None
        if not title or not description:
            flash("Title and description are required.", "danger")
            return render_template("citizen/create_complaint.html")
        category, priority = classify_complaint(title+" "+description)
        manual_category = request.form.get("category","").strip()
        if manual_category:
            category = manual_category
        dept_id = department_id_for(category)
        cid = query("""INSERT INTO complaints
            (user_id,department_id,title,description,category,priority,latitude,longitude,address)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (session["user_id"],dept_id,title,description,category,priority,lat,lng,address), commit=True)
        for f in request.files.getlist("images"):
            name = save_image(f)
            if name:
                query("""INSERT INTO complaint_images(complaint_id,image_path,image_type)
                         VALUES(%s,%s,'evidence')""", (cid,name), commit=True)
        query("""INSERT INTO complaint_updates(complaint_id,updated_by,old_status,new_status,comment)
                 VALUES(%s,%s,%s,%s,%s)""",
              (cid,session["user_id"],None,"Submitted","Complaint created"), commit=True)
        notify(session["user_id"],"Complaint submitted",
               f"Complaint #{cid} was submitted successfully.",cid)
        flash(f"Complaint #{cid} submitted. Suggested category: {category}, priority: {priority}.", "success")
        return redirect(url_for("complaint_detail", complaint_id=cid))
    return render_template("citizen/create_complaint.html")

@app.route("/complaint/<int:complaint_id>")
@login_required
def complaint_detail(complaint_id):
    c = query("""SELECT c.*, d.name department, u.name citizen
                 FROM complaints c JOIN users u ON u.id=c.user_id
                 LEFT JOIN departments d ON d.id=c.department_id
                 WHERE c.id=%s""",(complaint_id,),True)
    if not c:
        return "Complaint not found",404
    role=session["role"]
    allowed = role in ("admin","officer") or c["user_id"]==session["user_id"]
    if role=="officer":
        allowed = bool(query("""SELECT id FROM officer_assignments
                                WHERE complaint_id=%s AND officer_id=%s""",
                             (complaint_id,session["user_id"]),True))
    if not allowed:
        return "Unauthorized",403
    images=query("SELECT * FROM complaint_images WHERE complaint_id=%s ORDER BY uploaded_at",(complaint_id,))
    updates=query("""SELECT cu.*,u.name updater FROM complaint_updates cu
                     JOIN users u ON u.id=cu.updated_by
                     WHERE complaint_id=%s ORDER BY cu.created_at""",(complaint_id,))
    officers=query("""SELECT id,name,email FROM users WHERE role='officer' AND is_active=1 ORDER BY name""")
    feedback=query("SELECT * FROM feedback WHERE complaint_id=%s",(complaint_id,),True)
    return render_template("complaint_detail.html",c=c,images=images,updates=updates,
                           officers=officers,feedback=feedback)

@app.route("/admin")
@role_required("admin")
def admin_dashboard():
    stats=query("""SELECT COUNT(*) total,
        SUM(status='Submitted') submitted,
        SUM(status='In Progress') progress,
        SUM(status='Resolved') resolved,
        SUM(priority IN ('High','Critical')) urgent FROM complaints""",fetchone=True)
    category=query("SELECT category name,COUNT(*) value FROM complaints GROUP BY category ORDER BY value DESC")
    status=query("SELECT status name,COUNT(*) value FROM complaints GROUP BY status ORDER BY value DESC")
    recent=query("""SELECT c.*,u.name citizen,d.name department FROM complaints c
                    JOIN users u ON u.id=c.user_id LEFT JOIN departments d ON d.id=c.department_id
                    ORDER BY c.created_at DESC LIMIT 10""")
    officers=query("SELECT id,name,email FROM users WHERE role='officer' AND is_active=1 ORDER BY name")
    return render_template("admin/dashboard.html",stats=stats,category=category,status=status,
                           recent=recent,officers=officers)

@app.route("/admin/complaint/<int:complaint_id>/update",methods=["POST"])
@role_required("admin","officer")
def update_complaint(complaint_id):
    c=query("SELECT * FROM complaints WHERE id=%s",(complaint_id,),True)
    if not c: return "Not found",404
    if session["role"]=="officer" and not query("""SELECT id FROM officer_assignments
        WHERE complaint_id=%s AND officer_id=%s""",(complaint_id,session["user_id"]),True):
        return "Unauthorized",403
    new_status=request.form.get("status")
    comment=request.form.get("comment","").strip()
    allowed={"Submitted","Under Review","Assigned","In Progress","Resolved","Rejected","Reopened"}
    if new_status not in allowed:
        flash("Invalid status.","danger"); return redirect(url_for("complaint_detail",complaint_id=complaint_id))
    query("""UPDATE complaints SET status=%s WHERE id=%s""",(new_status,complaint_id),commit=True)
    query("""INSERT INTO complaint_updates(complaint_id,updated_by,old_status,new_status,comment)
             VALUES(%s,%s,%s,%s,%s)""",(complaint_id,session["user_id"],c["status"],new_status,comment),commit=True)
    notify(c["user_id"],"Complaint updated",f"Complaint #{complaint_id} is now {new_status}.",complaint_id)
    flash("Complaint status updated.","success")
    return redirect(url_for("complaint_detail",complaint_id=complaint_id))

@app.route("/admin/complaint/<int:complaint_id>/assign",methods=["POST"])
@role_required("admin")
def assign_officer(complaint_id):
    officer_id=request.form.get("officer_id")
    if not officer_id:
        flash("Select an officer.","danger")
        return redirect(url_for("complaint_detail",complaint_id=complaint_id))
    c=query("SELECT * FROM complaints WHERE id=%s",(complaint_id,),True)
    query("""INSERT INTO officer_assignments(complaint_id,officer_id,assigned_by)
             VALUES(%s,%s,%s)""",(complaint_id,officer_id,session["user_id"]),commit=True)
    query("UPDATE complaints SET status='Assigned' WHERE id=%s",(complaint_id,),commit=True)
    query("""INSERT INTO complaint_updates(complaint_id,updated_by,old_status,new_status,comment)
             VALUES(%s,%s,%s,%s,%s)""",(complaint_id,session["user_id"],c["status"],"Assigned","Officer assigned"),commit=True)
    notify(int(officer_id),"New complaint assigned",f"Complaint #{complaint_id} has been assigned to you.",complaint_id)
    notify(c["user_id"],"Complaint assigned",f"Complaint #{complaint_id} has been assigned to an officer.",complaint_id)
    flash("Officer assigned successfully.","success")
    return redirect(url_for("complaint_detail",complaint_id=complaint_id))

@app.route("/complaint/<int:complaint_id>/delete",methods=["POST"])
@login_required
def delete_complaint(complaint_id):
    c=query("SELECT * FROM complaints WHERE id=%s",(complaint_id,),True)
    if not c:
        flash("Complaint not found.","danger")
        return redirect(url_for("complaints"))
    
    # Authorization check
    is_admin=session["role"]=="admin"
    is_creator=c["user_id"]==session["user_id"]
    
    if not (is_admin or is_creator):
        flash("You are not authorized to delete this complaint.","danger")
        return redirect(url_for("complaint_detail",complaint_id=complaint_id))
    
    # Prevent deletion if complaint is in progress
    if c["status"] in ("Assigned","In Progress"):
        flash("Cannot delete complaints that are assigned or in progress.","danger")
        return redirect(url_for("complaint_detail",complaint_id=complaint_id))
    
    # Delete related records
    query("DELETE FROM feedback WHERE complaint_id=%s",(complaint_id,),commit=True)
    query("DELETE FROM complaint_images WHERE complaint_id=%s",(complaint_id,),commit=True)
    query("DELETE FROM officer_assignments WHERE complaint_id=%s",(complaint_id,),commit=True)
    query("DELETE FROM complaint_updates WHERE complaint_id=%s",(complaint_id,),commit=True)
    query("DELETE FROM notifications WHERE complaint_id=%s",(complaint_id,),commit=True)
    query("DELETE FROM complaints WHERE id=%s",(complaint_id,),commit=True)
    
    flash(f"Complaint #{complaint_id} has been deleted.","success")
    return redirect(url_for("complaints"))

@app.route("/officer")
@role_required("officer")
def officer_dashboard():
    oid=session["user_id"]
    stats=query("""SELECT COUNT(*) total,
        SUM(c.status='In Progress') progress,
        SUM(c.status='Resolved') resolved
        FROM complaints c JOIN officer_assignments oa ON oa.complaint_id=c.id
        WHERE oa.officer_id=%s""",(oid,),True)
    rows=query("""SELECT c.*,d.name department FROM complaints c
                  LEFT JOIN departments d ON d.id=c.department_id
                  JOIN officer_assignments oa ON oa.complaint_id=c.id
                  WHERE oa.officer_id=%s ORDER BY c.created_at DESC LIMIT 10""",(oid,))
    return render_template("officer/dashboard.html",stats=stats,complaints=rows)

@app.route("/notifications")
@login_required
def notifications():
    rows=query("SELECT * FROM notifications WHERE user_id=%s ORDER BY created_at DESC LIMIT 50",(session["user_id"],))
    query("UPDATE notifications SET is_read=1 WHERE user_id=%s",(session["user_id"],),commit=True)
    return render_template("notifications.html",notifications=rows)

@app.route("/complaint/<int:complaint_id>/feedback",methods=["POST"])
@role_required("citizen")
def feedback(complaint_id):
    c=query("SELECT * FROM complaints WHERE id=%s",(complaint_id,),True)
    if not c or c["user_id"]!=session["user_id"] or c["status"]!="Resolved":
        return "Not allowed",403
    rating=max(1,min(5,int(request.form.get("rating",5))))
    comment=request.form.get("comment","").strip()
    try:
        query("""INSERT INTO feedback(complaint_id,user_id,rating,comment)
                 VALUES(%s,%s,%s,%s)""",(complaint_id,session["user_id"],rating,comment),commit=True)
        flash("Thank you for your feedback.","success")
    except Error:
        flash("Feedback has already been submitted.","warning")
    return redirect(url_for("complaint_detail",complaint_id=complaint_id))

@app.route("/api/map")
@login_required
def api_map():
    rows=query("""SELECT id,title,category,priority,status,latitude,longitude
                  FROM complaints WHERE latitude IS NOT NULL AND longitude IS NOT NULL""")
    return jsonify(rows)

@app.route("/api/analytics")
@role_required("admin")
def api_analytics():
    cats=query("SELECT category label,COUNT(*) value FROM complaints GROUP BY category")
    statuses=query("SELECT status label,COUNT(*) value FROM complaints GROUP BY status")
    return jsonify({"categories":cats,"statuses":statuses})

@app.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)

@app.errorhandler(413)
def too_large(_):
    flash("Image upload is too large. Maximum size is 8 MB.","danger")
    return redirect(request.referrer or url_for("dashboard"))

if __name__ == "__main__":
    # Create demo accounts if the database exists.
    try:
        if not query("SELECT id FROM users WHERE email='admin@smartcity.local'", fetchone=True):
            query("""INSERT INTO users(name,email,password,role) VALUES(%s,%s,%s,'admin')""",
                  ("System Admin","admin@smartcity.local",generate_password_hash("Admin@123")),commit=True)
        if not query("SELECT id FROM users WHERE email='officer@smartcity.local'", fetchone=True):
            query("""INSERT INTO users(name,email,password,role) VALUES(%s,%s,%s,'officer')""",
                  ("Demo Officer","officer@smartcity.local",generate_password_hash("Officer@123")),commit=True)
    except Exception as e:
        print("Database initialization warning:", e)
    app.run(debug=True)
