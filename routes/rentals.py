from datetime import datetime, date
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from extensions import db
from models import RentalVehicle, RentalBooking
from routes.admin import admin_required

rentals_bp = Blueprint("rentals", __name__)
def is_vehicle_available(vehicle_id, desired_start, desired_end):
    """Check if a vehicle has no overlapping Reserved or Active bookings for the desired period.
    Returns True if available, False otherwise.
    """
    overlapping = RentalBooking.query.filter(
        RentalBooking.VehicleId == vehicle_id,
        RentalBooking.Status.in_(["Reserved", "Active"]),
        RentalBooking.EndDate >= desired_start,
        RentalBooking.StartDate <= desired_end
    ).count()
    return overlapping == 0


def auto_finalize_active_rentals():
    """Automatically complete rentals whose end date has passed and free the vehicle."""
    now = datetime.utcnow()
    overdue = RentalBooking.query.filter(
        RentalBooking.Status == "Active",
        RentalBooking.EndDate < now
    ).all()
    for booking in overdue:
        booking.Status = "Completed"
        booking.ReturnTime = now
        vehicle = RentalVehicle.query.get(booking.VehicleId)
        if vehicle:
            vehicle.Status = "Available"
    if overdue:
        db.session.commit()

@rentals_bp.route("/rentals")
@login_required
def user_rentals():
    # Auto‑finalize any rentals that have passed their end date
    auto_finalize_active_rentals()
    vehicles = RentalVehicle.query.all()
    my_bookings = RentalBooking.query.filter_by(UserId=current_user.UserId).order_by(RentalBooking.BookingDate.desc()).all()
    
    total_spent = sum(b.TotalCost for b in my_bookings if b.PaymentStatus == 'Paid')
    active_rentals = sum(1 for b in my_bookings if b.Status == 'Active')
    pending_payments = sum(b.TotalCost for b in my_bookings if b.PaymentStatus == 'Pending' and b.Status != 'Cancelled')

    return render_template(
        "rentals.html",
        vehicles=vehicles,
        bookings=my_bookings,
        today=date.today().strftime("%Y-%m-%d"),
        total_spent=total_spent,
        active_rentals=active_rentals,
        pending_payments=pending_payments
    )


@rentals_bp.route("/rentals/book", methods=["POST"])
@login_required
def book_vehicle():
    vehicle_id = request.form.get("vehicle_id")
    start_date_str = request.form.get("start_date")
    end_date_str = request.form.get("end_date")
    delivery_location = request.form.get("delivery_location", "").strip() or "Main Branch"
    payment_mode = request.form.get("payment_mode", "Cash on Delivery").strip()

    if not vehicle_id or not start_date_str or not end_date_str:
        flash("Vehicle selection and rental dates are required.", "error")
        return redirect(url_for("rentals.user_rentals"))

    vehicle = RentalVehicle.query.get_or_404(vehicle_id)
    if vehicle.Status != "Available":
        flash("This vehicle is not available for rent.", "error")
        return redirect(url_for("rentals.user_rentals"))

    try:
        start_date = datetime.strptime(start_date_str, "%Y-%m-%d")
        end_date = datetime.strptime(end_date_str, "%Y-%m-%d")

        today = datetime.combine(date.today(), datetime.min.time())
        if start_date < today:
            flash("Start date cannot be in the past.", "error")
            return redirect(url_for("rentals.user_rentals"))
        if end_date < start_date:
            flash("End date must be on or after the start date.", "error")
            return redirect(url_for("rentals.user_rentals"))
    except ValueError:
        flash("Invalid date format.", "error")
        return redirect(url_for("rentals.user_rentals"))

    # Ensure no overlapping bookings for the selected period
    if not is_vehicle_available(vehicle.VehicleId, start_date, end_date):
        flash("Vehicle is already booked for the selected dates.", "error")
        return redirect(url_for("rentals.user_rentals"))

    delta = end_date - start_date
    days = delta.days + 1
    total_cost = days * vehicle.DailyRate

    if payment_mode == "Online":
        db_payment_mode = "Online"
        db_status = "Pending Payment"
    else:
        db_payment_mode = "Cash on Delivery"
        db_status = "Reserved"

    booking = RentalBooking(
        UserId=current_user.UserId,
        VehicleId=vehicle.VehicleId,
        StartDate=start_date,
        EndDate=end_date,
        TotalCost=total_cost,
        Status=db_status,
        DeliveryLocation=delivery_location,
        PaymentMode=db_payment_mode,
        PaymentStatus="Pending"
    )
    db.session.add(booking)
    db.session.commit()

    if db_payment_mode == "Online":
        flash("Booking initialized. Please complete your online payment to confirm the reservation.", "info")
        return redirect(url_for("rentals.checkout_booking", booking_id=booking.BookingId))

    flash(f"Reservation for {vehicle.Make} {vehicle.Model} confirmed (COD). Delivery: {delivery_location}. Total for {days} day(s): ₹{total_cost:.2f}.", "success")
    return redirect(url_for("rentals.user_rentals"))


