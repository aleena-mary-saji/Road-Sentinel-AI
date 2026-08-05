"""
License plate detection + recognition pipeline.

YOLO (plate localization) + EasyOCR (text recognition), with:
  - duplicate/overlapping box merging
  - Indian-plate-aware text correction (letter/digit confusion,
    state-code lookalike correction, IND-badge stripping)

Model and OCR reader loading is handled by model_utils (shared with
road_damage_detection.py so YOLO weights for both models are cached
independently of one another).
"""

import os
import re
from datetime import datetime

import cv2

from model_utils import load_yolo_model, get_ocr_reader, warmup_model

# ==========================================
# Ambiguous character maps (position-aware fix)
# ==========================================
LETTER_TO_DIGIT = {
    "O": "0", "Q": "0", "D": "0",
    "I": "1", "L": "1",
    "Z": "2",
    "A": "4",
    "S": "5",
    "G": "6",
    "B": "8",
    "T": "7",
}

DIGIT_TO_LETTER = {
    "0": "O", "1": "I", "2": "Z", "4": "A",
    "5": "S", "6": "G", "8": "B", "7": "T",
}


def fix_segment(segment, want_digits):
    """Force a segment to be all-digits or all-letters using the
    confusion maps, character by character."""
    mapping = LETTER_TO_DIGIT if want_digits else DIGIT_TO_LETTER
    return "".join(mapping.get(ch, ch) for ch in segment)


# All real Indian state/UT vehicle registration codes. Used to fix the
# 2-letter state prefix when OCR confuses two visually similar LETTERS
# (e.g. "D" misread as "O") since fix_segment() can't catch that - both
# characters are valid letters, just the wrong one.
VALID_STATE_CODES = {
    "AN", "AP", "AR", "AS", "BR", "CG", "CH", "DD", "DL", "DN", "GA",
    "GJ", "HP", "HR", "JH", "JK", "KA", "KL", "LA", "LD", "MH", "ML",
    "MN", "MP", "MZ", "NL", "OD", "OR", "PB", "PY", "RJ", "SK", "TN",
    "TS", "TR", "UK", "UP", "UA", "WB", "BH",
}

LETTER_LOOKALIKES = {
    "O": "D", "D": "O",
    "Q": "O",
}


def fix_state_code(code):
    """If the 2-letter state code isn't a real code, try a single
    visually-similar-letter swap and only accept it if that swap lands
    on an actual valid state code."""
    if code in VALID_STATE_CODES:
        return code

    for i in range(len(code)):
        ch = code[i]
        if ch in LETTER_LOOKALIKES:
            candidate = code[:i] + LETTER_LOOKALIKES[ch] + code[i + 1:]
            if candidate in VALID_STATE_CODES:
                return candidate

    return code


# Indian plates come in two common shapes:
#   10 chars: LL DD LL DDDD   e.g. HR 26 DK 8337  (two-letter series)
#    9 chars: LL DD L DDDD    e.g. JK 08 H 0088   (single-letter series,
#                                                   common in J&K, HP, etc.)
PLATE_LAYOUTS = {
    9: {"letter_pos": [0, 1, 4], "digit_pos": [2, 3, 5, 6, 7, 8]},
    10: {"letter_pos": [0, 1, 4, 5], "digit_pos": [2, 3, 6, 7, 8, 9]},
}


def apply_plate_format(text):
    """Assumes text is already 9 or 10 chars matching a known Indian
    plate layout, and corrects each segment to the expected type
    (letter/digit), then fixes the state code against the real list."""
    length = len(text)
    if length == 9:
        state = fix_state_code(fix_segment(text[0:2], want_digits=False))
        rto = fix_segment(text[2:4], want_digits=True)
        series = fix_segment(text[4:5], want_digits=False)
        number = fix_segment(text[5:9], want_digits=True)
        return state + rto + series + number
    elif length == 10:
        state = fix_state_code(fix_segment(text[0:2], want_digits=False))
        rto = fix_segment(text[2:4], want_digits=True)
        series = fix_segment(text[4:6], want_digits=False)
        number = fix_segment(text[6:10], want_digits=True)
        return state + rto + series + number
    return text


