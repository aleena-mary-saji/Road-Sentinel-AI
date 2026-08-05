from datetime import datetime, timedelta
import math
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from extensions import db
from models import User, ParkingZone, ParkingSpot, ParkingSession, VehicleRecognition, LicensePlate, ImageUpload, Location, LocationTariff, ParkingArea
from routes.admin import admin_required

parking_bp = Blueprint("parking", __name__)


def release_expired_slots():
    now = datetime.utcnow()
    # Allow a grace period of 5 minutes before auto-releasing expired spots
    grace_time = now - timedelta(minutes=5)
    expired_sessions = ParkingSession.query.filter(
        ParkingSession.Status == "Active",
        ParkingSession.ExpiresAt != None,
        ParkingSession.ExpiresAt <= grace_time
    ).all()
    
    for session in expired_sessions:
        session.CheckOutTime = session.ExpiresAt
        session.Status = "Completed"
        session.PaymentMode = "In Hand Cash"
        session.PaymentStatus = "Pending"
        
        # Calculate fee
        spot = ParkingSpot.query.get(session.SpotId)
        if spot:
            spot.IsOccupied = False
            
            # Determine rate
            if spot.area:
                tariff = LocationTariff.query.filter_by(
                    LocationId=spot.area.LocationId, 
                    VehicleType=spot.VehicleType
                ).first()
                rate = tariff.HourlyRate if tariff else 1.0
            else:
                rate = spot.zone.HourlyRate if spot and spot.zone else 1.0
            
            # Duration in hours rounded up
            duration_hours = math.ceil((session.DurationMinutes or 1.0) / 60.0)
            session.FeeCharged = duration_hours * rate
            db.session.add(spot)
        db.session.add(session)
    if expired_sessions:
        db.session.commit()


@parking_bp.route("/parking")
@login_required
def user_parking():
    release_expired_slots()
    active_session = ParkingSession.query.filter_by(UserId=current_user.UserId, Status="Active").first()
    
    # Query user's vehicles from image recognition history
    user_vehicles = (
        VehicleRecognition.query
        .join(LicensePlate)
        .join(ImageUpload)
        .filter(ImageUpload.UserId == current_user.UserId)
        .all()
    )
    user_plates = sorted(list(set(v.VehicleNumber for v in user_vehicles if v.VehicleNumber)))

    zones = ParkingZone.query.all()
    locations = Location.query.all()
    areas = ParkingArea.query.all()
    available_spots = ParkingSpot.query.filter_by(IsOccupied=False).all()
    history = ParkingSession.query.filter_by(UserId=current_user.UserId, Status="Completed").order_by(ParkingSession.CheckInTime.desc()).all()

    unpaid_session = ParkingSession.query.filter_by(
        UserId=current_user.UserId,
        Status="Completed",
        PaymentStatus="Pending",
        PaymentMode=None
    ).first()

    return render_template(
        "parking.html",
        active_session=active_session,
        unpaid_session=unpaid_session,
        user_plates=user_plates,
        zones=zones,
        locations=locations,
        areas=areas,
        available_spots=available_spots,
        history=history,
        now=datetime.utcnow()
    )


@parking_bp.route("/parking/check-in", methods=["POST"])
@login_required
def check_in():
    release_expired_slots()
    active_session = ParkingSession.query.filter_by(UserId=current_user.UserId, Status="Active").first()
    if active_session:
        flash("You already have an active parking session.", "error")
        return redirect(url_for("parking.user_parking"))

    vehicle_number = request.form.get("vehicle_number", "").strip().upper()
    spot_id = request.form.get("spot_id")
    duration_str = request.form.get("duration", "").strip()

    if not vehicle_number or not spot_id:
        flash("Vehicle plate number and parking spot are required.", "error")
        return redirect(url_for("parking.user_parking"))

    spot = ParkingSpot.query.get_or_404(spot_id)
    if spot.IsOccupied:
        flash("The selected spot is already occupied.", "error")
        return redirect(url_for("parking.user_parking"))

    # Set up duration if provided
    check_in_time = datetime.utcnow()
    expires_at = None
    duration = None
    if duration_str:
        try:
            duration = int(duration_str)
            if duration <= 0:
                raise ValueError
            expires_at = check_in_time + timedelta(minutes=duration)
        except ValueError:
            flash("Duration must be a positive integer.", "error")
            return redirect(url_for("parking.user_parking"))

    spot.IsOccupied = True
    session = ParkingSession(
        UserId=current_user.UserId,
        SpotId=spot.SpotId,
        VehicleNumber=vehicle_number,
        CheckInTime=check_in_time,
        Status="Active",
        DurationMinutes=duration,
        ExpiresAt=expires_at
    )
    db.session.add(session)
    db.session.commit()

    if duration:
        flash(f"Vehicle {vehicle_number} successfully parked at spot {spot.SpotNumber} for {duration} min(s).", "success")
    else:
        flash(f"Vehicle {vehicle_number} successfully parked at spot {spot.SpotNumber}.", "success")
        
    return redirect(url_for("parking.user_parking"))


