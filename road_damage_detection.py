"""
Road damage detection pipeline.

Runs a YOLO model trained to detect road surface damage (potholes,
cracks, surface wear - whatever classes your models/damage_best.pt
was trained on) and estimates a Low/Medium/High severity for each
detection.

Severity heuristic: there's no trained severity classifier here, so
severity is estimated from how much of the frame the damage occupies
(bounding box area / image area). This is a reasonable proxy - a
pothole filling a third of a close-up photo is more urgent than a
hairline crack in the corner - but it's sensitive to how close the
photo was taken from, so treat it as a starting heuristic, not a
calibrated measurement. Swap in a trained severity model later by
replacing estimate_severity() with a model call.
"""

import os
from datetime import datetime

import cv2

from model_utils import load_yolo_model

# Relative-area thresholds (fraction of total image area) for severity
SEVERITY_THRESHOLDS = {
    "Low": 0.04,      # below this -> Low
    "Medium": 0.12,    # below this -> Medium, above -> High
}


def estimate_severity(box, image_shape):
    x1, y1, x2, y2 = box
    h, w = image_shape[:2]
    box_area = max(0, x2 - x1) * max(0, y2 - y1)
    image_area = max(1, h * w)
    relative_area = box_area / image_area

    if relative_area < SEVERITY_THRESHOLDS["Low"]:
        return "Low"
    elif relative_area < SEVERITY_THRESHOLDS["Medium"]:
        return "Medium"
    return "High"


def run_damage_detection(image_path, output_dir, model_path):
    """Runs road damage detection on a single image.

    Returns:
        {
          "annotated_path": "<path to the full image with boxes drawn>",
          "detections": [
            {
              "damage_type": "<class name from the model, e.g. 'pothole'>",
              "severity": "Low" | "Medium" | "High",
              "confidence": <float>,
              "box": (x1, y1, x2, y2),
              "crop_path": "<path to the saved cropped damage image>",
            },
            ...
          ],
        }
    """
    model = load_yolo_model(model_path)

    img = cv2.imread(image_path)
    if img is None:
        raise ValueError("Could not read the image file.")

    output_img = img.copy()
    results = model(img, imgsz=640, conf=0.25, verbose=False)

    detections = []
    timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")

    severity_colors = {
        "Low": (0, 200, 0),
        "Medium": (0, 165, 255),
        "High": (0, 0, 255),
    }

    for r in results:
        names = r.names if hasattr(r, "names") else model.names

        for idx, box in enumerate(r.boxes):
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            conf = float(box.conf[0])
            cls_id = int(box.cls[0])
            damage_type = names.get(cls_id, f"class_{cls_id}") if isinstance(names, dict) else str(names[cls_id])

            severity = estimate_severity((x1, y1, x2, y2), img.shape)
            color = severity_colors[severity]

            cv2.rectangle(output_img, (x1, y1), (x2, y2), color, 3)
            label = f"{damage_type} ({severity})"
            cv2.putText(
                output_img, label, (x1, max(y1 - 10, 30)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2
            )

            crop = img[y1:y2, x1:x2]
            crop_filename = f"damage_crop_{timestamp}_{idx}.jpg"
            crop_path = os.path.join(output_dir, crop_filename)
            if crop.size > 0:
                cv2.imwrite(crop_path, crop)

            detections.append({
                "damage_type": damage_type,
                "severity": severity,
                "confidence": conf,
                "box": (x1, y1, x2, y2),
                "crop_path": crop_path,
            })

    annotated_filename = f"damage_annotated_{timestamp}.jpg"
    annotated_path = os.path.join(output_dir, annotated_filename)
    cv2.imwrite(annotated_path, output_img)

    return {"annotated_path": annotated_path, "detections": detections}
