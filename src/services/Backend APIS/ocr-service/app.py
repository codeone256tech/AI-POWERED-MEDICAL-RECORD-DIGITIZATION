import os
from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
import uuid
import shutil
import pytesseract
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


from ocr import set_tesseract_cmd, file_to_text
import re

def normalize_lines(text):
    # split and strip empty lines
    return [line.strip() for line in text.splitlines() if line.strip()]

def extract_field_by_label(lines, label_patterns):
    """
    Search for common label patterns like 'Name:', 'Patient Name:', etc.
    label_patterns: list of regex patterns (case-insensitive)
    Returns first matched value or None.
    """
    for line in lines:
        for pat in label_patterns:
            m = re.search(pat, line, flags=re.I)
            if m:
                # If pattern uses a capturing group for value, use it; else split by colon
                if m.groups():
                    return m.group(1).strip()
                parts = re.split(r':', line, maxsplit=1)
                if len(parts) > 1:
                    return parts[1].strip()
    return None

def find_age(lines):
    # common patterns: Age: 34 or 34 yrs or Age - 34
    for line in lines:
        m = re.search(r'Age\s*[:\-]?\s*(\d{1,3})\b', line, flags=re.I)
        if m:
            return m.group(1)
        m = re.search(r'(\d{1,3})\s*(yrs|years|yo)\b', line, flags=re.I)
        if m:
            return m.group(1)
    return None

def find_sex(lines):
    for line in lines:
        m = re.search(r'\b(Sex|Gender)\s*[:\-]?\s*(M|F|Male|Female)\b', line, flags=re.I)
        if m:
            return m.group(2).strip()
        # single letter M or F on its own
        if re.fullmatch(r'\bM\b', line, flags=re.I):
            return 'M'
        if re.fullmatch(r'\bF\b', line, flags=re.I):
            return 'F'
    return None

def find_medications(lines):
    meds = []
    # include broader synonyms: Rx, Prescription, Treatment Plan, Plan of Care, Management Plan, Medication Plan, Orders, Therapy, Treatment
    capture = False
    for line in lines:
        if re.search(r'^(Medications?|Rx|Prescription|Treatment Plan|Plan of Care|Management Plan|Medication Plan|Orders|Therapy|Treatment)\b[:\-]?', line, flags=re.I):
            # capture inline
            parts = re.split(r':', line, maxsplit=1)
            if len(parts) > 1 and parts[1].strip():
                meds.append(parts[1].strip())
            capture = True
            continue
        if capture:
            if line.strip() == '':
                break
            # stop capture if next header-like line appears
            if re.match(r'^[A-Z][A-Za-z ]{2,30}\s*[:\-]', line):
                break
            meds.append(line.strip())
    if meds:
        return " ".join(meds)
    return None

def normalize_date_string(s: str):
    """Try to normalize various date formats to YYYY-MM-DD where possible."""
    try:
        s = s.strip()
        # 2025-10-21 or 2025/10/21
        m = re.match(r"^(\d{4})[\-/](\d{1,2})[\-/](\d{1,2})$", s)
        if m:
            y, mo, d = m.groups()
            return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
        # 10/21/2025 or 10-21-2025 (assume MM/DD/YYYY)
        m = re.match(r"^(\d{1,2})[\-/](\d{1,2})[\-/](\d{4})$", s)
        if m:
            mo, d, y = m.groups()
            return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
        # 21/10/2025 (assume DD/MM/YYYY) - try to detect DD>12
        m = re.match(r"^(\d{1,2})[\-/](\d{1,2})[\-/](\d{4})$", s)
        if m:
            d, mo, y = m.groups()
            if int(d) > 12:  # likely DD/MM/YYYY
                return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
        return s
    except Exception:
        return s

def find_dob(lines):
    # Try lines with DOB or Date of Birth labels
    for line in lines:
        m = re.search(r"\b(?:DOB|Date of Birth)\s*[:\-]?\s*([\w\-/.]+)", line, flags=re.I)
        if m:
            return normalize_date_string(m.group(1))
    return None

def find_patient_id(lines, full_text: str):
    # First pass: labeled on a single line
    label_patterns = [
        r"\b(?:Patient\s*ID|Pt\.?\s*ID|PID|MRN|UHID|PRN|Reg(?:istration)?\s*(?:No\.?|Number)?|Hospital\s*(?:No\.?|Number)?|File\s*(?:No\.?|Number)?|Case\s*(?:No\.?|Number)?|Record\s*(?:No\.?|Number)?|Chart\s*(?:No\.?|Number)?|ID\s*(?:No\.?|Number)?|OPD\s*No\.?|IPD\s*No\.?)\s*[:#\-]?\s*([A-Za-z0-9\-_/]{4,24})",
    ]
    for line in lines:
        for pat in label_patterns:
            m = re.search(pat, line, flags=re.I)
            if m:
                cand = m.group(1).strip()
                # Basic sanity: avoid capturing words like 'Male', ensure at least 4 chars with a digit
                if len(cand) >= 4 and re.search(r"\d", cand):
                    return cand
    # Second pass: global search with context words near ID
    global_pat = r"(?:(?:Patient|Pt|PID|MRN|UHID|PRN|Reg|Registration|Hospital|File|Case|Record|Chart|OPD|IPD)\W{0,10})(?:No\.?|Number|ID)?\W{0,5}[:#\-]?\W*([A-Za-z0-9\-_/]{4,24})"
    mg = re.search(global_pat, full_text or '', flags=re.I)
    if mg:
        cand = mg.group(1).strip()
        if len(cand) >= 4 and re.search(r"\d", cand):
            return cand
    # Third pass: look for bare patterns like ID# 12345 or ID-1234
    bare_pat = r"\bID\s*[:#\-]?\s*([A-Za-z0-9\-_/]{4,24})\b"
    mb = re.search(bare_pat, full_text or '', flags=re.I)
    if mb:
        cand = mb.group(1).strip()
        if len(cand) >= 4 and re.search(r"\d", cand):
            return cand
    return None