@parking_bp.route("/parking/check-out/<int:session_id>", methods=["POST", "GET"])
@login_required
def check_out(session_id):
    if current_user.is_admin:
        session = ParkingSession.query.get_or_404(session_id)
        if session.Status != "Active":
            flash("This parking session is already closed.", "error")
            return redirect(url_for("parking.admin_parking"))

        # Perform check-out directly for admin
        spot = ParkingSpot.query.get_or_404(session.SpotId)
        checkout_time = datetime.utcnow()
        duration = checkout_time - session.CheckInTime
        duration_hours = math.ceil(duration.total_seconds() / 3600.0)
        if duration_hours < 1:
            duration_hours = 1

        if spot.area:
            tariff = LocationTariff.query.filter_by(LocationId=spot.area.LocationId, VehicleType=spot.VehicleType).first()
            rate = tariff.HourlyRate if tariff else 1.0
        else:
            rate = spot.zone.HourlyRate if spot.zone else 1.0

        fee = duration_hours * rate

        session.CheckOutTime = checkout_time
        session.FeeCharged = fee
        session.Status = "Completed"
        session.PaymentMode = None
        session.PaymentStatus = "Pending"

        spot.IsOccupied = False
        db.session.commit()

        flash(f"Force checked out vehicle {session.VehicleNumber} successfully. Spot released. Billed ₹{fee:.2f} (Cash Pending).", "success")
        return redirect(url_for("parking.admin_parking"))

    # Redirect to GET checkout page where standard users choose online or cash payment
    return redirect(url_for("parking.checkout_session", session_id=session_id))


@parking_bp.route("/parking/checkout/<int:session_id>")
@login_required
def checkout_session(session_id):
    session = ParkingSession.query.get_or_404(session_id)
    if session.UserId != current_user.UserId:
        flash("Unauthorized action.", "error")
        return redirect(url_for("parking.user_parking"))

    if session.Status != "Active" and not (session.Status == "Completed" and session.PaymentStatus == "Pending"):
        flash("This parking session is already closed and paid.", "error")
        return redirect(url_for("parking.user_parking"))

    spot = ParkingSpot.query.get_or_404(session.SpotId)
    now = datetime.utcnow()
    checkout_time = session.CheckOutTime if session.CheckOutTime else now
    duration = checkout_time - session.CheckInTime
    duration_hours = math.ceil(duration.total_seconds() / 3600.0)
    if duration_hours < 1:
        duration_hours = 1

    if spot.area:
        tariff = LocationTariff.query.filter_by(LocationId=spot.area.LocationId, VehicleType=spot.VehicleType).first()
        rate = tariff.HourlyRate if tariff else 1.0
    else:
        rate = spot.zone.HourlyRate if spot.zone else 1.0

    fee = session.FeeCharged if session.FeeCharged is not None else (duration_hours * rate)

    return render_template(
        "parking_checkout.html",
        session=session,
        spot=spot,
        now=checkout_time,
        duration_hours=duration_hours,
        fee=fee
    )


@parking_bp.route("/parking/checkout/<int:session_id>/confirm", methods=["POST"])
@login_required
def checkout_confirm(session_id):
    session = ParkingSession.query.get_or_404(session_id)
    if session.UserId != current_user.UserId:
        flash("Unauthorized action.", "error")
        return redirect(url_for("parking.user_parking"))

    if session.Status != "Active" and not (session.Status == "Completed" and session.PaymentStatus == "Pending"):
        flash("This parking session is already closed.", "error")
        return redirect(url_for("parking.user_parking"))

    payment_mode = request.form.get("payment_mode", "In Hand Cash").strip()
    
    spot = ParkingSpot.query.get_or_404(session.SpotId)
    checkout_time = datetime.utcnow()
    duration = checkout_time - session.CheckInTime
    duration_hours = math.ceil(duration.total_seconds() / 3600.0)
    if duration_hours < 1:
        duration_hours = 1

    if spot.area:
        tariff = LocationTariff.query.filter_by(LocationId=spot.area.LocationId, VehicleType=spot.VehicleType).first()
        rate = tariff.HourlyRate if tariff else 1.0
    else:
        rate = spot.zone.HourlyRate if spot.zone else 1.0

    fee = session.FeeCharged if session.FeeCharged is not None else (duration_hours * rate)

    # Save session details if it was active
    if session.Status == "Active":
        session.CheckOutTime = checkout_time
        session.FeeCharged = fee
        session.Status = "Completed"
        spot.IsOccupied = False
    
    session.PaymentMode = payment_mode
    if payment_mode == "Online":
        session.PaymentStatus = "Paid"
        flash(f"Payment of ₹{fee:.2f} received online. Checked out vehicle {session.VehicleNumber} successfully.", "success")
    else:
        session.PaymentStatus = "Pending"
        flash(f"Checked out vehicle {session.VehicleNumber} (Cash). Please pay ₹{fee:.2f} in hand cash to the administrator.", "info")

    db.session.commit()
    
    if current_user.is_admin:
        return redirect(url_for("parking.admin_parking"))
    return redirect(url_for("parking.user_parking"))


