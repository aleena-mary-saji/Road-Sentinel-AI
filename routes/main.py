import base64
import os
import traceback
import uuid
from datetime import datetime

from flask import (
    Blueprint, render_template, request, redirect,
    url_for, flash, current_app
)
from flask_login import login_required, current_user

from extensions import db
from models import ImageUpload, LicensePlate, VehicleRecognition, RoadDamage, Alert
from model_utils import ModelNotFoundError
from plate_detection import run_plate_detection
from road_damage_detection import run_damage_detection

main_bp = Blueprint("main", __name__)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg"}


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@main_bp.route("/")
def index():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


@main_bp.route("/dashboard")
@login_required
def dashboard():
    my_images = ImageUpload.query.filter_by(UserId=current_user.UserId)
    vehicle_count = my_images.filter_by(ImageType="vehicle").count()
    road_count = my_images.filter_by(ImageType="road").count()

    recent_images = (
        my_images.order_by(ImageUpload.UploadDate.desc()).limit(5).all()
    )

    return render_template(
        "dashboard.html",
        vehicle_count=vehicle_count,
        road_count=road_count,
        recent_images=recent_images,
    )


@main_bp.route("/capture")
@login_required
def capture():
    return render_template("capture.html")


def _save_incoming_image(upload_dir):
    """Pulls either a camera capture (base64) or a file upload out of the
    request and saves it. Returns (filename, source_used) or (None, None)
    if nothing usable was provided."""
    uploaded_file = request.files.get("file")
    image_data = request.form.get("image_data")

    if uploaded_file and uploaded_file.filename:
        if not allowed_file(uploaded_file.filename):
            return None, "bad_extension"
        ext = uploaded_file.filename.rsplit(".", 1)[1].lower()
        filename = f"{uuid.uuid4().hex}.{ext}"
        uploaded_file.save(os.path.join(upload_dir, filename))
        return filename, "upload"

    if image_data:
        try:
            header, encoded = image_data.split(",", 1)
            binary = base64.b64decode(encoded)
        except (ValueError, base64.binascii.Error):
            return None, "bad_data"
        filename = f"{uuid.uuid4().hex}.jpg"
        with open(os.path.join(upload_dir, filename), "wb") as f:
            f.write(binary)
        return filename, "camera"

    return None, None


@main_bp.route("/upload", methods=["POST"])
@login_required
def upload():
    mode = request.form.get("mode", "plate")  # 'plate' or 'damage'
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)

    filename, source = _save_incoming_image(upload_dir)
    if filename is None:
        if source == "bad_extension":
            flash("Unsupported file type. Please use JPG or PNG.", "error")
        else:
            flash("Please capture a photo or choose a file to upload.", "error")
        return redirect(url_for("main.capture"))

    source_path = os.path.join(upload_dir, filename)

    image_record = ImageUpload(
        UserId=current_user.UserId,
        ImagePath=filename,
        ImageType="vehicle" if mode == "plate" else "road",
        ProcessStatus="Pending",
    )
    db.session.add(image_record)
    db.session.commit()

    if mode == "plate":
        return _handle_plate_upload(image_record, source_path, upload_dir)
    else:
        return _handle_damage_upload(image_record, source_path, upload_dir)


