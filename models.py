"""
Database models - field names and tables match the project's table
design document exactly:

  Users, ImageUploads, LicensePlates, VehicleRecognition,
  RoadDamages, Alerts, Reports
"""

from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "Users"

    UserId = db.Column(db.Integer, primary_key=True)
    Username = db.Column(db.String(100), unique=True, nullable=False)
    PasswordHash = db.Column(db.String(255), nullable=False)
    Email = db.Column(db.String(150), unique=True, nullable=False)
    Role = db.Column(db.String(20), nullable=False, default="User")  # 'Admin' or 'User'
    Phone = db.Column(db.String(15), nullable=True)
    CreatedDate = db.Column(db.DateTime, default=datetime.utcnow)
    Status = db.Column(db.String(20), default="Active")  # 'Active' / 'Inactive'

    images = db.relationship("ImageUpload", backref="user", lazy=True,
                              cascade="all, delete-orphan")
    reports = db.relationship("Report", backref="generated_by_user", lazy=True)

    # --- Flask-Login integration (primary key isn't named 'id') ---
    def get_id(self):
        return str(self.UserId)

    # --- Convenience helpers ---
    def set_password(self, password):
        self.PasswordHash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.PasswordHash, password)

    @property
    def is_admin(self):
        return self.Role == "Admin"

    @property
    def is_active_account(self):
        return self.Status == "Active"

    @property
    def username(self):
        """Lowercase alias so templates can use the usual Flask-Login
        convention (current_user.username) without caring about the
        schema's PascalCase column names."""
        return self.Username

    def __repr__(self):
        return f"<User {self.Username} ({self.Role})>"


class ImageUpload(db.Model):
    __tablename__ = "ImageUploads"

    ImageId = db.Column(db.Integer, primary_key=True)
    UserId = db.Column(db.Integer, db.ForeignKey("Users.UserId"), nullable=False)
    ImagePath = db.Column(db.String(255), nullable=False)
    ImageType = db.Column(db.String(50), nullable=True)  # 'vehicle' or 'road'
    UploadDate = db.Column(db.DateTime, default=datetime.utcnow)
    ProcessStatus = db.Column(db.String(50), default="Pending")  # Pending/Processed/Failed

    plates = db.relationship("LicensePlate", backref="image", lazy=True,
                              cascade="all, delete-orphan")
    damages = db.relationship("RoadDamage", backref="image", lazy=True,
                               cascade="all, delete-orphan")

    def __repr__(self):
        return f"<ImageUpload {self.ImageId} ({self.ImageType})>"


class LicensePlate(db.Model):
    __tablename__ = "LicensePlates"

    PlateId = db.Column(db.Integer, primary_key=True)
    ImageId = db.Column(db.Integer, db.ForeignKey("ImageUploads.ImageId"), nullable=False)
    DetectedPlateImage = db.Column(db.String(255), nullable=False)
    BoundingBox = db.Column(db.String(100), nullable=True)   # "x1,y1,x2,y2"
    DetectionModel = db.Column(db.String(100), nullable=True)  # e.g. "YOLOv8"
    ConfidenceScore = db.Column(db.Float, nullable=True)

    recognitions = db.relationship("VehicleRecognition", backref="plate", lazy=True,
                                    cascade="all, delete-orphan")

    def __repr__(self):
        return f"<LicensePlate {self.PlateId}>"


class VehicleRecognition(db.Model):
    __tablename__ = "VehicleRecognition"

    VehicleId = db.Column(db.Integer, primary_key=True)
    PlateId = db.Column(db.Integer, db.ForeignKey("LicensePlates.PlateId"), nullable=False)
    VehicleNumber = db.Column(db.String(20), nullable=False)
    OCRConfidence = db.Column(db.Float, nullable=True)
    IsBlacklisted = db.Column(db.Boolean, default=False)
    EntryTime = db.Column(db.DateTime, nullable=True)
    Status = db.Column(db.String(50), default="Verified")  # Verified/Unreadable

    alerts = db.relationship("Alert", backref="vehicle", lazy=True)

    def __repr__(self):
        return f"<VehicleRecognition {self.VehicleNumber}>"


class RoadDamage(db.Model):
    __tablename__ = "RoadDamages"

    DamageId = db.Column(db.Integer, primary_key=True)
    ImageId = db.Column(db.Integer, db.ForeignKey("ImageUploads.ImageId"), nullable=False)
    DamageType = db.Column(db.String(50), nullable=False)   # Pothole/Crack/Surface
    Severity = db.Column(db.String(20), nullable=True)       # Low/Medium/High
    Latitude = db.Column(db.Numeric(10, 8), nullable=True)
    Longitude = db.Column(db.Numeric(11, 8), nullable=True)
    DetectionDate = db.Column(db.DateTime, default=datetime.utcnow)
    Description = db.Column(db.String(255), nullable=True)

    alerts = db.relationship("Alert", backref="damage", lazy=True)

    def __repr__(self):
        return f"<RoadDamage {self.DamageType} ({self.Severity})>"