@parking_bp.route("/admin/parking/session/<int:session_id>/mark-paid", methods=["POST"])
@admin_required
def mark_session_paid(session_id):
    session = ParkingSession.query.get_or_404(session_id)
    session.PaymentStatus = "Paid"
    db.session.commit()
    flash(f"Parking Session payment of ₹{session.FeeCharged:.2f} for {session.VehicleNumber} marked as PAID.", "success")
    return redirect(url_for("parking.admin_parking"))


@parking_bp.route("/admin/parking")
@admin_required
def admin_parking():
    release_expired_slots()
    
    zones = ParkingZone.query.all()
    locations = Location.query.all()
    areas = ParkingArea.query.all()
    spots = ParkingSpot.query.all()
    active_sessions = ParkingSession.query.filter_by(Status="Active").all()
    completed_sessions = ParkingSession.query.filter_by(Status="Completed").order_by(ParkingSession.CheckOutTime.desc()).all()
    
    total_spots = len(spots)
    occupied_spots = len([s for s in spots if s.IsOccupied])
    
    total_earnings = sum((s.FeeCharged or 0.0) for s in completed_sessions if s.PaymentStatus == 'Paid')
    online_earnings = sum((s.FeeCharged or 0.0) for s in completed_sessions if s.PaymentMode == 'Online' and s.PaymentStatus == 'Paid')
    cash_earnings = sum((s.FeeCharged or 0.0) for s in completed_sessions if s.PaymentMode == 'In Hand Cash' and s.PaymentStatus == 'Paid')
    pending_earnings = sum((s.FeeCharged or 0.0) for s in completed_sessions if s.PaymentStatus == 'Pending')

    return render_template(
        "admin_parking.html",
        zones=zones,
        locations=locations,
        areas=areas,
        spots=spots,
        active_sessions=active_sessions,
        completed_sessions=completed_sessions,
        total_spots=total_spots,
        occupied_spots=occupied_spots,
        total_earnings=total_earnings,
        online_earnings=online_earnings,
        cash_earnings=cash_earnings,
        pending_earnings=pending_earnings
    )


@parking_bp.route("/admin/parking/add-zone", methods=["POST"])
@admin_required
def add_zone():
    name = request.form.get("name", "").strip()
    capacity_str = request.form.get("capacity", "").strip()
    rate_str = request.form.get("hourly_rate", "").strip()

    if not name or not capacity_str or not rate_str:
        flash("All fields are required.", "error")
        return redirect(url_for("parking.admin_parking"))

    try:
        capacity = int(capacity_str)
        rate = float(rate_str)
        if capacity <= 0 or rate < 0:
            raise ValueError
    except ValueError:
        flash("Capacity must be positive integer and hourly rate must be non-negative.", "error")
        return redirect(url_for("parking.admin_parking"))

    existing = ParkingZone.query.filter_by(Name=name).first()
    if existing:
        flash("A zone with this name already exists.", "error")
        return redirect(url_for("parking.admin_parking"))

    zone = ParkingZone(Name=name, Capacity=capacity, HourlyRate=rate)
    db.session.add(zone)
    db.session.flush()

    prefix = name.split()[0][0].upper() if name else "Z"
    for i in range(1, capacity + 1):
        spot = ParkingSpot(ZoneId=zone.ZoneId, SpotNumber=f"{prefix}-{i:02d}", IsOccupied=False)
        db.session.add(spot)

    db.session.commit()
    flash(f"Parking Zone '{name}' added with {capacity} spots.", "success")
    return redirect(url_for("parking.admin_parking"))


