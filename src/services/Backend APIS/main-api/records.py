from flask import Blueprint, request, jsonify
from db import get_conn
from utils import token_required
import pymysql
import os

records_bp = Blueprint("records", __name__)

# -----------------------
# List all medical records for the authenticated user
# Optional search query ?q=
@records_bp.route("", methods=["GET"])
@token_required
def list_records():
    q = request.args.get("q")
    user_id = request.user.get("id")
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            if q:
                like = f"%{q}%"
                cur.execute(
                    "SELECT * FROM medical_records WHERE user_id=%s AND (patient_name LIKE %s OR raw_text LIKE %s) ORDER BY created_at DESC",
                    (user_id, like, like)
                )
            else:
                cur.execute(
                    "SELECT * FROM medical_records WHERE user_id=%s ORDER BY created_at DESC",
                    (user_id,)
                )
            rows = cur.fetchall()
            return jsonify({"success": True, "records": rows})
    finally:
        conn.close()


# -----------------------
# Analytics / stats (total patients, diagnosis counts)
@records_bp.route("/stats", methods=["GET"])
@token_required
def records_stats():
    user_id = request.user.get("id")
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            # total distinct patients (best-effort using patient_name)
            cur.execute("SELECT COUNT(DISTINCT patient_name) AS total_patients FROM medical_records WHERE user_id=%s", (user_id,))
            total_row = cur.fetchone() or {"total_patients": 0}

            # diagnosis counts (ignore NULL/empty)
            cur.execute(
                "SELECT diagnosis, COUNT(*) AS cnt FROM medical_records WHERE user_id=%s AND diagnosis IS NOT NULL AND TRIM(diagnosis) <> '' GROUP BY diagnosis ORDER BY cnt DESC",
                (user_id,)
            )
            diag_rows = cur.fetchall() or []

            # normalize output
            diagnoses = [{"diagnosis": r.get('diagnosis') or '', "count": int(r.get('cnt') or 0)} for r in diag_rows]

            return jsonify({"success": True, "total_patients": int(total_row.get('total_patients') or 0), "diagnoses": diagnoses})
    finally:
        conn.close()