def score_plate_window(window):
    """Scores (0-1, normalized) how well a window matches a known
    plate layout's letter/digit shape."""
    layout = PLATE_LAYOUTS.get(len(window))
    if layout is None:
        return -1

    score = 0
    for pos in layout["letter_pos"]:
        ch = window[pos]
        if ch.isalpha() or ch in DIGIT_TO_LETTER:
            score += 1
    for pos in layout["digit_pos"]:
        ch = window[pos]
        if ch.isdigit() or ch in LETTER_TO_DIGIT:
            score += 1
    return score / len(window)


def extract_plate_candidate(text):
    """Pulls the most plate-shaped 9 or 10 char substring out of text
    that may contain extra junk (badge text, screws, stickers, etc.)."""
    if len(text) in PLATE_LAYOUTS:
        return text

    if len(text) > 10:
        best_window = text[:10]
        best_score = -1
        # Check length 10 before 9 so equal-scoring matches prefer the
        # more common two-letter-series format on ties.
        for length in sorted(PLATE_LAYOUTS, reverse=True):
            for i in range(len(text) - length + 1):
                window = text[i:i + length]
                score = score_plate_window(window)
                if score > best_score:
                    best_score = score
                    best_window = window
        return best_window

    return text


def clean_plate(text):
    text = text.upper()
    text = re.sub(r"[^A-Z0-9]", "", text)

    # The blue "IND" badge on Indian plates sometimes gets read as part
    # of the plate text and glued on - strip it before anything else.
    text = text.replace("IND", "")

    candidate = extract_plate_candidate(text)

    if len(candidate) in PLATE_LAYOUTS:
        return apply_plate_format(candidate)

    return candidate


# ==========================================
# Box utilities (merge duplicate/overlapping detections)
# ==========================================
def box_iou(box_a, box_b):
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b

    inter_x1, inter_y1 = max(ax1, bx1), max(ay1, by1)
    inter_x2, inter_y2 = min(ax2, bx2), min(ay2, by2)

    inter_w = max(0, inter_x2 - inter_x1)
    inter_h = max(0, inter_y2 - inter_y1)
    inter_area = inter_w * inter_h

    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)

    union = area_a + area_b - inter_area
    return 0.0 if union == 0 else inter_area / union


def boxes_overlap(box_a, box_b, iou_threshold=0.5, containment_threshold=0.6):
    """True if boxes look like the same plate detected more than once -
    either by standard IoU, or by containment (a small box mostly
    inside a big one, which IoU alone can under-detect)."""
    if box_iou(box_a, box_b) > iou_threshold:
        return True

    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b

    inter_x1, inter_y1 = max(ax1, bx1), max(ay1, by1)
    inter_x2, inter_y2 = min(ax2, bx2), min(ay2, by2)
    inter_w = max(0, inter_x2 - inter_x1)
    inter_h = max(0, inter_y2 - inter_y1)
    inter_area = inter_w * inter_h

    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
    smaller_area = min(area_a, area_b)

    if smaller_area == 0:
        return False

    return (inter_area / smaller_area) > containment_threshold


def remove_duplicate_boxes(boxes, iou_threshold=0.5, containment_threshold=0.6):
    """Clusters boxes representing the same plate and returns one
    merged (union) box per cluster, as (x1, y1, x2, y2, conf)."""
    if boxes is None:
        return []

    candidates = []
    for box in boxes:
        x1, y1, x2, y2 = map(int, box.xyxy[0])
        conf = float(box.conf[0])
        candidates.append([x1, y1, x2, y2, conf])

    used = [False] * len(candidates)
    merged = []

    for i in range(len(candidates)):
        if used[i]:
            continue
        cluster = [candidates[i]]
        used[i] = True

        for j in range(i + 1, len(candidates)):
            if used[j]:
                continue
            if boxes_overlap(candidates[i][:4], candidates[j][:4],
                              iou_threshold, containment_threshold):
                cluster.append(candidates[j])
                used[j] = True

        x1 = min(c[0] for c in cluster)
        y1 = min(c[1] for c in cluster)
        x2 = max(c[2] for c in cluster)
        y2 = max(c[3] for c in cluster)
        conf = max(c[4] for c in cluster)
        merged.append((x1, y1, x2, y2, conf))

    return merged