@rentals_bp.route("/rentals/checkout/<int:booking_id>")
@login_required
def checkout_booking(booking_id):
    booking = RentalBooking.query.get_or_404(booking_id)
    if booking.UserId != current_user.UserId:
        flash("Unauthorized access to checkout.", "error")
        return redirect(url_for("rentals.user_rentals"))
    
    if booking.PaymentStatus == "Paid":
        flash("This booking is already paid.", "info")
        return redirect(url_for("rentals.user_rentals"))
        
    return render_template("checkout.html", booking=booking)


@rentals_bp.route("/rentals/payment-success/<int:booking_id>", methods=["POST"])
@login_required
def payment_success(booking_id):
    booking = RentalBooking.query.get_or_404(booking_id)
    if booking.UserId != current_user.UserId:
        flash("Unauthorized action.", "error")
        return redirect(url_for("rentals.user_rentals"))

    booking.PaymentStatus = "Paid"
    booking.Status = "Reserved"
    db.session.commit()

    flash(f"Payment of ₹{booking.TotalCost:.2f} received. Your reservation for {booking.vehicle.Make} {booking.vehicle.Model} is confirmed!", "success")
    return redirect(url_for("rentals.user_rentals"))


@rentals_bp.route("/rentals/cancel/<int:booking_id>", methods=["POST"])
@login_required
def cancel_booking(booking_id):
    booking = RentalBooking.query.get_or_404(booking_id)

    if booking.UserId != current_user.UserId and not current_user.is_admin:
        flash("Unauthorized action.", "error")
        return redirect(url_for("rentals.user_rentals"))

    if booking.Status != "Reserved":
        flash("Only reserved bookings that haven't started yet can be cancelled.", "error")
        return redirect(url_for("rentals.user_rentals"))

    booking.Status = "Cancelled"
    db.session.commit()

    flash("Your rental reservation has been cancelled.", "success")
    if current_user.is_admin:
        return redirect(url_for("rentals.admin_rentals"))
    return redirect(url_for("rentals.user_rentals"))


@rentals_bp.route("/admin/rentals")
@admin_required
def admin_rentals():
    vehicles = RentalVehicle.query.all()
    bookings = RentalBooking.query.order_by(RentalBooking.BookingDate.desc()).all()
    
    total_revenue = sum(b.TotalCost for b in bookings if b.PaymentStatus == 'Paid')
    online_revenue = sum(b.TotalCost for b in bookings if b.PaymentMode == 'Online' and b.PaymentStatus == 'Paid')
    cod_revenue = sum(b.TotalCost for b in bookings if b.PaymentMode == 'Cash on Delivery' and b.PaymentStatus == 'Paid')
    pending_revenue = sum(b.TotalCost for b in bookings if b.PaymentStatus == 'Pending' and b.Status != 'Cancelled')

    return render_template(
        "admin_rentals.html",
        vehicles=vehicles,
        bookings=bookings,
        total_revenue=total_revenue,
        online_revenue=online_revenue,
        cod_revenue=cod_revenue,
        pending_revenue=pending_revenue
    )


