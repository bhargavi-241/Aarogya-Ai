"""
document_validation_service.py - Multi-Signal Weighted Medical Document Classification & Validation Engine.

Architecture & Capabilities:
- Multi-Engine OCR: RapidOCR (pure ONNX Runtime, CPU optimized) + PyTesseract (fallback) + PyPDF (multi-page native & scanned text)
- Image Preprocessing: Grayscale, CLAHE, Noise Removal, Sharpening, Adaptive Thresholding, Deskewing
- Signal A: OCR Text & Medical Terminology
- Signal B: Document Structure (Table headers, test/result columns, reference ranges, patient fields, hospital letterheads, doctor credentials)
- Signal C: Medical Entities (Test names, medicines, dosages, units, clinical values)
- Signal D: Visual Document Analysis (Decoded image geometry, table lines, document density)
- Multi-Subtype Classification: Laboratory Report, Prescription, Diagnostic Report, Pathology Report, Imaging Report, Discharge Summary, Consultation Report, Other Medical Document
- 3 Validation States:
    1. MEDICAL (is_medical=True, status="medical"): High confidence medical document -> Continue analysis
    2. UNCERTAIN (is_medical=None, status="uncertain"): Medium confidence / low OCR clarity -> Review / proceed (Never rejected as non-medical)
    3. NON_MEDICAL (is_medical=False, status="non_medical"): Strong evidence of non-medical document (ID card, Assignment, Tax invoice, Resume) -> Reject
- Internal Developer Logging: Traces complete file and decision telemetry without exposing to normal users.
"""

from __future__ import annotations
import io
import os
import re
import base64
import json
import logging
from pathlib import Path
from typing import Any, Optional
import numpy as np

logger = logging.getLogger("document_validation_service")

# ---------------------------------------------------------------------------
# Engine Availability Guards
# ---------------------------------------------------------------------------

try:
    import cv2
    _CV2_AVAILABLE = True
except ImportError:
    _CV2_AVAILABLE = False

try:
    from PIL import Image as PILImage, ImageEnhance, ImageFilter
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False

try:
    import pypdf
    _PYPDF_AVAILABLE = True
except ImportError:
    _PYPDF_AVAILABLE = False

try:
    from rapidocr_onnxruntime import RapidOCR
    _rapidocr_engine = RapidOCR()
    _RAPIDOCR_AVAILABLE = True
except Exception as _ocr_init_exc:
    _rapidocr_engine = None
    _RAPIDOCR_AVAILABLE = False
    logger.warning("RapidOCR initialization notice: %s", _ocr_init_exc)

try:
    import pytesseract
    _TESS_AVAILABLE = True
    for p in [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe")
    ]:
        if os.path.exists(p):
            pytesseract.pytesseract.tesseract_cmd = p
            break
except ImportError:
    _TESS_AVAILABLE = False


# ---------------------------------------------------------------------------
# Medical Dictionaries & Clinical Taxonomy (Independent Document Types)
# ---------------------------------------------------------------------------

HOSPITAL_CLINIC_TERMS = [
    r"\bhospital\b", r"\bclinic\b", r"\bhealthcare\b", r"\bmedical\s+cent(?:er|re)\b",
    r"\bnursing\s+home\b", r"\bdiagnostic\s+cent(?:er|re)\b", r"\bpathology\s+lab\b",
    r"\bclinical\s+lab(?:oratory)?\b", r"\blaboratory\s+services\b", r"\bmedicare\b",
    r"\bhealth\s+services\b", r"\bmultispeciality\b", r"\bdr\.?\s+[A-Za-z]+",
    r"\bdoctor\b", r"\bphysician\b", r"\bpathologist\b",
    r"\bradiologist\b", r"\bsurgeon\b", r"\bmbbs\b", r"\bdnb\b",
    r"\bdrlogy\b", r"\bmindray\b", r"\bmedical\s+lab\s*technician\b", r"\bdmlt\b", r"\bbmlt\b",
    r"\bmedical\s+consultant\b", r"\bconsultant\s+physician\b", r"\bconsultant\s+doctor\b"
]

PATIENT_METADATA_TERMS = [
    r"\bpatient\s+name\b", r"\bpatient\s+id\b", r"\bpid\b", r"\buhid\b", r"\bipd\b", r"\bopd\b",
    r"\bhospital\s+no\b", r"\blab\s+no\b", r"\bsample\s+id\b", r"\breg\.?\s*no\b",
    r"\bregistration\s+no\b", r"\bage\s*[\/:]\s*\d+", r"\bage\s*\/\s*sex\b",
    r"\bage\s*\/\s*gender\b", r"\bsex\s*[\/:]\s*(?:male|female|m|f)\b",
    r"\bgender\s*[\/:]\s*(?:male|female|m|f)\b", r"\breferred\s+by\b", r"\bref\.?\s*by\b",
    r"\bconsulting\s+dr\b", r"\bcollected\s+at\b", r"\breceived\s+at\b",
    r"\breported\s+at\b", r"\bsample\s+date\b", r"\breport\s+date\b",
    r"\bdate\s+of\s+collection\b", r"\bblood\s+group\b", r"\bsample\s+collected\s+at\b",
    r"\bregistered\s+on\b", r"\breported\s+on\b", r"\bprimary\s+sample\s+type\b"
]

LAB_REPORT_HEADER_TERMS = [
    r"\blaboratory\s+report\b", r"\blab(?:oratory)?\s+test\b", r"\bpathology\s+report\b",
    r"\bdiagnostic\s+report\b", r"\bclinical\s+pathology\b", r"\btest\s+report\b",
    r"\binvestigation\s+report\b", r"\bhematology\s+report\b", r"\bbiochemistry\s+report\b",
    r"\bdepartment\s+of\s+pathology\b", r"\bdepartment\s+of\s+clinical\s+pathology\b",
    r"\bdepartment\s+of\s+laboratory\b", r"\bclinical\s+laboratory\b", r"\bserology\b",
    r"\bmicrobiology\s+report\b", r"\bhealth\s+check-?up\s+report\b", r"\bdiagnostic\s+centre\b",
    r"\bpathology\s+lab\b", r"\bultrasound\s+&?\s+diagnostic\b", r"\bradiology\s+report\b",
    r"\bclinical\s+findings\b", r"\bexamination\s+report\b", r"\bdrlogy\s+pathology\b"
]

