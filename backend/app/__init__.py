import os
import threading
import time
from flask import Flask, send_from_directory, jsonify, request
from flask_cors import CORS
from bson import ObjectId
from backend.config import Config
from backend.app.extensions import Database, decode_jwt_token
from backend.app.db.indexes import create_indexes
from backend.init_superadmin import initialize_superadmin, initialize_departments
from backend.app.ml.predictor import MLPredictor

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Enable Cross-Origin Resource Sharing (configurable via CORS_ORIGINS for production)
    CORS(app, resources={r"/api/*": {"origins": Config.CORS_ORIGINS}, r"/uploads/*": {"origins": Config.CORS_ORIGINS}})

    # Initialize Database Connection
    Database.initialize(app)

    # Ensure Uploads Directory exists
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)

    with app.app_context():
        # Ensure collection indexes
        create_indexes()

        # Seed initial SUPER_ADMIN if none exists
        initialize_superadmin()

        # Seed initial civic departments if none exist
        initialize_departments()

        # Load ML Models once into memory
        print("[CivicAI Startup] Initializing ML Predictor models...")
        MLPredictor.get_instance()

    # Register Blueprints
    from backend.app.routes.auth import auth_bp
    from backend.app.routes.admin import admin_bp
    from backend.app.routes.department import department_bp
    from backend.app.routes.client import client_bp
    from backend.app.routes.emergency import emergency_bp

    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(admin_bp, url_prefix="/api/admin")
    app.register_blueprint(department_bp, url_prefix="/api/department")
    app.register_blueprint(client_bp, url_prefix="/api/client")
    app.register_blueprint(emergency_bp, url_prefix="/api/admin/emergency")

    # Protected static file serving for complaint and evidence attachments
    @app.route('/uploads/<path:filename>')
    def serve_uploaded_file(filename):
        if ".." in filename or filename.startswith("/"):
            return jsonify({"error": "Invalid file path"}), 400

        auth_header = request.headers.get("Authorization", "")
        token = ""
        if auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1].strip()
        elif request.args.get("token"):
            token = request.args.get("token", "").strip()

        if not token:
            return jsonify({"error": "Authentication required to access attachments"}), 401

        decoded = decode_jwt_token(token)
        if "error" in decoded:
            return jsonify({"error": decoded["error"]}), 401

        user_id = decoded.get("sub")
        role_claim = decoded.get("role")
        db = Database.get_db()
        if db is None:
            return jsonify({"error": "Database unavailable"}), 503

        if role_claim == "DEPARTMENT":
            from backend.app.services.account_service import normalize_account_status
            obj_id = ObjectId(user_id) if ObjectId.is_valid(str(user_id)) else user_id
            if decoded.get("actor_type") == "DEPARTMENT_OFFICER":
                actor = db.department_officers.find_one({"_id": obj_id})
                if not actor or normalize_account_status(actor) != "ACTIVE" or not actor.get("active", True):
                    return jsonify({"error": "Forbidden"}), 403
                if int(decoded.get("tv", 0) or 0) != int(actor.get("token_version", 0) or 0):
                    return jsonify({"error": "Session invalidated. Please sign in again."}), 401
                jti = decoded.get("jti")
                if jti and db.revoked_tokens.find_one({"jti": str(jti)}):
                    return jsonify({"error": "Session invalidated. Please sign in again."}), 401
                dept_oid = ObjectId(actor["department_id"]) if ObjectId.is_valid(str(actor.get("department_id"))) else actor.get("department_id")
                parent_dept = db.departments.find_one({"_id": dept_oid})
                if not parent_dept or normalize_account_status(parent_dept) != "ACTIVE" or not parent_dept.get("active", True):
                    return jsonify({"error": "Forbidden"}), 403
                user_id = str(parent_dept["_id"])
            else:
                actor = db.departments.find_one({"_id": obj_id})
                if not actor or normalize_account_status(actor) != "ACTIVE" or not actor.get("active", True):
                    return jsonify({"error": "Forbidden"}), 403
                if int(decoded.get("tv", 0) or 0) != int(actor.get("token_version", 0) or 0):
                    return jsonify({"error": "Session invalidated. Please sign in again."}), 401
                jti = decoded.get("jti")
                if jti and db.revoked_tokens.find_one({"jti": str(jti)}):
                    return jsonify({"error": "Session invalidated. Please sign in again."}), 401
                if actor.get("must_change_password") is True:
                    return jsonify({"error": "Password change required"}), 403
            role = "DEPARTMENT"
        else:
            from backend.app.services.account_service import normalize_account_status
            actor = db.users.find_one({"_id": ObjectId(user_id) if ObjectId.is_valid(str(user_id)) else user_id})
            if not actor or normalize_account_status(actor) != "ACTIVE" or not actor.get("active", True):
                return jsonify({"error": "Forbidden"}), 403
            if int(decoded.get("tv", 0) or 0) != int(actor.get("token_version", 0) or 0):
                return jsonify({"error": "Session invalidated. Please sign in again."}), 401
            jti = decoded.get("jti")
            if jti and db.revoked_tokens.find_one({"jti": str(jti)}):
                return jsonify({"error": "Session invalidated. Please sign in again."}), 401
            role = actor.get("role")

        if role == "SUPER_ADMIN" or (role == "ADMIN" and "VIEW_COMPLAINTS" in actor.get("permissions", [])):
            return send_from_directory(Config.UPLOAD_FOLDER, filename)

        rel_path = f"uploads/{filename}".replace("\\", "/")
        complaint = None
        owning_dept_id = None
        for doc in db.complaints.find({"is_training_data": False}):
            files = (doc.get("attachments") or []) + (doc.get("resolution_evidence") or [])
            if any(str(p).replace("\\", "/").lstrip("/") == rel_path for p in files):
                complaint = doc
                break

        if not complaint:
            for prog in db.complaint_progress.find({}):
                if any(str(p).replace("\\", "/").lstrip("/") == rel_path for p in (prog.get("evidence") or [])):
                    complaint = db.complaints.find_one({"complaint_id": prog.get("complaint_id"), "is_training_data": False})
                    owning_dept_id = str(prog.get("department_id") or "") if prog.get("department_id") else None
                    if complaint:
                        break

        if not complaint:
            for t_doc in db.department_tasks.find({}):
                t_files = list(t_doc.get("evidence") or []) + list(((t_doc.get("completion_report") or {}).get("evidence") or []))
                if any(str(p).replace("\\", "/").lstrip("/") == rel_path for p in t_files):
                    complaint = db.complaints.find_one({"complaint_id": t_doc.get("complaint_id"), "is_training_data": False})
                    owning_dept_id = str(t_doc.get("department_id") or "") if t_doc.get("department_id") else None
                    if complaint:
                        break

        if not complaint:
            return jsonify({"error": "Attachment not found or access denied"}), 403

        if role == "DEPARTMENT":
            if owning_dept_id:
                if str(user_id) != owning_dept_id:
                    return jsonify({"error": "Forbidden: attachment belongs to another department"}), 403
            else:
                pending_ho = complaint.get("pending_handover") or {}
                is_receiving_pending = (
                    complaint.get("handover_status") in ("Transfer Pending Acknowledgement", "Acknowledgement Overdue")
                    and str(pending_ho.get("receiving_department_id") or "") == str(user_id)
                )
                prev_ids = [str(x) for x in (complaint.get("previous_responsible_department_ids") or [])]
                shared_ids = [str(x) for x in (complaint.get("shared_department_ids") or [])]
                if (
                    str(complaint.get("assigned_department_id")) != str(user_id)
                    and str(user_id) not in shared_ids
                    and not is_receiving_pending
                    and str(user_id) not in prev_ids
                ):
                    return jsonify({"error": "Forbidden: attachment belongs to another department"}), 403
        elif role == "CLIENT":
            if str(complaint.get("submitted_by")) != str(user_id):
                return jsonify({"error": "Forbidden: attachment belongs to another user"}), 403
        else:
            return jsonify({"error": "Forbidden"}), 403

        return send_from_directory(Config.UPLOAD_FOLDER, filename)

    @app.errorhandler(413)
    def handle_payload_too_large(_err):
        return jsonify({"error": "Uploaded payload exceeds maximum allowed size."}), 413

    @app.errorhandler(500)
    def handle_internal_error(_err):
        return jsonify({"error": "An internal server error occurred."}), 500

    # Health check endpoint
    @app.route('/api/health')
    def health_check():
        db_connected = Database.get_db() is not None
        ml_loaded = MLPredictor.get_instance().models_loaded
        return jsonify({
            "status": "healthy",
            "service": "CivicAI Backend API",
            "database_connected": db_connected,
            "ml_models_loaded": ml_loaded,
            "version": "1.0.0"
        }), 200

    # Start lightweight background escalation monitor for Critical handover timeouts
    if not app.config.get("TESTING") and not app.config.get("_HANDOVER_MONITOR_STARTED"):
        if not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
            app.config["_HANDOVER_MONITOR_STARTED"] = True

            def _handover_timeout_loop():
                from backend.app.services.handover_service import HandoverService
                while True:
                    time.sleep(30)
                    try:
                        with app.app_context():
                            HandoverService.check_and_escalate_overdue_handovers()
                    except Exception:
                        pass

            t = threading.Thread(target=_handover_timeout_loop, daemon=True, name="CivicAIHandoverMonitor")
            t.start()

    return app