# -----------------------
# Create a new record (can also be used manually if needed)
@records_bp.route("", methods=["POST"])
@token_required
def create_record():
    body = request.get_json() or {}
    user_id = request.user.get("id")
    patient_name = body.get("patient_name")
    raw_text = body.get("raw_text")
    diagnosis = body.get("diagnosis")
    medications = body.get("medications")
    age = body.get("age")
    date_of_birth = body.get("date_of_birth") or body.get("dob")
    sex = body.get("sex")
    blood_pressure = body.get("blood_pressure")
    weight = body.get("weight")
    height = body.get("height")
    temperature = body.get("temperature")
    patient_id = body.get("patient_id")
    record_date = body.get("date") or body.get("record_date")
    image_url = body.get("image_url")
    doctor_name = body.get("doctor_name")
    medical_history = body.get("medical_history")
    reason_for_visit = body.get("reason_for_visit")
    laboratory_results = body.get("laboratory_results")

    if not patient_name or not raw_text:
        return jsonify({"error": "patient_name and raw_text are required"}), 400

    conn = get_conn()
    try:
        # If no patient_id supplied, generate a short unique identifier
        if not patient_id:
            import time, random
            patient_id = f"PID-{int(time.time())}-{random.randint(1000,9999)}"

        # coerce numeric fields: empty strings -> NULL; try to convert strings to numbers
        def _coerce_int(v):
            if v is None or v == '':
                return None
            try:
                return int(v)
            except Exception:
                try:
                    return int(float(v))
                except Exception:
                    return None

        def _coerce_float(v):
            if v is None or v == '':
                return None
            try:
                return float(v)
            except Exception:
                return None

        age_val = _coerce_int(age)
        weight_val = _coerce_float(weight)
        height_val = _coerce_float(height)
        temp_val = _coerce_float(temperature)

        def _do_insert(cnx):
            with cnx.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO medical_records
                    (user_id, patient_name, patient_id, raw_text, diagnosis, medications, age, date_of_birth, sex, blood_pressure, weight, height, temperature, record_date, image_url, doctor_name, medical_history, reason_for_visit, laboratory_results)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (user_id, patient_name, patient_id, raw_text, diagnosis, medications, age_val, date_of_birth, sex, blood_pressure, weight_val, height_val, temp_val, record_date, image_url, doctor_name, medical_history, reason_for_visit, laboratory_results)
                )
                cnx.commit()
                return cur.lastrowid

        try:
            new_id = _do_insert(conn)
        except pymysql.err.OperationalError as op_err:
            # Unknown column -> add missing columns and retry once
            errnum = op_err.args[0] if isinstance(op_err.args, tuple) and len(op_err.args) > 0 else None
            if errnum == 1054:
                # Determine DB name for information_schema lookup
                try:
                    dbname = conn.db.decode() if hasattr(conn, 'db') and isinstance(conn.db, bytes) else conn.db
                except Exception:
                    dbname = os.getenv('MYSQL_DB', 'medical_records')
                missing_cols = {
                    'patient_id': "ALTER TABLE medical_records ADD COLUMN patient_id VARCHAR(64) DEFAULT NULL",
                    'date_of_birth': "ALTER TABLE medical_records ADD COLUMN date_of_birth DATE NULL",
                    'sex': "ALTER TABLE medical_records ADD COLUMN sex VARCHAR(32) DEFAULT NULL",
                    'blood_pressure': "ALTER TABLE medical_records ADD COLUMN blood_pressure VARCHAR(64) DEFAULT NULL",
                    'weight': "ALTER TABLE medical_records ADD COLUMN weight FLOAT NULL",
                    'height': "ALTER TABLE medical_records ADD COLUMN height FLOAT NULL",
                    'temperature': "ALTER TABLE medical_records ADD COLUMN temperature FLOAT NULL",
                    'record_date': "ALTER TABLE medical_records ADD COLUMN record_date DATE NULL",
                    'image_url': "ALTER TABLE medical_records ADD COLUMN image_url VARCHAR(1024) DEFAULT NULL",
                    'doctor_name': "ALTER TABLE medical_records ADD COLUMN doctor_name VARCHAR(255) DEFAULT NULL",
                    'medical_history': "ALTER TABLE medical_records ADD COLUMN medical_history TEXT NULL",
                    'reason_for_visit': "ALTER TABLE medical_records ADD COLUMN reason_for_visit TEXT NULL",
                    'laboratory_results': "ALTER TABLE medical_records ADD COLUMN laboratory_results TEXT NULL",
                    'age': "ALTER TABLE medical_records ADD COLUMN age INT NULL",
                    'diagnosis': "ALTER TABLE medical_records ADD COLUMN diagnosis TEXT NULL",
                    'medications': "ALTER TABLE medical_records ADD COLUMN medications TEXT NULL",
                    'raw_text': "ALTER TABLE medical_records ADD COLUMN raw_text TEXT NULL",
                    'patient_name': "ALTER TABLE medical_records ADD COLUMN patient_name VARCHAR(255) NULL",
                    'user_id': "ALTER TABLE medical_records ADD COLUMN user_id INT NULL",
                }
                try:
                    with conn.cursor() as mcur:
                        # Find which of the above columns are missing
                        cols = ",".join([f"'{c}'" for c in missing_cols.keys()])
                        mcur.execute(
                            f"SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME='medical_records' AND COLUMN_NAME IN ({cols})",
                            (dbname,)
                        )
                        existing = {row[0] if isinstance(row, (list, tuple)) else row.get('COLUMN_NAME') for row in mcur.fetchall() or []}
                        to_add = [stmt for col, stmt in missing_cols.items() if col not in existing]
                        for stmt in to_add:
                            mcur.execute(stmt)
                        if to_add:
                            conn.commit()
                    # Retry insert once
                    new_id = _do_insert(conn)
                except Exception:
                    raise
            else:
                raise

        # Fetch the full record to return using a DictCursor
        with conn.cursor(pymysql.cursors.DictCursor) as dcur:
            dcur.execute("SELECT * FROM medical_records WHERE id=%s", (new_id,))
            new_rec = dcur.fetchone()

        # Create an audit log for record creation (best-effort)
        try:
            with conn.cursor() as logcur:
                details = f"Created medical record {new_id} for patient {patient_name}"
                logcur.execute("INSERT INTO audit_logs (user_id, action, details) VALUES (%s,%s,%s)", (user_id, 'record_created', details))
                conn.commit()
        except Exception:
            pass

        return jsonify({"success": True, "record_id": new_id, "record": new_rec}), 201
    finally:
        conn.close()

# -----------------------
# Fetch a single record by ID
@records_bp.route("/<int:rec_id>", methods=["GET"])
@token_required
def get_record(rec_id):
    user_id = request.user.get("id")
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT * FROM medical_records WHERE id=%s AND user_id=%s",
                (rec_id, user_id)
            )
            r = cur.fetchone()
            if not r:
                return jsonify({"error": "Record not found"}), 404
            return jsonify({"success": True, "record": r})
    finally:
        conn.close()