def _handle_plate_upload(image_record, source_path, upload_dir):
    try:
        result = run_plate_detection(
            source_path, upload_dir, model_path=current_app.config["PLATE_MODEL_PATH"]
        )
    except ModelNotFoundError:
        image_record.ProcessStatus = "Failed"
        db.session.commit()
        flash(
            "The plate detection model isn't set up yet - place your "
            "trained YOLO weights at models/plate_best.pt.",
            "error",
        )
        return redirect(url_for("main.capture"))
    except Exception as exc:
        image_record.ProcessStatus = "Failed"
        db.session.commit()
        traceback.print_exc()
        flash(f"Couldn't process that image: {exc} ({type(exc).__name__})", "error")
        return redirect(url_for("main.capture"))

    vehicle_rows = []

    for det in result["detections"]:
        plate = LicensePlate(
            ImageId=image_record.ImageId,
            DetectedPlateImage=os.path.basename(det["crop_path"]),
            BoundingBox=",".join(str(v) for v in det["box"]),
            DetectionModel="YOLOv8",
            ConfidenceScore=det["confidence"],
        )
        db.session.add(plate)
        db.session.flush()  # need plate.PlateId before creating the recognition row

        is_readable = det["plate_text"] != "NOT_READABLE"

        # Blacklist propagation: if this same plate number was ever
        # flagged blacklisted before, carry that flag forward and raise
        # an alert for the repeat sighting.
        previously_blacklisted = False
        if is_readable:
            previously_blacklisted = (
                VehicleRecognition.query.filter_by(
                    VehicleNumber=det["plate_text"], IsBlacklisted=True
                ).first()
                is not None
            )

        vehicle = VehicleRecognition(
            PlateId=plate.PlateId,
            VehicleNumber=det["plate_text"],
            OCRConfidence=det["confidence"],
            IsBlacklisted=previously_blacklisted,
            EntryTime=datetime.utcnow(),
            Status="Verified" if is_readable else "Unreadable",
        )
        db.session.add(vehicle)
        db.session.flush()

        if previously_blacklisted:
            alert = Alert(
                VehicleId=vehicle.VehicleId,
                AlertType="Vehicle",
                AlertMessage=f"Blacklisted vehicle {det['plate_text']} detected again.",
            )
            db.session.add(alert)

        vehicle_rows.append(vehicle)

    image_record.ProcessStatus = "Processed"
    db.session.commit()

    return render_template(
        "result_plate.html",
        vehicles=vehicle_rows,
        annotated_image=os.path.basename(result["annotated_path"]),
    )


def _handle_damage_upload(image_record, source_path, upload_dir):
    lat = request.form.get("latitude") or None
    lon = request.form.get("longitude") or None

    try:
        result = run_damage_detection(
            source_path, upload_dir, model_path=current_app.config["DAMAGE_MODEL_PATH"]
        )
    except ModelNotFoundError:
        image_record.ProcessStatus = "Failed"
        db.session.commit()
        flash(
            "The road damage model isn't set up yet - place your "
            "trained YOLO weights at models/damage_best.pt.",
            "error",
        )
        return redirect(url_for("main.capture"))
    except Exception as exc:
        image_record.ProcessStatus = "Failed"
        db.session.commit()
        traceback.print_exc()
        flash(f"Couldn't process that image: {exc} ({type(exc).__name__})", "error")
        return redirect(url_for("main.capture"))

    damage_rows = []

    for det in result["detections"]:
        damage = RoadDamage(
            ImageId=image_record.ImageId,
            DamageType=det["damage_type"],
            Severity=det["severity"],
            Latitude=lat,
            Longitude=lon,
            Description=f"Detected via YOLO, confidence {det['confidence']:.2f}",
        )
        db.session.add(damage)
        db.session.flush()

        if det["severity"] == "High":
            alert = Alert(
                DamageId=damage.DamageId,
                AlertType="Damage",
                AlertMessage=(
                    f"High severity {det['damage_type']} detected"
                    + (f" at ({lat}, {lon})." if lat and lon else ".")
                ),
            )
            db.session.add(alert)

        damage_rows.append(damage)

    image_record.ProcessStatus = "Processed"
    db.session.commit()

    return render_template(
        "result_damage.html",
        damages=damage_rows,
        annotated_image=os.path.basename(result["annotated_path"]),
        latitude=lat,
        longitude=lon,
    )


@main_bp.route("/history")
@login_required
def history():
    images = (
        ImageUpload.query.filter_by(UserId=current_user.UserId)
        .order_by(ImageUpload.UploadDate.desc())
        .all()
    )
    return render_template("history.html", images=images)