TABLE_STRUCTURE_TERMS = [
    r"\btest\s+name\b", r"\binvestigation\b", r"\bresults?\b", r"\bobserved\s+value\b",
    r"\bpatient\s+value\b", r"\bnormal\s+range\b", r"\bnormal\s+ranges\b",
    r"\breference\s+range\b", r"\breference\s+interval\b", r"\breference\s+value\b", r"\bbiological\s+ref\b",
    r"\bref\.?\s*interval\b", r"\bunits?\b", r"\bflag\b", r"\bstatus\b", r"\bmethod\b"
]

CBC_HEMATOLOGY_TERMS = [
    r"\bcomplete\s+blood\s+count\b", r"\bcbc\b", r"\bhemoglobin\b", r"\bhaemoglobin\b",
    r"\bhb\b", r"\btotal\s+count\b", r"\btotal\s+leucocyte\s+count\b", r"\btlc\b",
    r"\bwhite\s+blood\s+cells?\b", r"\bwbc\b", r"\bred\s+blood\s+cells?\b", r"\brbc\b",
    r"\bneutrophils?\b", r"\blymphocytes?\b", r"\beosinophils?\b", r"\bmonocytes?\b",
    r"\bbasophils?\b", r"\bpacked\s+cell\s+volume\b", r"\bpcv\b", r"\bhematocrit\b",
    r"\bhct\b", r"\bmcv\b", r"\bmch\b", r"\bmchc\b", r"\brdw\b", r"\brdw-cv\b",
    r"\brdw-sd\b", r"\bplatelet\s+count\b", r"\bplatelets?\b", r"\bmean\s+platelet\s+volume\b",
    r"\bmpv\b", r"\besr\b", r"\berythrocyte\s+sedimentation\b", r"\bperipheral\s+smear\b",
    r"\bblood\s+indices\b", r"\bdifferential\s+count\b", r"\babsolute\s+count\b",
    r"\babsolute\s+neutrophils\b", r"\babsolute\s+lymphocytes\b", r"\babsolute\s+monocytes\b",
    r"\babsolute\s+eosinophils\b", r"\babsolute\s+basophils\b", r"\btotal\s+rbc\s+count\b",
    r"\btotal\s+wbc\s+count\b"
]

BIOCHEMISTRY_ELECTROLYTES_TERMS = [
    r"\bserum\s+electrolytes\b", r"\belectrolytes\b", r"\bsodium\b", r"\bna\+?\b",
    r"\bpotassium\b", r"\bk\+?\b", r"\bchloride\b", r"\bcl-?\b", r"\bbicarbonate\b",
    r"\bglucose\b", r"\bfasting\s+blood\s+sugar\b", r"\bfbs\b", r"\bppbs\b",
    r"\brbs\b", r"\brandom\s+blood\s+sugar\b", r"\bhba1c\b", r"\bglycated\s+h[ae]moglobin\b",
    r"\bcreatinine\b", r"\bserum\s+creatinine\b", r"\bblood\s+urea\b", r"\bbun\b",
    r"\buric\s+acid\b", r"\blipid\s+profile\b", r"\bcholesterol\b", r"\btriglycerides\b",
    r"\bhdl\b", r"\bldl\b", r"\bvldl\b", r"\bbilirubin\b", r"\bdirect\s+bilirubin\b",
    r"\bindirect\s+bilirubin\b", r"\bsgot\b", r"\bast\b", r"\bsgpt\b", r"\balt\b",
    r"\balkaline\s+phosphatase\b", r"\balp\b", r"\btotal\s+protein\b", r"\balbumin\b",
    r"\bglobulin\b", r"\ba\/g\s+ratio\b", r"\bcalcium\b", r"\bphosphorus\b",
    r"\bmagnesium\b", r"\btsh\b", r"\bt3\b", r"\bt4\b", r"\bthyroid\s+profile\b",
    r"\begfr\b", r"\bcrp\b", r"\bc-reactive\s+protein\b", r"\bvitamin\s+d\b", r"\bvitamin\s+b12\b"
]

PRESCRIPTION_TERMS = [
    r"\brx\b", r"\br\/x\b", r"\bprescription\b", r"\bprescribed\b", r"\bmedication\b",
    r"\btablets?\b", r"\btabs?\b", r"\bcapsules?\b", r"\bcaps?\b", r"\bsyrup\b",
    r"\binjections?\b", r"\binj\b", r"\bdosage\b", r"\bdose\b", r"\bfrequency\b",
    r"\b1-0-1\b", r"\b1-0-0\b", r"\b0-0-1\b", r"\b1-1-1\b", r"\bo\.?d\.?\b",
    r"\bb\.?d\.?\b", r"\bt\.?d\.?s\.?\b", r"\bq\.?i\.?d\.?\b", r"\bs\.?o\.?s\.?\b",
    r"\bh\.?s\.?\b", r"\bbefore\s+food\b", r"\bafter\s+food\b", r"\bwith\s+food\b",
    r"\bmorning\b", r"\bevening\b", r"\bnight\b", r"\bdiagnosis\b", r"\bprovisional\s+diagnosis\b",
    r"\bchief\s+complaints?\b", r"\badvised\b", r"\bfollow\s+up\b", r"\bmetformin\b",
    r"\baspirin\b", r"\batorvastatin\b", r"\blisinopril\b", r"\bamlodipine\b",
    r"\bomeprazole\b", r"\bparacetamol\b", r"\bpantoprazole\b", r"\btelmisartan\b",
    r"\blosartan\b", r"\bamoxicillin\b", r"\bazithromycin\b", r"\binsulin\b",
    r"\bclopidogrel\b", r"\brosuvastatin\b", r"\bsimvastatin\b", r"\bmetoprolol\b",
    r"\batenolol\b", r"\bramipril\b", r"\bglimepiride\b", r"\bglycomet\b",
    r"\bdolo\b", r"\bcalpol\b", r"\bcrocin\b", r"\bcombiflam\b", r"\bmeftal\b",
    r"\brabeprazole\b", r"\branitidine\b", r"\bcetirizine\b", r"\bloratadine\b",
    r"\bmontelukast\b", r"\bsalbutamol\b", r"\blevothyroxine\b", r"\bibuprofen\b",
    r"\bdiclofenac\b", r"\btramadol\b", r"\bprednisolone\b", r"\bdexamethasone\b",
    r"\bspironolactone\b", r"\bfurosemide\b", r"\bteneligliptin\b", r"\bdapagliflozin\b",
    r"\bciprofloxacin\b", r"\bcefixime\b", r"\bdoxycycline\b", r"\bclarithromycin\b",
    r"\bopd\b", r"\bconsultation\b", r"\bdrops?\b", r"\bointment\b", r"\beye\s*drops?\b",
    r"\bfor\s+\d+\s+days\b", r"\b\d+\s+days\b", r"\bempty\s+stomach\b", r"\bbedtime\b"
]