@rentals_bp.route("/admin/rentals/add-vehicle", methods=["POST"])
@admin_required
def add_vehicle():
    import os
    from werkzeug.utils import secure_filename
    from flask import current_app

    make = request.form.get("make", "").strip()
    model = request.form.get("model", "").strip()
    year_str = request.form.get("year", "").strip()
    plate = request.form.get("license_plate", "").strip().upper()
    rate_str = request.form.get("daily_rate", "").strip()

    if not make or not model or not year_str or not plate or not rate_str:
        flash("All fields are required.", "error")
        return redirect(url_for("rentals.admin_rentals"))

    try:
        year = int(year_str)
        rate = float(rate_str)
        if year <= 1900 or rate < 0:
            raise ValueError
    except ValueError:
        flash("Please enter valid positive values for year and rate.", "error")
        return redirect(url_for("rentals.admin_rentals"))

    existing = RentalVehicle.query.filter_by(LicensePlate=plate).first()
    if existing:
        flash("A vehicle with this license plate already exists.", "error")
        return redirect(url_for("rentals.admin_rentals"))

    # Handle image file upload
    image_url = None
    image_file = request.files.get("vehicle_image")
    if image_file and image_file.filename != "":
        upload_folder = os.path.join(current_app.root_path, "static", "uploads")
        if not os.path.exists(upload_folder):
            os.makedirs(upload_folder)
        
        filename = secure_filename(image_file.filename)
        filename = f"vehicle_{int(datetime.utcnow().timestamp())}_{filename}"
        file_path = os.path.join(upload_folder, filename)
        image_file.save(file_path)
        image_url = f"/static/uploads/{filename}"

    vehicle = RentalVehicle(
        Make=make,
        Model=model,
        Year=year,
        LicensePlate=plate,
        DailyRate=rate,
        ImageUrl=image_url,
        Status="Available"
    )
    db.session.add(vehicle)
    db.session.commit()

    flash(f"Vehicle {make} {model} ({plate}) successfully added to fleet.", "success")
    return redirect(url_for("rentals.admin_rentals"))


@rentals_bp.route("/admin/rentals/booking/<int:booking_id>/status", methods=["POST"])
@admin_required
def update_booking_status(booking_id):
    booking = RentalBooking.query.get_or_404(booking_id)
    new_status = request.form.get("status")

    if new_status not in ["Active", "Completed", "Cancelled"]:
        flash("Invalid status change request.", "error")
        return redirect(url_for("rentals.admin_rentals"))

    vehicle = RentalVehicle.query.get(booking.VehicleId)

    if new_status == "Active":
        if vehicle.Status != "Available":
            flash(f"Cannot start rental. The vehicle status is '{vehicle.Status}'.", "error")
            return redirect(url_for("rentals.admin_rentals"))
        booking.Status = "Active"
        booking.HandoverTime = datetime.utcnow()
        vehicle.Status = "Rented"
        flash(f"Keys handed over. Rental is now active. Delivered to: {booking.DeliveryLocation or 'Main Branch'}.", "success")

    elif new_status == "Completed":
        if booking.PaymentStatus != "Paid":
            flash("Cannot complete rental. Payment must be marked as paid first.", "error")
            return redirect(url_for("rentals.admin_rentals"))
        booking.Status = "Completed"
        booking.ReturnTime = datetime.utcnow()
        if vehicle.Status == "Rented":
            vehicle.Status = "Available"
        flash("Rental completed. Vehicle returned.", "success")

    elif new_status == "Cancelled":
        booking.Status = "Cancelled"
        if vehicle.Status == "Rented":
            vehicle.Status = "Available"
        flash("Rental cancelled.", "success")

    db.session.commit()
    return redirect(url_for("rentals.admin_rentals"))


@rentals_bp.route("/admin/rentals/booking/<int:booking_id>/mark-paid", methods=["POST"])
@admin_required
def mark_paid(booking_id):
    booking = RentalBooking.query.get_or_404(booking_id)
    booking.PaymentStatus = "Paid"
    db.session.commit()
    flash(f"Booking #{booking.BookingId} marked as PAID.", "success")
    return redirect(url_for("rentals.admin_rentals"))


@rentals_bp.route("/admin/rentals/vehicle/<int:vehicle_id>/delete", methods=["POST"])
@admin_required
def delete_vehicle(vehicle_id):
    vehicle = RentalVehicle.query.get_or_404(vehicle_id)
    
    active_bookings = RentalBooking.query.filter(
        RentalBooking.VehicleId == vehicle_id,
        RentalBooking.Status.in_(["Reserved", "Active"])
    ).count()

    if active_bookings > 0:
        flash("Cannot delete vehicle. It has active or reserved bookings.", "error")
        return redirect(url_for("rentals.admin_rentals"))

    db.session.delete(vehicle)
    db.session.commit()
    flash(f"Vehicle {vehicle.Make} {vehicle.Model} deleted from fleet.", "success")
    return redirect(url_for("rentals.admin_rentals"))