class Alert(db.Model):
    __tablename__ = "Alerts"

    AlertId = db.Column(db.Integer, primary_key=True)
    VehicleId = db.Column(db.Integer, db.ForeignKey("VehicleRecognition.VehicleId"), nullable=True)
    DamageId = db.Column(db.Integer, db.ForeignKey("RoadDamages.DamageId"), nullable=True)
    AlertType = db.Column(db.String(50), nullable=False)     # 'Vehicle' or 'Damage'
    AlertMessage = db.Column(db.String(255), nullable=False)
    AlertDate = db.Column(db.DateTime, default=datetime.utcnow)
    IsResolved = db.Column(db.Boolean, default=False)

    def __repr__(self):
        return f"<Alert {self.AlertType}: {self.AlertMessage[:30]}>"


class Report(db.Model):
    __tablename__ = "Reports"

    ReportId = db.Column(db.Integer, primary_key=True)
    ReportType = db.Column(db.String(50), nullable=False)    # Vehicle/Road/Summary
    GeneratedDate = db.Column(db.DateTime, default=datetime.utcnow)
    GeneratedBy = db.Column(db.Integer, db.ForeignKey("Users.UserId"), nullable=False)
    FilePath = db.Column(db.String(255), nullable=True)
    Remarks = db.Column(db.String(255), nullable=True)

    def __repr__(self):
        return f"<Report {self.ReportType} #{self.ReportId}>"


class ParkingZone(db.Model):
    __tablename__ = "ParkingZones"

    ZoneId = db.Column(db.Integer, primary_key=True)
    Name = db.Column(db.String(100), unique=True, nullable=False)
    Capacity = db.Column(db.Integer, nullable=False)
    HourlyRate = db.Column(db.Float, nullable=False)

    spots = db.relationship("ParkingSpot", backref="zone", lazy=True, cascade="all, delete-orphan")

    def __repr__(self):
        return f"<ParkingZone {self.Name} (Rate: {self.HourlyRate})>"