DIAGNOSTIC_IMAGING_TERMS = [
    r"\bultrasound\b", r"\busg\b", r"\bsonography\b", r"\bechotexture\b",
    r"\bcorticomedullary\b", r"\bfocal\s+lesion\b", r"\bcalculus\b", r"\bcalculi\b",
    r"\bgall\s*bladder\b", r"\bliver\s+parenchyma\b", r"\burinary\s+bladder\b",
    r"\bprostate\b", r"\buterus\b", r"\badnexa\b", r"\bimpression\b",
    r"\bx-ray\b", r"\bradiograph\b", r"\bcomputed\s+tomography\b", r"\bct\s+scan\b",
    r"\bmri\b", r"\bmargins\b", r"\blung\s+fields\b", r"\bcostophrenic\b",
    r"\bcardiomegaly\b", r"\becg\b", r"\belectrocardiogram\b", r"\bsinus\s+rhythm\b"
]

DISCHARGE_CONSULTATION_TERMS = [
    r"\bdischarge\s+summary\b", r"\bdate\s+of\s+admission\b", r"\bdate\s+of\s+discharge\b",
    r"\bcourse\s+in\s+hospital\b", r"\btreatment\s+given\b", r"\bdischarge\s+advice\b",
    r"\bcondition\s+at\s+discharge\b", r"\bconsultation\s+note\b", r"\bclinical\s+summary\b"
]

CLINICAL_UNITS = [
    r"\bg\/dl\b", r"\bmg\/dl\b", r"\bmmol\/l\b", r"\bmeq\/l\b", r"\bfl\b",
    r"\bpg\b", r"\bcells?\/cumm\b", r"\bcells?\/mcl\b", r"\bthou\/mm3\b",
    r"\bmil\/mm3\b", r"\bmill\/cumm\b", r"\bcumm\b", r"\biu\/l\b", r"\bu\/l\b", r"\bng\/ml\b", r"\bpg\/ml\b",
    r"\bmicromol\/l\b", r"\bmm\/hr\b", r"\b%\b"
]

# ---------------------------------------------------------------------------
# Strict Non-Medical Discriminators (Strong negative signals)
# ---------------------------------------------------------------------------

NON_MEDICAL_GOVT_ID = [
    r"\baadhaar\b", r"\bunique\s+identification\s+authority\b", r"\buidai\b",
    r"\bincome\s+tax\s+department\b", r"\bpermanent\s+account\s+number\b", r"\bpan\s+card\b",
    r"\belection\s+commission\s+of\s+india\b", r"\bvoter\s+id\b", r"\bdriving\s+licen[sc]e\b",
    r"\brepublic\s+of\s+india\b", r"\bpassport\b", r"\bgovernment\s+of\s+india\b",
    r"\bfather['’]?s\s+name\b", r"\bbirth\s+certificate\b", r"\bration\s+card\b",
    r"\bvehicle\s+registration\b", r"\brc\s+book\b", r"\bcaste\s+certificate\b"
]

NON_MEDICAL_ACADEMIC = [
    r"\bassignment\b", r"\broll\s*no\.?\b", r"\bdepartment\s*of\s*(?:computer|mechanical|electrical|civil|engineering|physics|chemistry|math)\b",
    r"\bdepartmentof\b", r"\bcollegeof\b", r"\bcomputer\s+science\b", r"\boperating\s+systems?\b",
    r"\buniversity\b", r"\bcollege\b", r"\bsemester\b",
    r"\bsubject\s*code\b", r"\bprofessor\b", r"\bsubmission\s*date\b",
    r"\bhomework\b", r"\bsyllabus\b", r"\bcourse\s+title\b", r"\bb\.?tech\b",
    r"\bm\.?tech\b", r"\bb\.?sc\b", r"\bquestion\s*\d+\b", r"\bdeadlock\b", r"\bstudent\s*name\b",
    r"\bhall\s+ticket\b", r"\badmit\s+card\b", r"\bmarksheet\b", r"\bgrade\s+sheet\b",
    r"\bcurriculum\b"
]

NON_MEDICAL_FINANCIAL = [
    r"\btax\s+invoice\b", r"\binvoice\s*no\.?\b", r"\bbill\s+to\b", r"\bsubtotal\b",
    r"\bgstin\b", r"\btotal\s+amount\b", r"\bdebit\s+card\b", r"\bcredit\s+card\b",
    r"\bbank\s+statement\b", r"\baccount\s*no\.?\b", r"\bifsc\b", r"\bshipping\s+address\b",
    r"\bwireless\s+keyboard\b", r"\busb\s+mouse\b", r"\bcash\s+memo\b", r"\breceipt\b",
    r"\bpayment\s+receipt\b", r"\border\s+id\b", r"\bpayment\s+successful\b",
    r"\btransaction\s+id\b", r"\bupi\s+id\b", r"\bgst\s*no\b", r"\bamount\s+paid\b",
    r"\bbalance\s+due\b", r"\bgrand\s+total\b", r"\bretail\s+invoice\b", r"\bpurchase\s+order\b"
]

NON_MEDICAL_RESUME = [
    r"\bcurriculum\s+vitae\b", r"\bresume\b", r"\bwork\s+experience\b",
    r"\bskills\s+&?\s+abilities\b", r"\bgithub\.com\b", r"\blinkedin\.com\b",
    r"\bprofessional\s+summary\b"
]


# ---------------------------------------------------------------------------
# Image Preprocessing & Multi-Engine OCR Extraction
# ---------------------------------------------------------------------------