def find_height(lines):
    # Support cm or feet/inches
    for line in lines:
        m = re.search(r"\b(?:Height|Ht|Ht\.)\s*[:\-]?\s*([0-9]{2,3})\s*cm\b", line, flags=re.I)
        if m:
            return f"{m.group(1)} cm"
        m = re.search(r"\b(?:Height|Ht|Ht\.)\s*[:\-]?\s*([0-9])\s*(?:ft|'|feet)\s*([0-9]{1,2})\s*(?:in|\"|inches)?\b", line, flags=re.I)
        if m:
            return f"{m.group(1)} ft {m.group(2)} in"
        # simple fallback: e.g., 5'8"
        m = re.search(r"\b([0-9])'\s*([0-9]{1,2})(?:\"|in|inches)?\b", line)
        if m:
            return f"{m.group(1)} ft {m.group(2)} in"
    return None

def find_temperature(lines):
    for line in lines:
        m = re.search(r"\b(?:Temp|Temperature)\s*[:\-]?\s*([0-9]{2,3}(?:\.[0-9])?)\s*(°?C|°?F|C|F)?\b", line, flags=re.I)
        if m:
            val = m.group(1)
            unit = m.group(2) or ''
            unit = unit.upper().replace('°','')
            return f"{val} {unit}".strip()
    return None

def find_section(lines, labels):
    """Capture a multi-line section after any of the labels until blank line or next header-like line."""
    header_re = re.compile(r"^[A-Z][A-Za-z ]{2,30}\s*[:\-]", flags=re.I)
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        for lbl in labels:
            if re.match(rf"^\s*{re.escape(lbl)}\s*[:\-]?\s*", line, flags=re.I):
                # Capture inline content after label
                parts = re.split(r":", line, maxsplit=1)
                captured = []
                if len(parts) > 1 and parts[1].strip():
                    captured.append(parts[1].strip())
                # capture following lines
                j = idx + 1
                while j < len(lines):
                    nxt = lines[j]
                    if nxt.strip() == '' or header_re.match(nxt):
                        break
                    captured.append(nxt)
                    j += 1
                text = " ".join(captured).strip()
                return text if text else None
        idx += 1
    return None

def _shorten_reason(text: str) -> str:
    if not text:
        return text
    # take only the first line/sentence and cap length
    first = text.strip().split('\n')[0]
    # also split at common sentence enders
    for sep in ['. ', '; ', ' - ']:
        if sep in first:
            first = first.split(sep)[0]
            break
    first = first.strip(' -•:;')
    if len(first) > 180:
        first = first[:180].rstrip() + '…'
    return first

def find_reason_for_visit(lines, full_text: str):
    # 1) Labeled single-line patterns
    label_pats = [
        r"\b(?:Reason\s*for\s*Visit|Chief\s*Complaint|Presenting\s*Complaint|Complaint\(?s\)?|CC)\s*[:\-]?\s*(.+)",
        r"\b(?:c/?o)\b\s*[:\-]?\s*(.+)",  # c/o shorthand
    ]
    for line in lines:
        for pat in label_pats:
            m = re.search(pat, line, flags=re.I)
            if m and m.group(1):
                return _shorten_reason(m.group(1))

    # 2) Early-line heuristic (first 12 lines): contains complaint-like words
    keywords = ('pain', 'fever', 'cough', 'injury', 'headache', 'dizziness', 'breath', 'rash', 'bleeding', 'vomit', 'diarrhea', 'swelling')
    for i, line in enumerate(lines[:12]):
        low = line.lower()
        if any(k in low for k in ('complain', 'c/o', 'reason for visit', 'chief complaint', 'presenting complaint')):
            return _shorten_reason(line)
        if any(k in low for k in keywords) and len(line) < 140:
            return _shorten_reason(line)

    # 3) Fallback to section capture, but only keep the first line
    sec = find_section(lines, ['Reason for Visit', 'Chief Complaint', 'CC', 'Presenting Complaint'])
    if sec:
        return _shorten_reason(sec)
    return None