# ==========================================
# Main entry point used by Flask routes
# ==========================================
def run_plate_detection(image_path, output_dir, model_path):
    """Runs plate detection + OCR on a single image.

    Returns:
        {
          "annotated_path": "<path to the full image with boxes drawn>",
          "detections": [
            {
              "plate_text": "<corrected plate string, or 'NOT_READABLE'>",
              "box": (x1, y1, x2, y2),
              "confidence": <float, YOLO detection confidence>,
              "crop_path": "<path to the saved cropped plate image>",
            },
            ...
          ],
        }
    """
    model = load_yolo_model(model_path)
    reader = get_ocr_reader()

    img = cv2.imread(image_path)
    if img is None:
        raise ValueError("Could not read the image file.")

    output_img = img.copy()
    results = model(img, imgsz=640, conf=0.25, verbose=False)
    if results is None:
        results = []

    detections = []
    timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")

    for r in results:
        unique_boxes = remove_duplicate_boxes(r.boxes)

        for idx, (x1, y1, x2, y2, conf) in enumerate(unique_boxes):
            h, w = img.shape[:2]

            pad_x, pad_y = 30, 20
            x1 = max(0, x1 - pad_x)
            y1 = max(0, y1 - pad_y)
            x2 = min(w, x2 + pad_x)
            y2 = min(h, y2 + pad_y)

            cv2.rectangle(output_img, (x1, y1), (x2, y2), (0, 255, 0), 3)

            plate_crop = img[y1:y2, x1:x2]
            if plate_crop.size == 0:
                continue

            crop_filename = f"plate_crop_{timestamp}_{idx}.jpg"
            crop_path = os.path.join(output_dir, crop_filename)
            cv2.imwrite(crop_path, plate_crop)

            # 2x is enough resolution boost for EasyOCR - 4x was quadrupling
            # pixel area for no real accuracy gain and made every OCR pass
            # noticeably slower.
            ocr_crop = cv2.resize(
                plate_crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC
            )
            gray = cv2.cvtColor(ocr_crop, cv2.COLOR_BGR2GRAY)
            gray = cv2.equalizeHist(gray)
            gray = cv2.GaussianBlur(gray, (3, 3), 0)

            _, thresh = cv2.threshold(
                gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
            )
            adaptive = cv2.adaptiveThreshold(
                gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY, 11, 2
            )
            inverted = cv2.bitwise_not(thresh)

            # Ordered so the variants that usually read best run first -
            # combined with the early-exit below, most plates only need
            # ONE EasyOCR pass instead of all four.
            versions = [thresh, adaptive, gray, inverted]
            best_text = ""

            for version in versions:
                try:
                    ocr_results = reader.readtext(
                        version,
                        allowlist="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
                        paragraph=False,
                    )
                    temp_text = ""
                    for item in ocr_results:
                        if item[2] > 0.30:
                            temp_text += item[1]
                    temp_text = clean_plate(temp_text)
                    if len(temp_text) > len(best_text):
                        best_text = temp_text

                    # A 9 or 10 char result already matches a known Indian
                    # plate layout - good enough to stop early instead of
                    # burning time on the remaining preprocessing variants.
                    if len(best_text) in PLATE_LAYOUTS:
                        break
                except Exception:
                    pass

            plate_text = best_text if best_text else "NOT_READABLE"

            cv2.putText(
                output_img, plate_text, (x1, max(y1 - 10, 30)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2
            )

            detections.append({
                "plate_text": plate_text,
                "box": (x1, y1, x2, y2),
                "confidence": conf,
                "crop_path": crop_path,
            })

    annotated_filename = f"annotated_{timestamp}.jpg"
    annotated_path = os.path.join(output_dir, annotated_filename)
    cv2.imwrite(annotated_path, output_img)

    return {"annotated_path": annotated_path, "detections": detections}