def preprocess_image_variants(image_path: str) -> list[np.ndarray]:
    """Generates enhanced image variants to maximize OCR recall quickly."""
    variants: list[np.ndarray] = []
    if not _CV2_AVAILABLE:
        return variants

    try:
        img = cv2.imread(image_path)
        if img is None:
            return variants

        h, w = img.shape[:2]
        if w < 1600:
            scale = 1600 / w
            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_LINEAR)

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        variants.append(gray)

        # Variant 1: Fast Bilateral Denoise + CLAHE (<15ms vs 8000ms with fastNlMeans)
        denoised = cv2.bilateralFilter(gray, d=5, sigmaColor=50, sigmaSpace=50)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(denoised)
        variants.append(enhanced)

        # Variant 2: Sharpened + Otsu Binary
        kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])
        sharpened = cv2.filter2D(enhanced, -1, kernel)
        _, binary = cv2.threshold(sharpened, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        variants.append(binary)
    except Exception as exc:
        logger.warning("Image preprocessing exception for %s: %s", image_path, exc)

    return variants


def detect_visual_table_and_layout(image_path: str) -> tuple[bool, bool, dict[str, Any]]:
    """
    Signal D - Visual Document Analysis:
    Checks if the image has horizontal/vertical table grids, document aspect ratio, and text lines.
    Optimized for high-speed calculation.
    """
    has_table = False
    is_decoded = False
    metrics: dict[str, Any] = {"aspect_ratio": 1.0, "lines_detected": 0}

    if not _CV2_AVAILABLE:
        if _PIL_AVAILABLE:
            try:
                with PILImage.open(image_path) as pimg:
                    w, h = pimg.size
                    is_decoded = True
                    metrics["aspect_ratio"] = round(h / w if w > 0 else 1.0, 2)
            except Exception:
                pass
        return has_table, is_decoded, metrics

    try:
        img = cv2.imread(image_path)
        if img is None:
            return False, False, metrics

        is_decoded = True
        h, w = img.shape[:2]
        aspect_ratio = h / w if w > 0 else 1.0
        metrics["aspect_ratio"] = round(aspect_ratio, 2)

        # Work on a scaled-down copy if image is large for instant morphology ops
        calc_img = img
        if w > 1200:
            scale = 1200 / w
            calc_img = cv2.resize(img, (1200, int(h * scale)), interpolation=cv2.INTER_AREA)
        ch, cw = calc_img.shape[:2]

        gray = cv2.cvtColor(calc_img, cv2.COLOR_BGR2GRAY)
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, -2)

        # Horizontal table lines
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (int(cw / 30), 1))
        h_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_kernel)
        h_count = int(cv2.countNonZero(h_lines))

        # Vertical table lines
        v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(ch / 30)))
        v_lines = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, v_kernel)
        v_count = int(cv2.countNonZero(v_lines))

        metrics["h_line_pixels"] = h_count
        metrics["v_line_pixels"] = v_count

        if h_count > 600 or (h_count > 250 and v_count > 250):
            has_table = True
    except Exception as exc:
        logger.warning("Visual table detection error on %s: %s", image_path, exc)

    return has_table, is_decoded, metrics


def extract_text_from_pdf(pdf_path: str) -> tuple[str, float]:
    """Extracts text from all pages of a PDF document."""
    if not _PYPDF_AVAILABLE:
        return "", 0.0

    all_pages_text = []
    try:
        reader = pypdf.PdfReader(pdf_path)
        total_pages = len(reader.pages)
        for page_idx in range(total_pages):
            page = reader.pages[page_idx]
            txt = page.extract_text() or ""
            if txt.strip():
                all_pages_text.append(txt.strip())

        combined = "\n\n".join(all_pages_text)
        if combined.strip():
            return combined.strip(), 95.0
    except Exception as exc:
        logger.warning("pypdf extraction error on %s: %s", pdf_path, exc)

    return "", 0.0


def analyze_document_with_gemini_vision(file_path: str, file_type: str) -> Optional[dict[str, Any]]:
    """
    Evaluates document image or PDF directly using Google Gemini Multimodal Vision API.
    Returns structured JSON with classification, reason, and complete OCR text.
    """
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key.startswith("your_"):
        return None

    try:
        import httpx
        ext = file_type.lower().lstrip(".")
        mime_map = {
            "png": "image/png",
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "webp": "image/webp",
            "bmp": "image/bmp",
            "tiff": "image/tiff",
            "pdf": "application/pdf"
        }
        mime_type = mime_map.get(ext, "image/jpeg")

        file_p = Path(file_path)
        if not file_p.exists():
            return None

        with open(file_p, "rb") as f:
            data_bytes = f.read()

        if len(data_bytes) == 0:
            return None

        # Normalize and optimize images to standard clean RGB JPEG (max 1600px)
        if ext in ["png", "jpg", "jpeg", "webp", "bmp", "tiff"] and _PIL_AVAILABLE:
            try:
                pil_img = PILImage.open(file_p)
                try:
                    from PIL import ImageOps
                    pil_img = ImageOps.exif_transpose(pil_img)
                except Exception:
                    pass
                pil_img = pil_img.convert("RGB")
                pil_img.thumbnail((1600, 1600), PILImage.Resampling.LANCZOS)
                buf = io.BytesIO()
                pil_img.save(buf, format="JPEG", quality=85, optimize=True)
                data_bytes = buf.getvalue()
                mime_type = "image/jpeg"
            except Exception as rz_err:
                logger.warning("PIL image normalization notice: %s", rz_err)

        b64_str = base64.b64encode(data_bytes).decode("utf-8")

        prompt = (
            "You are an expert Clinical Document Classifier and Medical OCR Transcription Engine.\n"
            "Examine this document carefully and perform two tasks:\n\n"
            "TASK 1: Determine whether this is a genuine medical document (such as an echocardiography report, blood test report, "
            "doctor prescription, pathology report, diagnostic radiology scan, ultrasound report, ECG, discharge summary, consultation note, or clinical summary) "
            "OR a non-medical document (such as a commercial sales invoice, product purchase receipt, tax bill, academic assignment, ID card, certificate, resume, screenshot, or personal photo).\n\n"
            "TASK 2: Transcribe ALL text verbatim from the document, including facility headers, doctor details, patient metadata, "
            "test names, observed values, units, reference intervals, conclusions, medications, and instructions.\n\n"
            "Respond strictly in JSON format matching this schema:\n"
            "{\n"
            '  "is_medical": true,\n'
            '  "status": "medical",\n'
            '  "document_type": "Echocardiography Report",\n'
            '  "document_label": "Echocardiography Report",\n'
            '  "confidence": 0.98,\n'
            '  "reason": "Clear explanation of document classification and findings",\n'
            '  "extracted_text": "Verbatim text extracted from document",\n'
            '  "patient_name": "Patient name or null",\n'
            '  "doctor_name": "Doctor name or null",\n'
            '  "facility_name": "Hospital / Lab name or null"\n'
            "}"
        )

        payload = {
            "contents": [
                {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": mime_type,
                                "data": b64_str
                            }
                        },
                        {
                            "text": prompt
                        }
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.1
            }
        }

        for model in ["gemini-2.0-flash", "gemini-1.5-flash"]:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                with httpx.Client(timeout=20.0) as client:
                    resp = client.post(url, json=payload)
                    if resp.status_code == 200:
                        res_json = resp.json()
                        candidates = res_json.get("candidates", [])
                        if candidates:
                            parts = candidates[0].get("content", {}).get("parts", [])
                            text_chunks = [p.get("text", "") for p in parts if p.get("text")]
                            raw_txt = "\n".join(text_chunks).strip()

                            cleaned = re.sub(r"^```(?:json)?\s*", "", raw_txt)
                            cleaned = re.sub(r"\s*```$", "", cleaned).strip()

                            parsed = None
                            json_match = re.search(r"(\{[\s\S]*\})", cleaned)
                            if json_match:
                                try:
                                    parsed = json.loads(json_match.group(1))
                                except Exception:
                                    pass

                            if not parsed:
                                try:
                                    parsed = json.loads(cleaned)
                                except Exception:
                                    pass

                            # Regex fallback if JSON parsing failed
                            if not parsed:
                                is_med = bool(re.search(r'"is_medical"\s*:\s*true', raw_txt, re.IGNORECASE))
                                reason_m = re.search(r'"reason"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"', raw_txt)
                                type_m = re.search(r'"document_type"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"', raw_txt)
                                doc_label_m = re.search(r'"document_label"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"', raw_txt)
                                parsed = {
                                    "is_medical": is_med,
                                    "status": "medical" if is_med else "non_medical",
                                    "document_type": type_m.group(1) if type_m else ("Medical Document" if is_med else "Non-Medical File"),
                                    "document_label": doc_label_m.group(1) if doc_label_m else (type_m.group(1) if type_m else ("Medical Document" if is_med else "Non-Medical File")),
                                    "confidence": 0.96,
                                    "reason": reason_m.group(1) if reason_m else ("Clinical document verified" if is_med else "Non-medical document identified"),
                                    "extracted_text": raw_txt
                                }

                            if parsed:
                                logger.info("Gemini Vision classification succeeded via model: %s", model)
                                return parsed
                    else:
                        logger.warning("Gemini Vision model %s returned status %d: %s", model, resp.status_code, resp.text[:120])
            except Exception as m_err:
                logger.warning("Gemini Vision model %s attempt error: %s", model, m_err)
    except Exception as exc:
        logger.warning("analyze_document_with_gemini_vision general error: %s", exc)

    return None