# -----------------------
# Update a record by ID
@records_bp.route("/<int:rec_id>", methods=["PUT"])
@token_required
def update_record(rec_id):
    body = request.get_json() or {}
    user_id = request.user.get("id")

    fields = []
    values = []
    # Helper coercion for numeric values to avoid MySQL type errors
    def _coerce_int(v):
        if v is None or v == '':
            return None
        try:
            return int(v)
        except Exception:
            try:
                return int(float(v))
            except Exception:
                return None

    def _coerce_float(v):
        if v is None or v == '':
            return None
        try:
            return float(v)
        except Exception:
            return None

    for key in ("patient_name", "patient_id", "raw_text", "diagnosis", "medications", "age", "date_of_birth", "sex", "blood_pressure", "weight", "height", "temperature", "date", "record_date", "image_url", "doctor_name", "medical_history", "reason_for_visit", "laboratory_results"):
        if key in body:
            # Map frontend 'date' to DB column 'record_date'
            col = 'record_date' if key in ("date", "record_date") else key
            val = body[key]
            # coerce numeric fields
            if key == 'age':
                val = _coerce_int(val)
            if key in ('weight', 'height', 'temperature'):
                val = _coerce_float(val)
            # coerce empty date strings to NULL to avoid MySQL DATE errors
            if col in ('record_date', 'date_of_birth'):
                if isinstance(val, str) and val.strip() == '':
                    val = None
            fields.append(f"{col}=%s")
            values.append(val)

    if not fields:
        return jsonify({"error": "No fields provided"}), 400

    values.extend([rec_id, user_id])
    sql = f"UPDATE medical_records SET {', '.join(fields)} WHERE id=%s AND user_id=%s"

    conn = get_conn()
    try:
        try:
            with conn.cursor() as cur:
                cur.execute(sql, tuple(values))
                conn.commit()
        except pymysql.err.OperationalError as op_err:
            errnum = op_err.args[0] if isinstance(op_err.args, tuple) and len(op_err.args) > 0 else None
            if errnum == 1054:
                # Unknown column encountered during update; add missing and retry
                try:
                    dbname = conn.db.decode() if hasattr(conn, 'db') and isinstance(conn.db, bytes) else conn.db
                except Exception:
                    dbname = os.getenv('MYSQL_DB', 'medical_records')
                missing_cols = {
                    'patient_id': "ALTER TABLE medical_records ADD COLUMN patient_id VARCHAR(64) DEFAULT NULL",
                    'date_of_birth': "ALTER TABLE medical_records ADD COLUMN date_of_birth DATE NULL",
                    'sex': "ALTER TABLE medical_records ADD COLUMN sex VARCHAR(32) DEFAULT NULL",
                    'blood_pressure': "ALTER TABLE medical_records ADD COLUMN blood_pressure VARCHAR(64) DEFAULT NULL",
                    'weight': "ALTER TABLE medical_records ADD COLUMN weight FLOAT NULL",
                    'height': "ALTER TABLE medical_records ADD COLUMN height FLOAT NULL",
                    'temperature': "ALTER TABLE medical_records ADD COLUMN temperature FLOAT NULL",
                    'record_date': "ALTER TABLE medical_records ADD COLUMN record_date DATE NULL",
                    'image_url': "ALTER TABLE medical_records ADD COLUMN image_url VARCHAR(1024) DEFAULT NULL",
                    'doctor_name': "ALTER TABLE medical_records ADD COLUMN doctor_name VARCHAR(255) DEFAULT NULL",
                    'medical_history': "ALTER TABLE medical_records ADD COLUMN medical_history TEXT NULL",
                    'reason_for_visit': "ALTER TABLE medical_records ADD COLUMN reason_for_visit TEXT NULL",
                    'laboratory_results': "ALTER TABLE medical_records ADD COLUMN laboratory_results TEXT NULL",
                    'age': "ALTER TABLE medical_records ADD COLUMN age INT NULL",
                    'diagnosis': "ALTER TABLE medical_records ADD COLUMN diagnosis TEXT NULL",
                    'medications': "ALTER TABLE medical_records ADD COLUMN medications TEXT NULL",
                    'raw_text': "ALTER TABLE medical_records ADD COLUMN raw_text TEXT NULL",
                    'patient_name': "ALTER TABLE medical_records ADD COLUMN patient_name VARCHAR(255) NULL",
                    'user_id': "ALTER TABLE medical_records ADD COLUMN user_id INT NULL",
                }
                with conn.cursor() as mcur:
                    cols = ",".join([f"'{c}'" for c in missing_cols.keys()])
                    mcur.execute(
                        f"SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME='medical_records' AND COLUMN_NAME IN ({cols})",
                        (dbname,)
                    )
                    existing = {row[0] if isinstance(row, (list, tuple)) else row.get('COLUMN_NAME') for row in mcur.fetchall() or []}
                    to_add = [stmt for col, stmt in missing_cols.items() if col not in existing]
                    for stmt in to_add:
                        mcur.execute(stmt)
                    if to_add:
                        conn.commit()
                # Retry update
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(values))
                    conn.commit()
            else:
                raise

        # Fetch and return the updated record for client convenience
        with conn.cursor(pymysql.cursors.DictCursor) as cur2:
            cur2.execute("SELECT * FROM medical_records WHERE id=%s AND user_id=%s", (rec_id, user_id))
            updated = cur2.fetchone()
        return jsonify({"success": True, "record": updated})
    finally:
        conn.close()

# -----------------------
# Delete a record by ID
@records_bp.route("/<int:rec_id>", methods=["DELETE"])
@token_required
def delete_record(rec_id):
    user_id = request.user.get("id")
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM medical_records WHERE id=%s AND user_id=%s",
                (rec_id, user_id)
            )
            conn.commit()
            # Create an audit log for record deletion
            try:
                with conn.cursor() as logcur:
                    details = f"Deleted medical record {rec_id}"
                    logcur.execute("INSERT INTO audit_logs (user_id, action, details) VALUES (%s,%s,%s)", (user_id, 'record_deleted', details))
                    conn.commit()
            except Exception:
                pass
            return jsonify({"success": True})
    finally:
        conn.close()