def extract_fields_from_text(text):
    lines = normalize_lines(text)

    patient_name = extract_field_by_label(lines, [
        r'^(?:Patient Name|Name|Pt Name|Patient)\s*[:\-]\s*(.*)$',
        r'^(?:Name)\s*[:-]\s*(.*)$'
    ]) or (lines[0] if lines else None)

    age = find_age(lines)
    sex = find_sex(lines)

    diagnosis = extract_field_by_label(lines, [
        r'^(?:Diagnosis|Dx)\s*[:\-]?\s*(.*)$'
    ])

    # Prefer a section-based capture for prescription/treatment plans
    prescription_section = find_section(lines, ['Prescription','Rx','Treatment Plan','Plan of Care','Management Plan','Medication Plan','Orders','Therapy','Treatment'])
    medications = prescription_section or find_medications(lines)
    dob = find_dob(lines)
    patient_id = find_patient_id(lines, text)
    height = find_height(lines)
    temperature = find_temperature(lines)
    medical_history = find_section(lines, ['Medical History', 'History', 'Past Medical History', 'PMH'])
    reason_for_visit = find_reason_for_visit(lines, text)
    laboratory_results = find_section(lines, ['Laboratory Results', 'Lab Results', 'Investigations', 'Labs'])

    # Try to use the quick regex parser from parse_medical_record if available for richer fields
    parsed = {}
    try:
        from parse_medical_record import parse_medical_record_quick
        parsed = parse_medical_record_quick(text) or {}
    except Exception:
        parsed = {}

    # Merge results, keep existing extraction as fallback
    result = {
        'patient_name': parsed.get('name') or patient_name,
        'age': parsed.get('age') or age,
        'sex': parsed.get('sex') or sex,
        'diagnosis': parsed.get('diagnosis') or diagnosis,
        'medications': parsed.get('prescription') or medications,
        'blood_pressure': parsed.get('blood_pressure'),
        'weight': parsed.get('weight'),
        'height': height,
        'temperature': temperature,
        'patient_id': patient_id,
        'date_of_birth': parsed.get('date_of_birth') or dob,
        'medical_history': parsed.get('medical_history') or medical_history,
        'reason_for_visit': parsed.get('reason_for_visit') or reason_for_visit,
        'laboratory_results': parsed.get('laboratory_results') or laboratory_results,
        'raw_text': text
    }

    return result


load_dotenv()

UPLOAD_FOLDER = os.getenv('TMP_FOLDER', './tmp')
ALLOWED_EXT = {'.png', '.jpg', '.jpeg', '.tiff', '.bmp', '.pdf'}
MAX_CONTENT = int(os.getenv('MAX_CONTENT_LENGTH', 10 * 1024 * 1024))  # 10MB default
TESSERACT_CMD = os.getenv('TESSERACT_CMD', '')

set_tesseract_cmd(TESSERACT_CMD)

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
CORS(app)
app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT

def allowed_file(filename):
    ext = os.path.splitext(filename)[1].lower()
    return ext in ALLOWED_EXT

@app.route('/api/ocr/extract-text', methods=['POST'])
def extract_text_route():
    """
    Accepts multipart/form-data with 'file'; returns { success: true, text: '...' }
    """
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'No file part'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': 'No file selected'}), 400
    filename = secure_filename(file.filename)
    if not allowed_file(filename):
        return jsonify({'success': False, 'error': 'Unsupported file type'}), 400

    tmp_name = f"{uuid.uuid4().hex}_{filename}"
    save_path = os.path.join(UPLOAD_FOLDER, tmp_name)
    try:
        file.save(save_path)
        text = file_to_text(save_path)
        return jsonify({'success': True, 'text': text})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        # cleanup
        try:
            if os.path.exists(save_path):
                os.remove(save_path)
        except:
            pass

@app.route('/api/ocr/extract-fields', methods=['POST'])
def extract_fields_route():
    """
    Accepts either:
      - multipart/form-data 'file' OR
      - JSON body { text: "..." }
    Returns parsed fields JSON
    """
    text = None
    if request.content_type and 'multipart/form-data' in request.content_type:
        if 'file' not in request.files:
            return jsonify({'success': False, 'error': 'No file part'}), 400
        file = request.files['file']
        filename = secure_filename(file.filename)
        if not allowed_file(filename):
            return jsonify({'success': False, 'error': 'Unsupported file type'}), 400
        tmp_name = f"{uuid.uuid4().hex}_{filename}"
        save_path = os.path.join(UPLOAD_FOLDER, tmp_name)
        try:
            file.save(save_path)
            text = file_to_text(save_path)
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500
        finally:
            try:
                if os.path.exists(save_path):
                    os.remove(save_path)
            except:
                pass
    else:
        body = request.get_json(silent=True) or {}
        text = body.get('text')

    if not text:
        return jsonify({'success': False, 'error': 'No text provided'}), 400

    fields = extract_fields_from_text(text)
    return jsonify({'success': True, 'fields': fields})

if __name__ == '__main__':
    port = int(os.getenv('PORT', 3002))
    app.run(host='0.0.0.0', port=port, debug=True)