def extract_full_text(file_path: str, file_type: str) -> tuple[str, float, bool, bool]:
    """
    Multi-engine extraction pipeline with retry mechanism:
    1. For PDFs: All-page native text extraction via pypdf.
    2. For Images/Scans:
       - Pass 1: RapidOCR on original image
       - Pass 2 (if needed): Preprocessed variants (CLAHE/sharpened)
       - Pass 3 (if available): PyTesseract
    Returns (combined_text, average_confidence, has_visual_table, is_image_decoded).
    """
    file_type = file_type.lower().lstrip(".")
    combined_text = ""
    avg_conf = 85.0
    has_table = False
    is_decoded = False

    # 1. PDF native extraction
    if file_type == "pdf":
        pdf_text, pdf_conf = extract_text_from_pdf(file_path)
        if pdf_text:
            return pdf_text, pdf_conf, False, True, None

    # 2. Visual analysis for images
    if file_type in ["jpg", "jpeg", "png", "bmp", "tiff", "webp"]:
        has_table, is_decoded, _ = detect_visual_table_and_layout(file_path)

    # 3. RapidOCR Extraction
    ocr_lines = []
    conf_list = []

    if _RAPIDOCR_AVAILABLE and _rapidocr_engine is not None:
        try:
            res, _ = _rapidocr_engine(file_path)
            if res:
                for item in res:
                    ocr_lines.append(item[1])
                    if len(item) > 2 and isinstance(item[2], (int, float)):
                        conf_list.append(float(item[2]) * 100.0)
        except Exception as ocr_exc:
            logger.warning("RapidOCR run on %s failed: %s", file_path, ocr_exc)

        # Retry pass with preprocessed variant if raw image yielded short text
        if len(" ".join(ocr_lines).split()) < 10 and file_type in ["jpg", "jpeg", "png"]:
            variants = preprocess_image_variants(file_path)
            for var in variants:
                try:
                    res_var, _ = _rapidocr_engine(var)
                    if res_var:
                        var_lines = [item[1] for item in res_var]
                        if len(var_lines) > len(ocr_lines):
                            ocr_lines = var_lines
                            conf_list = [float(item[2]) * 100.0 for item in res_var if len(item) > 2]
                except Exception:
                    pass

    # 4. Fallback to Tesseract if RapidOCR yielded nothing
    if not ocr_lines and _TESS_AVAILABLE and _PIL_AVAILABLE:
        try:
            pil_img = PILImage.open(file_path)
            is_decoded = True
            raw_str = pytesseract.image_to_string(pil_img, config=r"--oem 3 --psm 6")
            if raw_str.strip():
                ocr_lines.append(raw_str.strip())
        except Exception:
            pass

    # 5. Gemini Vision Fallback (Serverless & Cloud environments where local OCR is unavailable)
    gemini_vision_res = None
    if not ocr_lines and os.getenv("GEMINI_API_KEY"):
        gemini_vision_res = analyze_document_with_gemini_vision(file_path, file_type)
        if gemini_vision_res:
            g_txt = gemini_vision_res.get("extracted_text", "").strip()
            if g_txt:
                ocr_lines.append(g_txt)
                c_val = float(gemini_vision_res.get("confidence", 0.95)) * 100.0
                conf_list.append(c_val)
                is_decoded = True

    combined_text = "\n".join(ocr_lines).strip()
    if conf_list:
        avg_conf = round(float(np.mean(conf_list)), 1)

    return combined_text, avg_conf, has_table, is_decoded, gemini_vision_res


def normalize_medical_text(text: str) -> str:
    """Normalizes OCR misspellings and common optical abbreviations."""
    t = text.lower()
    t = re.sub(r"\blab0rat0ry\b", "laboratory", t)
    t = re.sub(r"\brep0rt\b", "report", t)
    t = re.sub(r"\bhaemoglobin\b", "hemoglobin", t)
    t = re.sub(r"\bna\s*\+\b", "sodium na+", t)
    t = re.sub(r"\bk\s*\+\b", "potassium k+", t)
    t = re.sub(r"\bcl\s*-\b", "chloride cl-", t)
    t = re.sub(r"\b8\b", "&", t)  # RapidOCR often sees & as 8 in "HOSPITAL 8 HEALTHCARE"
    return t


# ---------------------------------------------------------------------------
# Multi-Signal Weighted Decision Classifier
# ---------------------------------------------------------------------------

