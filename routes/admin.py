import csv
import os
import uuid
from functools import wraps

from flask import (
    Blueprint, render_template, redirect, url_for, flash,
    request, current_app, send_from_directory
)
from flask_login import login_required, current_user

from extensions import db
from models import User, ImageUpload, VehicleRecognition, RoadDamage, Alert, Report

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(f):
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            flash("Admin access is required for that page.", "error")
            return redirect(url_for("main.dashboard"))
        return f(*args, **kwargs)
    return wrapper


@admin_bp.route("/")
@admin_required
def dashboard():
    user_count = User.query.count()
    vehicle_count = VehicleRecognition.query.count()
    damage_count = RoadDamage.query.count()
    open_alerts = Alert.query.filter_by(IsResolved=False).count()

    recent_alerts = Alert.query.order_by(Alert.AlertDate.desc()).limit(6).all()

    return render_template(
        "admin_dashboard.html",
        user_count=user_count,
        vehicle_count=vehicle_count,
        damage_count=damage_count,
        open_alerts=open_alerts,
        recent_alerts=recent_alerts,
    )


# ---------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------
@admin_bp.route("/users")
@admin_required
def users():
    all_users = User.query.order_by(User.CreatedDate.desc()).all()
    return render_template("admin_users.html", users=all_users)


@admin_bp.route("/users/<int:user_id>/toggle-role", methods=["POST"])
@admin_required
def toggle_role(user_id):
    user = User.query.get_or_404(user_id)
    if user.UserId == current_user.UserId:
        flash("You can't change your own role.", "error")
        return redirect(url_for("admin.users"))

    user.Role = "User" if user.is_admin else "Admin"
    db.session.commit()
    flash(f"{user.Username}'s role is now {user.Role}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/toggle-status", methods=["POST"])
@admin_required
def toggle_status(user_id):
    user = User.query.get_or_404(user_id)
    if user.UserId == current_user.UserId:
        flash("You can't change your own account status.", "error")
        return redirect(url_for("admin.users"))

    user.Status = "Inactive" if user.is_active_account else "Active"
    db.session.commit()
    flash(f"{user.Username}'s status is now {user.Status}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.UserId == current_user.UserId:
        flash("You can't delete your own account.", "error")
        return redirect(url_for("admin.users"))

    db.session.delete(user)
    db.session.commit()
    flash(f"{user.Username} was deleted.", "success")
    return redirect(url_for("admin.users"))


# ---------------------------------------------------------------------
# Vehicles (license plate recognitions)
# ---------------------------------------------------------------------
@admin_bp.route("/vehicles")
@admin_required
def vehicles():
    records = (
        VehicleRecognition.query.join(VehicleRecognition.plate)
        .order_by(VehicleRecognition.EntryTime.desc())
        .all()
    )
    return render_template("admin_vehicles.html", records=records)


@admin_bp.route("/vehicles/<int:vehicle_id>/toggle-blacklist", methods=["POST"])
@admin_required
def toggle_blacklist(vehicle_id):
    vehicle = VehicleRecognition.query.get_or_404(vehicle_id)
    vehicle.IsBlacklisted = not vehicle.IsBlacklisted
    db.session.commit()
    state = "blacklisted" if vehicle.IsBlacklisted else "cleared"
    flash(f"{vehicle.VehicleNumber} marked as {state}.", "success")
    return redirect(url_for("admin.vehicles"))


# ---------------------------------------------------------------------
# Road damages
# ---------------------------------------------------------------------
@admin_bp.route("/damages")
@admin_required
def damages():
    records = RoadDamage.query.order_by(RoadDamage.DetectionDate.desc()).all()
    return render_template("admin_damages.html", records=records)


# ---------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------
@admin_bp.route("/alerts")
@admin_required
def alerts():
    all_alerts = Alert.query.order_by(Alert.AlertDate.desc()).all()
    return render_template("admin_alerts.html", alerts=all_alerts)


@admin_bp.route("/alerts/<int:alert_id>/resolve", methods=["POST"])
@admin_required
def resolve_alert(alert_id):
    alert = Alert.query.get_or_404(alert_id)
    alert.IsResolved = True
    db.session.commit()
    flash("Alert marked as resolved.", "success")
    return redirect(url_for("admin.alerts"))


# ---------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------
@admin_bp.route("/reports")
@admin_required
def reports():
    all_reports = Report.query.order_by(Report.GeneratedDate.desc()).all()
    return render_template("admin_reports.html", reports=all_reports)


@admin_bp.route("/reports/generate", methods=["POST"])
@admin_required
def generate_report():
    report_type = request.form.get("report_type", "Vehicle")
    reports_dir = current_app.config["REPORTS_FOLDER"]
    os.makedirs(reports_dir, exist_ok=True)

    filename = f"{report_type.lower()}_report_{uuid.uuid4().hex[:8]}.csv"
    filepath = os.path.join(reports_dir, filename)

    with open(filepath, "w", newline="") as f:
        writer = csv.writer(f)
        if report_type == "Vehicle":
            writer.writerow(["VehicleId", "VehicleNumber", "OCRConfidence",
                              "IsBlacklisted", "EntryTime", "Status"])
            for v in VehicleRecognition.query.order_by(VehicleRecognition.EntryTime.desc()).all():
                writer.writerow([v.VehicleId, v.VehicleNumber, v.OCRConfidence,
                                  v.IsBlacklisted, v.EntryTime, v.Status])
        elif report_type == "Road":
            writer.writerow(["DamageId", "DamageType", "Severity", "Latitude",
                              "Longitude", "DetectionDate", "Description"])
            for d in RoadDamage.query.order_by(RoadDamage.DetectionDate.desc()).all():
                writer.writerow([d.DamageId, d.DamageType, d.Severity, d.Latitude,
                                  d.Longitude, d.DetectionDate, d.Description])
        else:  # Summary
            writer.writerow(["Metric", "Count"])
            writer.writerow(["Users", User.query.count()])
            writer.writerow(["Vehicle detections", VehicleRecognition.query.count()])
            writer.writerow(["Blacklisted vehicles",
                              VehicleRecognition.query.filter_by(IsBlacklisted=True).count()])
            writer.writerow(["Road damages", RoadDamage.query.count()])
            writer.writerow(["High severity damages",
                              RoadDamage.query.filter_by(Severity="High").count()])
            writer.writerow(["Open alerts", Alert.query.filter_by(IsResolved=False).count()])

    report = Report(
        ReportType=report_type,
        GeneratedBy=current_user.UserId,
        FilePath=filename,
        Remarks=request.form.get("remarks") or None,
    )
    db.session.add(report)
    db.session.commit()

    flash(f"{report_type} report generated.", "success")
    return redirect(url_for("admin.reports"))


@admin_bp.route("/reports/<int:report_id>/download")
@admin_required
def download_report(report_id):
    report = Report.query.get_or_404(report_id)
    reports_dir = current_app.config["REPORTS_FOLDER"]
    return send_from_directory(reports_dir, report.FilePath, as_attachment=True)