class Location(db.Model):
    __tablename__ = "Locations"

    LocationId = db.Column(db.Integer, primary_key=True)
    Name = db.Column(db.String(100), unique=True, nullable=False)

    tariffs = db.relationship("LocationTariff", backref="location", lazy=True, cascade="all, delete-orphan")
    areas = db.relationship("ParkingArea", backref="location", lazy=True, cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Location {self.Name}>"


class LocationTariff(db.Model):
    __tablename__ = "LocationTariffs"

    TariffId = db.Column(db.Integer, primary_key=True)
    LocationId = db.Column(db.Integer, db.ForeignKey("Locations.LocationId"), nullable=False)
    VehicleType = db.Column(db.String(50), nullable=False)  # 'Four-Wheeler' or 'Two-Wheeler'
    HourlyRate = db.Column(db.Float, nullable=False)

    def __repr__(self):
        return f"<LocationTariff {self.VehicleType}: ₹{self.HourlyRate}/hr>"


class ParkingArea(db.Model):
    __tablename__ = "ParkingAreas"

    AreaId = db.Column(db.Integer, primary_key=True)
    LocationId = db.Column(db.Integer, db.ForeignKey("Locations.LocationId"), nullable=False)
    Name = db.Column(db.String(100), nullable=False)

    spots = db.relationship("ParkingSpot", backref="area", lazy=True, cascade="all, delete-orphan")

    def __repr__(self):
        return f"<ParkingArea {self.Name}>"


class ParkingSpot(db.Model):
    __tablename__ = "ParkingSpots"

    SpotId = db.Column(db.Integer, primary_key=True)
    ZoneId = db.Column(db.Integer, db.ForeignKey("ParkingZones.ZoneId"), nullable=True)  # Nullable for backward compatibility
    AreaId = db.Column(db.Integer, db.ForeignKey("ParkingAreas.AreaId"), nullable=True)  # Links to new ParkingArea
    SpotNumber = db.Column(db.String(20), nullable=False)
    VehicleType = db.Column(db.String(50), nullable=True)  # 'Four-Wheeler' or 'Two-Wheeler'
    IsOccupied = db.Column(db.Boolean, default=False)

    sessions = db.relationship("ParkingSession", backref="spot", lazy=True)

    def __repr__(self):
        return f"<ParkingSpot {self.SpotNumber} (Occupied: {self.IsOccupied}, Type: {self.VehicleType})>"


class ParkingSession(db.Model):
    __tablename__ = "ParkingSessions"

    SessionId = db.Column(db.Integer, primary_key=True)
    UserId = db.Column(db.Integer, db.ForeignKey("Users.UserId"), nullable=False)
    SpotId = db.Column(db.Integer, db.ForeignKey("ParkingSpots.SpotId"), nullable=False)
    VehicleNumber = db.Column(db.String(20), nullable=False)
    CheckInTime = db.Column(db.DateTime, default=datetime.utcnow)
    CheckOutTime = db.Column(db.DateTime, nullable=True)
    FeeCharged = db.Column(db.Float, nullable=True)
    Status = db.Column(db.String(20), default="Active")  # 'Active' / 'Completed'
    DurationMinutes = db.Column(db.Integer, nullable=True)  # Booking duration in minutes
    ExpiresAt = db.Column(db.DateTime, nullable=True)  # Expiration time for duration-based release
    PaymentMode = db.Column(db.String(50), nullable=True)
    PaymentStatus = db.Column(db.String(20), default="Pending")

    user = db.relationship("User", backref="parking_sessions", lazy=True)

    def __repr__(self):
        return f"<ParkingSession {self.SessionId} (Status: {self.Status})>"


class RentalVehicle(db.Model):
    __tablename__ = "RentalVehicles"

    VehicleId = db.Column(db.Integer, primary_key=True)
    Make = db.Column(db.String(100), nullable=False)
    Model = db.Column(db.String(100), nullable=False)
    Year = db.Column(db.Integer, nullable=False)
    LicensePlate = db.Column(db.String(20), unique=True, nullable=False)
    DailyRate = db.Column(db.Float, nullable=False)
    Status = db.Column(db.String(20), default="Available")  # 'Available' / 'Rented' / 'Maintenance'
    ImageUrl = db.Column(db.String(255), nullable=True)

    bookings = db.relationship("RentalBooking", backref="vehicle", lazy=True, cascade="all, delete-orphan")

    def __repr__(self):
        return f"<RentalVehicle {self.Make} {self.Model} ({self.LicensePlate})>"


class RentalBooking(db.Model):
    __tablename__ = "RentalBookings"

    BookingId = db.Column(db.Integer, primary_key=True)
    UserId = db.Column(db.Integer, db.ForeignKey("Users.UserId"), nullable=False)
    VehicleId = db.Column(db.Integer, db.ForeignKey("RentalVehicles.VehicleId"), nullable=False)
    StartDate = db.Column(db.DateTime, nullable=False)
    EndDate = db.Column(db.DateTime, nullable=False)
    TotalCost = db.Column(db.Float, nullable=False)
    Status = db.Column(db.String(20), default="Reserved")  # 'Reserved' / 'Active' / 'Completed' / 'Cancelled'
    BookingDate = db.Column(db.DateTime, default=datetime.utcnow)
    DeliveryLocation = db.Column(db.String(255), nullable=True)
    PaymentMode = db.Column(db.String(50), nullable=True)
    PaymentStatus = db.Column(db.String(20), default="Pending")
    HandoverTime = db.Column(db.DateTime, nullable=True)
    ReturnTime = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", backref="rental_bookings", lazy=True)

    @property
    def time_tracking_info(self):
        """Returns a dict containing time tracking info for the rental booking."""
        from datetime import datetime
        now = datetime.utcnow()
        
        info = {
            "status_text": "",
            "elapsed_text": "",
            "overdue": False,
            "duration_text": ""
        }
        
        def format_delta(td):
            days = td.days
            hours = td.seconds // 3600
            minutes = (td.seconds % 3600) // 60
            parts = []
            if days > 0:
                parts.append(f"{days}d")
            if hours > 0:
                parts.append(f"{hours}h")
            if minutes > 0 or len(parts) == 0:
                parts.append(f"{minutes}m")
            return " ".join(parts)

        if self.Status == "Reserved":
            if self.StartDate > now:
                diff = self.StartDate - now
                info["status_text"] = f"Starts in {format_delta(diff)}"
            else:
                info["status_text"] = "Scheduled to start"
        elif self.Status == "Active":
            start = self.HandoverTime or self.StartDate
            if now > start:
                elapsed = now - start
                info["status_text"] = f"Active ({format_delta(elapsed)} elapsed)"
            else:
                info["status_text"] = "Active"
                
            if now > self.EndDate:
                overdue_delta = now - self.EndDate
                info["overdue"] = True
                info["elapsed_text"] = f"Overdue by {format_delta(overdue_delta)}"
            else:
                remaining_delta = self.EndDate - now
                info["elapsed_text"] = f"{format_delta(remaining_delta)} remaining"
        elif self.Status == "Completed":
            start = self.HandoverTime or self.StartDate
            end = self.ReturnTime or self.EndDate
            if end >= start:
                duration = end - start
                info["status_text"] = "Completed"
                info["duration_text"] = f"Duration: {format_delta(duration)}"
            else:
                info["status_text"] = "Completed"
        elif self.Status == "Cancelled":
            info["status_text"] = "Cancelled"
            
        return info

    def __repr__(self):
        return f"<RentalBooking {self.BookingId} (Status: {self.Status})>"