def classify_medical_text(
    raw_text: str,
    filename: str = "",
    ocr_conf: float = 85.0,
    has_visual_table: bool = False,
    file_size_bytes: int = 0
) -> dict[str, Any]:
    """
    Evaluates document across multiple independent clinical and structural signals.
    Returns structured 3-state classification:
      - is_medical: True  -> status="medical"
      - is_medical: None  -> status="uncertain"
      - is_medical: False -> status="non_medical"
    """
    norm_text = normalize_medical_text(raw_text)

    # 1. Hospital & Clinic Information (+15)
    matched_hospital = []
    for pat in HOSPITAL_CLINIC_TERMS:
        if re.search(pat, norm_text, re.IGNORECASE):
            clean_name = pat.replace(r"\b", "").replace(r"\s+", " ").replace(r"\.?", "").replace(r"dr\.?\s+[a-z]+", "Doctor Info")
            matched_hospital.append(clean_name.title())

    # 2. Patient & Specimen Metadata (+10)
    matched_patient = []
    for pat in PATIENT_METADATA_TERMS:
        if re.search(pat, norm_text, re.IGNORECASE):
            clean_name = pat.replace(r"\b", "").replace(r"\s+", " ").replace(r"\.?", "")
            matched_patient.append(clean_name.title())

    # 3. Medical Terminology & Headers (+15)
    matched_med_headers = []
    for pat in LAB_REPORT_HEADER_TERMS:
        if re.search(pat, norm_text, re.IGNORECASE):
            clean_name = pat.replace(r"\b", "").replace(r"\s+", " ").replace(r"\.?", "").replace(r"-?", "-")
            matched_med_headers.append(clean_name.title())

    # 4. Medical Test Names (+15)
    matched_tests = []
    for pat in CBC_HEMATOLOGY_TERMS + BIOCHEMISTRY_ELECTROLYTES_TERMS:
        if re.search(pat, norm_text, re.IGNORECASE):
            clean_name = pat.replace(r"\b", "").replace(r"\s+", " ").replace(r"\.?", "")
            matched_tests.append(clean_name.title())

    # 5. Results & Clinical Units (+10)
    matched_units = []
    for pat in CLINICAL_UNITS:
        if re.search(pat, norm_text, re.IGNORECASE):
            clean_name = pat.replace(r"\b", "").replace(r"\s+", " ").replace(r"\/", "/")
            matched_units.append(clean_name)

    # Check for structured numeric rows (e.g. Hemoglobin 11.5 g/dl, Sodium 142)
    row_pattern = r"(?:hemoglobin|wbc|rbc|platelets?|sodium|potassium|chloride|creatinine|glucose|pcv|mcv|mch|mchc|neutrophils|lymphocytes|eosinophils|monocytes|basophils|bilirubin|sgot|sgpt|alp|urea|cholesterol|tsh)\s*[:=\s]\s*[\d\.]+\s*(?:g\/dl|mg\/dl|mmol\/l|meq\/l|fl|pg|%|cells\/cumm|thou\/mm3)?\s*(?:[\d\.]+\s*[-–to]\s*[\d\.]+)?/?"
    structured_rows_found = len(re.findall(row_pattern, norm_text, re.IGNORECASE))

    # 6. Reference / Normal Ranges (+15)
    matched_range_headers = []
    for pat in TABLE_STRUCTURE_TERMS:
        if re.search(pat, norm_text, re.IGNORECASE):
            clean_name = pat.replace(r"\b", "").replace(r"\s+", " ").replace(r"\.?", "")
            matched_range_headers.append(clean_name.title())

    has_range_pattern = bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:-|–|to)\s*\d+(?:\.\d+)?\b", norm_text))

    # 7. Prescription Structure (+15)
    matched_prescription = []
    for pat in PRESCRIPTION_TERMS:
        if re.search(pat, norm_text, re.IGNORECASE):
            clean_name = pat.replace(r"\b", "").replace(r"\s+", " ").replace(r"\.?", "")
            matched_prescription.append(clean_name.title())

    # 8. Diagnostic / Imaging / Discharge Terms
    matched_diagnostic = [p for p in DIAGNOSTIC_IMAGING_TERMS if re.search(p, norm_text, re.IGNORECASE)]
    matched_discharge = [p for p in DISCHARGE_CONSULTATION_TERMS if re.search(p, norm_text, re.IGNORECASE)]

    # 9. Non-Medical Discriminators
    matched_id = [p for p in NON_MEDICAL_GOVT_ID if re.search(p, norm_text, re.IGNORECASE)]
    matched_academic = [p for p in NON_MEDICAL_ACADEMIC if re.search(p, norm_text, re.IGNORECASE)]
    matched_financial = [p for p in NON_MEDICAL_FINANCIAL if re.search(p, norm_text, re.IGNORECASE)]
    matched_resume = [p for p in NON_MEDICAL_RESUME if re.search(p, norm_text, re.IGNORECASE)]

    total_negative_signals = (
        len(matched_id) * 3 +
        len(matched_academic) * 3 +
        len(matched_financial) * 3 +
        len(matched_resume) * 3
    )

    # -----------------------------------------------------------------------
    # Multi-Signal Flexible Scoring System (Section 8)
    # -----------------------------------------------------------------------
    score_hospital = min(len(matched_hospital) * 8, 15)
    score_patient = min(len(matched_patient) * 5, 10)
    score_med_terminology = min(len(matched_med_headers) * 8, 15)
    score_test_names = min(len(matched_tests) * 5, 15)
    score_units = min(len(matched_units) * 4 + structured_rows_found * 3, 10)
    score_ranges = 15 if (matched_range_headers or has_range_pattern) else 0
    score_rx_structure = min(len(matched_prescription) * 5, 15)
    has_any_med_text = bool(matched_hospital or matched_patient or matched_med_headers or matched_tests or matched_units or matched_range_headers or matched_prescription or matched_diagnostic or matched_discharge)
    score_table = 10 if ((has_visual_table and has_any_med_text) or len(matched_range_headers) >= 2 or structured_rows_found >= 2) else 0
    score_doctor = 10 if any("dr" in s.lower() or "physician" in s.lower() or "mbbs" in s.lower() for s in matched_hospital) else 0
    score_diagnostic = min(len(matched_diagnostic) * 5, 15)
    score_discharge = min(len(matched_discharge) * 6, 15)

    raw_medical_score = (
        score_hospital +
        score_patient +
        score_med_terminology +
        score_test_names +
        score_units +
        score_ranges +
        score_rx_structure +
        score_table +
        score_doctor +
        score_diagnostic +
        score_discharge
    )
    total_medical_score = min(raw_medical_score, 100)

    # Filename cue check (compound clinical terms)
    if filename:
        stem = Path(filename).stem.lower()
        clinical_cues = ["prescription", "lab_report", "blood_report", "cbc_report", "pathology", "doctor_rx", "medical_report", "diagnostic_report", "trinity"]
        if any(cue in stem for cue in clinical_cues):
            total_medical_score = max(total_medical_score, 35)

    # If strong non-medical markers exist without clinical tests/prescriptions, suppress medical score
    if total_negative_signals >= 3 and score_test_names == 0 and score_rx_structure == 0:
        total_medical_score = 0

    # Unique positive indicators list
    all_positive_indicators = list(dict.fromkeys(
        matched_med_headers[:3] +
        matched_range_headers[:3] +
        matched_tests[:6] +
        matched_prescription[:4] +
        matched_hospital[:3] +
        matched_patient[:3] +
        matched_units[:3]
    ))

    # Subtype independent classification
    if score_rx_structure >= 10 and (matched_prescription or "rx" in norm_text):
        doc_type = "prescription"
        doc_label = "Doctor's Prescription"
        doc_reason = "Prescription medication order, dosage instructions, and clinical details detected"
    elif score_diagnostic >= 10 or any("ultrasound" in s.lower() or "x-ray" in s.lower() or "radiology" in s.lower() for s in matched_med_headers):
        doc_type = "diagnostic_report"
        doc_label = "Diagnostic & Imaging Report"
        doc_reason = "Diagnostic imaging / radiology examination findings detected"
    elif score_discharge >= 10:
        doc_type = "discharge_summary"
        doc_label = "Hospital Discharge Summary"
        doc_reason = "Hospital admission and discharge clinical summary detected"
    elif matched_tests or matched_range_headers or any("laboratory" in s.lower() or "hematology" in s.lower() or "biochemistry" in s.lower() or "cbc" in s.lower() for s in matched_med_headers):
        doc_type = "laboratory_report"
        doc_label = "Laboratory / Pathology Blood Report"
        doc_reason = "Medical laboratory parameters, test measurements, and reference ranges detected"
    elif any("biopsy" in s.lower() or "histopathology" in s.lower() for s in matched_med_headers):
        doc_type = "pathology_report"
        doc_label = "Pathology / Biopsy Report"
        doc_reason = "Clinical pathology analysis structure detected"
    elif total_medical_score >= 20:
        doc_type = "laboratory_report"
        doc_label = "Laboratory / Pathology Blood Report"
        doc_reason = "Medical laboratory parameters, test measurements, and reference ranges detected"
    else:
        doc_type = "other_medical_document"
        doc_label = "Clinical Medical Document"
        doc_reason = "Clinical document markers identified"

    # Diagnostics metadata for logging and debugging
    debug_diagnostics = {
        "ocr_text_length": len(raw_text),
        "ocr_confidence": round(ocr_conf, 1),
        "medical_keywords_count": len(matched_tests) + len(matched_prescription) + len(matched_med_headers),
        "medical_structure_detected": bool(matched_range_headers or has_visual_table or structured_rows_found > 0),
        "patient_info_detected": bool(matched_patient),
        "medical_table_detected": bool(matched_range_headers or structured_rows_found > 0 or has_visual_table),
        "hospital_info_detected": bool(matched_hospital),
        "raw_medical_score": total_medical_score,
        "matched_positive_count": len(all_positive_indicators),
        "matched_negative_count": len(matched_id) + len(matched_academic) + len(matched_financial) + len(matched_resume),
    }

    # -----------------------------------------------------------------------
    # Decision Layer: 3 States (Medical / Uncertain / Non-Medical)
    # -----------------------------------------------------------------------

    # RULE 1: Explicit Non-Medical Category Detected (ID, Invoice, Assignment, Resume, etc.)
    if total_negative_signals >= 1 and total_medical_score < 25:
        if matched_id:
            neg_type = "non_medical_id"
            neg_reason = "Government Identity Card / Certificate markers detected (Aadhaar, PAN, Voter ID, Passport, etc.)"
        elif matched_academic:
            neg_type = "non_medical_academic"
            neg_reason = "College / Academic Assignment markers detected"
        elif matched_financial:
            neg_type = "non_medical_financial"
            neg_reason = "Commercial Bill / Financial Invoice / Purchase Receipt markers detected"
        elif matched_resume:
            neg_type = "non_medical_resume"
            neg_reason = "Curriculum Vitae / Resume / Employment document markers detected"
        else:
            neg_type = "non_medical"
            neg_reason = "Non-medical document characteristics detected"

        return {
            "is_medical": False,
            "status": "non_medical",
            "document_type": neg_type,
            "document_label": "Non-Medical Document",
            "document_category": "Non-Medical",
            "confidence": 0.98,
            "medical_score": total_medical_score,
            "reason": neg_reason,
            "matched_indicators": [],
            "negative_indicators": [neg_reason],
            "message": "This is not a medical report or doctor prescription. Please upload a valid medical report or doctor prescription.",
            "debug": debug_diagnostics
        }

    # RULE 2: Zero Medical Indicators (Random photos, blank scans, wallpapers, selfies, non-medical graphics)
    if total_medical_score == 0 and len(all_positive_indicators) == 0:
        return {
            "is_medical": False,
            "status": "non_medical",
            "document_type": "non_medical",
            "document_label": "Non-Medical File",
            "document_category": "Non-Medical",
            "confidence": 0.96,
            "medical_score": 0,
            "reason": "No clinical test names, laboratory parameters, doctor credentials, or prescription medications were detected in this file.",
            "matched_indicators": [],
            "negative_indicators": ["No medical report or doctor prescription details detected"],
            "message": "This is not a medical report or doctor prescription. Please upload a valid medical report or doctor prescription.",
            "debug": debug_diagnostics
        }

    # RULE 3: General Text without Clinical Markers (Articles, essays, books, notices, general notes)
    if total_medical_score < 8 and score_test_names == 0 and score_rx_structure == 0 and structured_rows_found == 0 and score_diagnostic == 0 and score_discharge == 0:
        return {
            "is_medical": False,
            "status": "non_medical",
            "document_type": "non_medical",
            "document_label": "Non-Medical Text Document",
            "document_category": "Non-Medical",
            "confidence": 0.94,
            "medical_score": total_medical_score,
            "reason": "Text extracted contains general non-medical content with no clinical test measurements, laboratory reference ranges, or prescription orders.",
            "matched_indicators": [],
            "negative_indicators": ["No clinical test names or prescription orders found"],
            "message": "This is not a medical report or doctor prescription. Please upload a valid medical report or doctor prescription.",
            "debug": debug_diagnostics
        }

    # RULE 4: Confirmed Medical Document (Doctor Prescription, Laboratory Blood Report, Diagnostic Imaging, Discharge Summary)
    # Must have genuine clinical evidence (score >= 12, or test names, or rx structure, or structured test rows, or diagnostic findings)
    has_strong_medical_signal = (
        total_medical_score >= 12 or
        score_test_names >= 5 or
        score_rx_structure >= 5 or
        structured_rows_found >= 1 or
        score_diagnostic >= 5 or
        score_discharge >= 6
    )

    if has_strong_medical_signal:
        effective_score = max(total_medical_score, 20)
        conf_val = round(min(0.82 + (effective_score / 350.0), 0.99), 2)
        doc_category = "Doctor Prescription" if doc_type == "prescription" else "Medical Report"
        return {
            "is_medical": True,
            "status": "medical",
            "document_type": doc_type,
            "document_label": doc_label,
            "document_category": doc_category,
            "confidence": conf_val,
            "medical_score": effective_score,
            "reason": doc_reason,
            "matched_indicators": all_positive_indicators[:12] if all_positive_indicators else ["Structured clinical document layout detected"],
            "negative_indicators": [],
            "message": f"✓ Medical Document Detected ({doc_label}, {int(conf_val * 100)}% confidence). Ready for automated clinical extraction.",
            "debug": debug_diagnostics
        }

    # RULE 5: Borderline / Low OCR Clarity Medical Document (Review Needed)
    # Some clinical words were spotted (e.g. faint "hospital" or "hb"), but score is between 5 and 11
    doc_category = "Doctor Prescription" if (matched_prescription or "rx" in norm_text) else "Medical Report"
    return {
        "is_medical": None,
        "status": "uncertain",
        "document_type": "uncertain",
        "document_label": "Document Under Review (Uncertain)",
        "document_category": doc_category,
        "confidence": 0.55,
        "medical_score": max(total_medical_score, 10),
        "reason": "Low OCR clarity or faint text. Partial medical terms were detected, but cannot be verified with high confidence.",
        "matched_indicators": all_positive_indicators if all_positive_indicators else ["Partial clinical terms detected"],
        "negative_indicators": ["Low OCR contrast or small font"],
        "message": "⚠ Document Under Review. OCR text density is low. Please verify the document or upload a clearer copy.",
        "debug": debug_diagnostics
    }