@parking_bp.route("/admin/parking/add-location", methods=["POST"])
@admin_required
def add_location():
    name = request.form.get("name", "").strip()
    if not name:
        flash("Location name is required.", "error")
        return redirect(url_for("parking.admin_parking"))
        
    existing = Location.query.filter_by(Name=name).first()
    if existing:
        flash("A location with this name already exists.", "error")
        return redirect(url_for("parking.admin_parking"))

    tariffs_data = {}
    for vt in ["Four-Wheeler", "Two-Wheeler"]:
        is_checked = request.form.get(f"allowed_{vt.lower().replace('-', '_')}")
        if is_checked:
            rate_str = request.form.get(f"rate_{vt.lower().replace('-', '_')}", "").strip()
            try:
                rate = float(rate_str)
                if rate < 0:
                    raise ValueError
                tariffs_data[vt] = rate
            except ValueError:
                flash(f"Invalid hourly rate for {vt}.", "error")
                return redirect(url_for("parking.admin_parking"))
                
    if not tariffs_data:
        flash("You must allow at least one vehicle category with a valid rate.", "error")
        return redirect(url_for("parking.admin_parking"))

    location = Location(Name=name)
    db.session.add(location)
    db.session.flush()
    
    for vt, rate in tariffs_data.items():
        tariff = LocationTariff(LocationId=location.LocationId, VehicleType=vt, HourlyRate=rate)
        db.session.add(tariff)
        
    db.session.commit()
    flash(f"Location '{name}' created with allowed vehicles: {', '.join(tariffs_data.keys())}.", "success")
    return redirect(url_for("parking.admin_parking"))


@parking_bp.route("/admin/parking/add-area", methods=["POST"])
@admin_required
def add_area():
    location_id = request.form.get("location_id")
    name = request.form.get("name", "").strip()
    
    if not location_id or not name:
        flash("Location and Parking Area Name are required.", "error")
        return redirect(url_for("parking.admin_parking"))
        
    location = Location.query.get_or_404(location_id)
    existing = ParkingArea.query.filter_by(LocationId=location_id, Name=name).first()
    if existing:
        flash(f"A parking area named '{name}' already exists for location '{location.Name}'.", "error")
        return redirect(url_for("parking.admin_parking"))
        
    area = ParkingArea(LocationId=location_id, Name=name)
    db.session.add(area)
    db.session.commit()
    
    flash(f"Parking Area '{name}' created under location '{location.Name}'.", "success")
    return redirect(url_for("parking.admin_parking"))


@parking_bp.route("/admin/parking/generate-slots", methods=["POST"])
@admin_required
def generate_slots():
    area_id = request.form.get("area_id")
    vehicle_type = request.form.get("vehicle_type")
    count_str = request.form.get("count", "").strip()
    prefix = request.form.get("prefix", "").strip().upper()
    
    if not area_id or not vehicle_type or not count_str:
        flash("Area, vehicle type, and spot count are required.", "error")
        return redirect(url_for("parking.admin_parking"))
        
    area = ParkingArea.query.get_or_404(area_id)
    
    allowed_tariff = LocationTariff.query.filter_by(LocationId=area.LocationId, VehicleType=vehicle_type).first()
    if not allowed_tariff:
        flash(f"Vehicle type '{vehicle_type}' is not allowed at location '{area.location.Name}'. Please add it or choose another.", "error")
        return redirect(url_for("parking.admin_parking"))
        
    try:
        count = int(count_str)
        if count <= 0 or count > 100:
            raise ValueError
    except ValueError:
        flash("Number of slots must be a positive integer (max 100).", "error")
        return redirect(url_for("parking.admin_parking"))
        
    if not prefix:
        prefix = "FW" if vehicle_type == "Four-Wheeler" else "TW"
        
    existing_count = ParkingSpot.query.filter_by(AreaId=area.AreaId, VehicleType=vehicle_type).count()
    
    for i in range(1, count + 1):
        num = existing_count + i
        spot_number = f"{prefix}-{num:02d}"
        spot = ParkingSpot(AreaId=area.AreaId, SpotNumber=spot_number, VehicleType=vehicle_type, IsOccupied=False)
        db.session.add(spot)
        
    db.session.commit()
    flash(f"Generated {count} slots for {vehicle_type} under area '{area.Name}'.", "success")
    return redirect(url_for("parking.admin_parking"))




