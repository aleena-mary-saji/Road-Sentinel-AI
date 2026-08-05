import os

from flask import Flask

from config import Config
from extensions import db, login_manager


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Auto-copy background image if it exists in the artifacts folder
    bg_dst = os.path.join(app.static_folder, 'images', 'auth_bg.png')
    if not os.path.exists(bg_dst):
        src_path = r"C:\Users\user\.gemini\antigravity\brain\d3f63727-cdee-469c-9dd7-7b8712af6db9\roadsentinel_auth_bg_1782470322144.png"
        if os.path.exists(src_path):
            try:
                os.makedirs(os.path.dirname(bg_dst), exist_ok=True)
                import shutil
                shutil.copy(src_path, bg_dst)
                print("RoadSentinel background image auto-configured successfully.")
            except Exception as e:
                print(f"Error copying background image: {e}")

    db.init_app(app)
    login_manager.init_app(app)

    from models import User

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    from routes.auth import auth_bp
    from routes.main import main_bp
    from routes.admin import admin_bp
    from routes.parking import parking_bp
    from routes.rentals import rentals_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(parking_bp)
    app.register_blueprint(rentals_bp)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["REPORTS_FOLDER"], exist_ok=True)
    os.makedirs(os.path.dirname(app.config["PLATE_MODEL_PATH"]), exist_ok=True)

    with app.app_context():
        db.create_all()
        
        # Seed initial data for Parking & Rentals
        from models import ParkingZone, ParkingSpot, RentalVehicle, Location, LocationTariff, ParkingArea
        if ParkingZone.query.count() == 0:
            zones_data = [
                {"Name": "Zone A - Premium", "Prefix": "A", "Capacity": 5, "HourlyRate": 5.0},
                {"Name": "Zone B - Standard", "Prefix": "B", "Capacity": 10, "HourlyRate": 3.0},
                {"Name": "Zone C - Economy", "Prefix": "C", "Capacity": 15, "HourlyRate": 1.5}
            ]
            for zd in zones_data:
                zone = ParkingZone(Name=zd["Name"], Capacity=zd["Capacity"], HourlyRate=zd["HourlyRate"])
                db.session.add(zone)
                db.session.flush()
                for i in range(1, zd["Capacity"] + 1):
                    spot = ParkingSpot(ZoneId=zone.ZoneId, SpotNumber=f"{zd['Prefix']}-{i:02d}", IsOccupied=False)
                    db.session.add(spot)
            db.session.commit()
            print(" * Seeded default parking zones and spots.")

        if Location.query.count() == 0:
            # Seed Locations
            loc1 = Location(Name="Main Terminal")
            loc2 = Location(Name="North Garage")
            db.session.add_all([loc1, loc2])
            db.session.flush()

            # Seed Tariffs
            t1 = LocationTariff(LocationId=loc1.LocationId, VehicleType="Four-Wheeler", HourlyRate=50.0)
            t2 = LocationTariff(LocationId=loc1.LocationId, VehicleType="Two-Wheeler", HourlyRate=20.0)
            t3 = LocationTariff(LocationId=loc2.LocationId, VehicleType="Four-Wheeler", HourlyRate=40.0)
            t4 = LocationTariff(LocationId=loc2.LocationId, VehicleType="Two-Wheeler", HourlyRate=15.0)
            db.session.add_all([t1, t2, t3, t4])
            db.session.flush()

            # Seed Parking Areas
            area1 = ParkingArea(LocationId=loc1.LocationId, Name="Basement A")
            area2 = ParkingArea(LocationId=loc1.LocationId, Name="Basement B")
            area3 = ParkingArea(LocationId=loc2.LocationId, Name="Ground Level")
            db.session.add_all([area1, area2, area3])
            db.session.flush()

            # Seed Spots for Basement A (Four-Wheeler)
            for i in range(1, 6):
                spot = ParkingSpot(AreaId=area1.AreaId, SpotNumber=f"BA-FW-{i:02d}", VehicleType="Four-Wheeler", IsOccupied=False)
                db.session.add(spot)
            # Seed Spots for Basement A (Two-Wheeler)
            for i in range(1, 4):
                spot = ParkingSpot(AreaId=area1.AreaId, SpotNumber=f"BA-TW-{i:02d}", VehicleType="Two-Wheeler", IsOccupied=False)
                db.session.add(spot)

            # Seed Spots for Basement B (Four-Wheeler)
            for i in range(1, 5):
                spot = ParkingSpot(AreaId=area2.AreaId, SpotNumber=f"BB-FW-{i:02d}", VehicleType="Four-Wheeler", IsOccupied=False)
                db.session.add(spot)

            # Seed Spots for Ground Level (Two-Wheeler)
            for i in range(1, 6):
                spot = ParkingSpot(AreaId=area3.AreaId, SpotNumber=f"GL-TW-{i:02d}", VehicleType="Two-Wheeler", IsOccupied=False)
                db.session.add(spot)

            db.session.commit()
            print(" * Seeded default hierarchical locations, areas, tariffs, and spots.")

        if RentalVehicle.query.count() == 0:
            vehicles_data = [
                {"Make": "Tesla", "Model": "Model 3", "Year": 2023, "LicensePlate": "TS-01-EL-1234", "DailyRate": 120.0, "Status": "Available"},
                {"Make": "Ford", "Model": "Mustang GT", "Year": 2022, "LicensePlate": "FD-09-MS-5678", "DailyRate": 150.0, "Status": "Available"},
                {"Make": "Chevrolet", "Model": "Bolt EV", "Year": 2021, "LicensePlate": "CH-05-BT-9012", "DailyRate": 65.0, "Status": "Available"},
                {"Make": "Jeep", "Model": "Wrangler", "Year": 2023, "LicensePlate": "JP-03-WR-3456", "DailyRate": 95.0, "Status": "Maintenance"}
            ]
            for vd in vehicles_data:
                vehicle = RentalVehicle(
                    Make=vd["Make"],
                    Model=vd["Model"],
                    Year=vd["Year"],
                    LicensePlate=vd["LicensePlate"],
                    DailyRate=vd["DailyRate"],
                    Status=vd["Status"]
                )
                db.session.add(vehicle)
            db.session.commit()
            print(" * Seeded default rental fleet.")

    # Load both YOLO models now, while the server is starting, instead
    # of making the first user's capture request pay that cost. Skipped
    # in the debug reloader's initial parent process so models only
    # load once, not twice.
    if not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        from model_utils import warmup_model

        if warmup_model(app.config["PLATE_MODEL_PATH"]):
            print(" * Plate detection model loaded and ready.")
        else:
            print(" * Plate model not found at models/plate_best.pt - "
                  "vehicle plate detection will be unavailable until it's added.")

        if warmup_model(app.config["DAMAGE_MODEL_PATH"]):
            print(" * Road damage detection model loaded and ready.")
        else:
            print(" * Damage model not found at models/damage_best.pt - "
                  "road damage detection will be unavailable until it's added.")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