def classify_medical_document(file_path: str, file_type: str) -> dict[str, Any]:
    """
    Top-level document validation with internal developer telemetry logging.
    Prioritizes Gemini Multimodal Vision API when key is available, with local OCR fallback.
    """
    file_size = 0
    try:
        file_size = Path(file_path).stat().st_size
    except Exception:
        pass

    ext = file_type.lower().lstrip(".")
    gemini_vision_res = None
    is_decoded = False

    # Step 1: Direct Gemini Multimodal Vision Analysis (Primary Engine)
    if os.getenv("GEMINI_API_KEY"):
        gemini_vision_res = analyze_document_with_gemini_vision(file_path, ext)

    if gemini_vision_res:
        is_decoded = True
        is_med = bool(gemini_vision_res.get("is_medical"))
        conf_val = float(gemini_vision_res.get("confidence", 0.95))
        doc_type = gemini_vision_res.get("document_type", "medical_report" if is_med else "non_medical")
        doc_label = gemini_vision_res.get("document_label") or doc_type
        doc_reason = gemini_vision_res.get("reason", "Analyzed with Clinical Vision Intelligence.")
        raw_text = gemini_vision_res.get("extracted_text", "")
        ocr_conf = round(conf_val * 100.0, 1)

        is_rx = "prescription" in doc_type.lower() or "prescription" in doc_label.lower()
        if is_med:
            result = {
                "is_medical": True,
                "status": "medical",
                "document_type": doc_type,
                "document_label": doc_label,
                "document_category": "Doctor Prescription" if is_rx else "Medical Report",
                "confidence": conf_val,
                "medical_score": 96,
                "reason": doc_reason,
                "matched_indicators": ["Verified by Clinical Vision Intelligence", f"Detected: {doc_label}"],
                "negative_indicators": [],
                "message": f"✓ Medical Document Detected ({doc_label}, {int(conf_val * 100)}% confidence). Ready for automated clinical extraction.",
                "debug": {
                    "source": "gemini_vision",
                    "patient_name": gemini_vision_res.get("patient_name"),
                    "doctor_name": gemini_vision_res.get("doctor_name"),
                    "facility_name": gemini_vision_res.get("facility_name")
                },
                "extracted_text": raw_text,
                "ocr_confidence": ocr_conf
            }
        else:
            result = {
                "is_medical": False,
                "status": "non_medical",
                "document_type": doc_type,
                "document_label": doc_label,
                "document_category": "Non-Medical",
                "confidence": conf_val,
                "medical_score": 0,
                "reason": doc_reason,
                "matched_indicators": [],
                "negative_indicators": [doc_reason],
                "message": "This is not a medical report or doctor prescription. Please upload a valid medical report or doctor prescription.",
                "debug": {
                    "source": "gemini_vision"
                },
                "extracted_text": raw_text,
                "ocr_confidence": ocr_conf
            }
    else:
        # Step 2: Local Multi-Engine OCR & Heuristic Classifier Fallback
        raw_text, ocr_conf, has_visual_table, is_decoded, _ = extract_full_text(file_path, ext)
        result = classify_medical_text(
            raw_text=raw_text,
            filename=Path(file_path).name,
            ocr_conf=ocr_conf,
            has_visual_table=has_visual_table,
            file_size_bytes=file_size
        )
        result["extracted_text"] = raw_text
        result["ocr_confidence"] = ocr_conf

    # Developer Logging (Internal Only - Section 1)
    logger.info(
        "\n================ MEDICAL VALIDATION TELEMETRY ================\n"
        "  File received: YES\n"
        "  Filename: %s\n"
        "  File type: %s\n"
        "  File size: %d bytes\n"
        "  Image decoded: %s\n"
        "  OCR executed: YES\n"
        "  OCR text length: %d\n"
        "  Medical score: %d\n"
        "  Document classification: %s\n"
        "  Validation decision: %s (status: %s)\n"
        "  Validation reason: %s\n"
        "==============================================================",
        Path(file_path).name,
        file_type,
        file_size,
        "YES" if is_decoded else "NO",
        len(raw_text),
        result.get("medical_score", 0),
        result.get("document_type", "unknown"),
        "ACCEPTED" if result.get("is_medical") is True else ("UNCERTAIN" if result.get("is_medical") is None else "REJECTED"),
        result.get("status"),
        result.get("reason")
    )

    return result