@parking_bp.route("/admin/parking/release-slot/<int:spot_id>", methods=["POST"])
@admin_required
def release_slot(spot_id):
    spot = ParkingSpot.query.get_or_404(spot_id)
    if not spot.IsOccupied:
        flash("Slot is already vacant.", "error")
        return redirect(url_for("parking.admin_parking"))
        
    session = ParkingSession.query.filter_by(SpotId=spot.SpotId, Status="Active").first()
    if session:
        session.CheckOutTime = datetime.utcnow()
        session.Status = "Completed"
        
        duration = session.CheckOutTime - session.CheckInTime
        duration_minutes = duration.total_seconds() / 60.0
        duration_hours = math.ceil(max(1, duration_minutes) / 60.0)
        
        if spot.area:
            tariff = LocationTariff.query.filter_by(LocationId=spot.area.LocationId, VehicleType=spot.VehicleType).first()
            rate = tariff.HourlyRate if tariff else 1.0
        else:
            rate = spot.zone.HourlyRate if spot and spot.zone else 1.0
            
        session.FeeCharged = duration_hours * rate
        db.session.add(session)
        
    spot.IsOccupied = False
    db.session.add(spot)
    db.session.commit()
    
    flash(f"Slot {spot.SpotNumber} is now released.", "success")
    return redirect(url_for("parking.admin_parking"))


@parking_bp.route("/admin/parking/api/status")
@admin_required
def get_parking_status():
    release_expired_slots()
    
    locations = Location.query.all()
    data = []
    
    for loc in locations:
        loc_data = {
            "id": loc.LocationId,
            "name": loc.Name,
            "tariffs": [{"vehicle_type": t.VehicleType, "rate": t.HourlyRate} for t in loc.tariffs],
            "areas": []
        }
        
        for area in loc.areas:
            spots_list = []
            vacant_four = 0
            total_four = 0
            vacant_two = 0
            total_two = 0
            
            for spot in area.spots:
                expires_in_sec = None
                vehicle_num = ""
                user_name = ""
                
                if spot.IsOccupied:
                    sess = ParkingSession.query.filter_by(SpotId=spot.SpotId, Status="Active").first()
                    if sess:
                        vehicle_num = sess.VehicleNumber
                        user_name = sess.user.Username if sess.user else "System"
                        if sess.ExpiresAt:
                            rem = (sess.ExpiresAt - datetime.utcnow()).total_seconds()
                            expires_in_sec = max(0, int(rem))
                            
                spot_info = {
                    "id": spot.SpotId,
                    "number": spot.SpotNumber,
                    "vehicle_type": spot.VehicleType or "Four-Wheeler",
                    "is_occupied": spot.IsOccupied,
                    "vehicle_number": vehicle_num,
                    "user": user_name,
                    "expires_in_seconds": expires_in_sec
                }
                spots_list.append(spot_info)
                
                if spot.VehicleType == "Four-Wheeler":
                    total_four += 1
                    if not spot.IsOccupied:
                        vacant_four += 1
                elif spot.VehicleType == "Two-Wheeler":
                    total_two += 1
                    if not spot.IsOccupied:
                        vacant_two += 1
                        
            area_info = {
                "id": area.AreaId,
                "name": area.Name,
                "vacant_four": vacant_four,
                "total_four": total_four,
                "vacant_two": vacant_two,
                "total_two": total_two,
                "spots": spots_list
            }
            loc_data["areas"].append(area_info)
            
        data.append(loc_data)
        
    return {"locations": data}


@parking_bp.route("/parking/api/status")
@login_required
def get_user_parking_status():
    release_expired_slots()
    
    locations = Location.query.all()
    data = []
    
    for loc in locations:
        loc_data = {
            "id": loc.LocationId,
            "name": loc.Name,
            "tariffs": [{"vehicle_type": t.VehicleType, "rate": t.HourlyRate} for t in loc.tariffs],
            "areas": []
        }
        
        for area in loc.areas:
            spots_list = []
            vacant_four = 0
            total_four = 0
            vacant_two = 0
            total_two = 0
            
            for spot in area.spots:
                spot_info = {
                    "id": spot.SpotId,
                    "number": spot.SpotNumber,
                    "vehicle_type": spot.VehicleType or "Four-Wheeler",
                    "is_occupied": spot.IsOccupied
                }
                spots_list.append(spot_info)
                
                if spot.VehicleType == "Four-Wheeler":
                    total_four += 1
                    if not spot.IsOccupied:
                        vacant_four += 1
                elif spot.VehicleType == "Two-Wheeler":
                    total_two += 1
                    if not spot.IsOccupied:
                        vacant_two += 1
                        
            area_info = {
                "id": area.AreaId,
                "name": area.Name,
                "vacant_four": vacant_four,
                "total_four": total_four,
                "vacant_two": vacant_two,
                "total_two": total_two,
                "spots": spots_list
            }
            loc_data["areas"].append(area_info)
            
        data.append(loc_data)
        
    return {"locations": data}
