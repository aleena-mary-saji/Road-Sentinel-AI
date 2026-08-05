# RoadSentinel - System Design Documentation

This document contains the abstract, system diagrams, and the database schema specification for the RoadSentinel system.

---

## 1. Project Abstract

**RoadSentinel** is an integrated, AI-powered system designed to streamline urban mobility, road maintenance, and vehicle services. It combines advanced computer vision models (YOLO and EasyOCR) with modular logistics modules to deliver a comprehensive platform for municipalities, administrators, and citizens.

The core platform features two automated pipelines:
1. **License Plate Recognition Pipeline**: Detects vehicle license plates in real-time, extracts text using OCR, applies locale-specific character corrections (such as state-code lookups and character-digit confusion resolution), and tracks entries. If a recognized vehicle matches an admin-managed blacklist, it triggers immediate alerts.
2. **Road Damage Detection Pipeline**: Analyzes uploaded road images, classifies damages (such as potholes, longitudinal cracks, and alligator cracks), tags reports with GPS coordinates automatically via the browser's Geolocation API, and estimates severity (Low, Medium, High) based on relative bounding box area ratios. High-severity damages automatically escalate to repair alerts.

To extend the system beyond detection, **RoadSentinel** incorporates two services:
- **Parking Management Module**: Enables users to check-in/out of parking slots dynamically. It models a strict hierarchy: **Create Location ➔ Create Parking Area ➔ Generate Slots**. Administrators can set distinct hourly tariffs for different vehicle types (Four-Wheelers and Two-Wheelers) per location. Spots display as interactive status grids (Green = Vacant, Red = Occupied) in both admin and user interfaces. Check-ins support duration limits (in minutes) with an automated release mechanism (`release_expired_slots`) and checkout billing.
- **Vehicle Rental Services Module**: Offers a browse-and-book fleet catalog. Users can schedule reservations and specify a delivery location (either by typing an address or sharing their GPS location). Administrators manage the fleet and control key handovers through state transitions (`Reserved` ➔ `Active` ➔ `Completed`/`Cancelled`).
- **Unified Design & Validation**: Enforces strict user registration constraints (exactly 10-digit phone number and at least 6-character password) styled within the unified sidebar dashboard layout.

---

## 2. Use Case Diagram

The Use Case Diagram defines the interactions between the two user roles (**Standard User** and **Administrator**) and the core services of the platform.

```mermaid
graph TD
    %% Actor Definitions
    User((User))
    Admin((Administrator))

    %% User Use Cases
    UC_Register[Register / Login Account<br/>Phone 10-digits / Password >= 6 chars]
    UC_Capture[Capture & Upload Plate/Road Photos]
    UC_History[View Personal Detection History]
    UC_Park[Check-in / Check-out Parking<br/>Interactive Green/Red Grid & Duration Selection]
    UC_Rent[Browse & Reserve Rental Vehicles<br/>Address / GPS Delivery Location]

    %% Admin Use Cases
    UC_ManageUsers[Manage Users - Role/Status]
    UC_ManageParking[Manage Parking Zones, Areas & Locations<br/>Configure Allowed Vehicle Types & Rates]
    UC_ManageRentals[Manage Rental Fleet & Bookings<br/>Key Handover Status Transitions]
    UC_ViewDamages[Inspect Logged Road Damages]
    UC_ManageAlerts[View & Resolve Alerts]
    UC_GenReports[Generate CSV Data Reports]

    %% Connections
    User --> UC_Register
    User --> UC_Capture
    User --> UC_History
    User --> UC_Park
    User --> UC_Rent

    Admin --> UC_Register
    Admin --> UC_ManageUsers
    Admin --> UC_ManageParking
    Admin --> UC_ManageRentals
    Admin --> UC_ViewDamages
    Admin --> UC_ManageAlerts
    Admin --> UC_GenReports
    Admin --> UC_Capture
```

---

## 3. Data Flow Diagram (DFD - Level 1)

This DFD outlines how data flows between external entities, processes, and the database stores within the system.

```mermaid
graph TD
    %% External Entities
    UserEntity[User / Administrator]
    PlateModel[YOLO Plate Model]
    DamageModel[YOLO Damage Model]
    OCR[EasyOCR Engine]

    %% Processes
    P1["1.0 Auth & Session Management"]
    P2["2.0 Image Upload & Geotagging"]
    P3["3.0 AI Inference & Recognition"]
    P4["4.0 Parking Session Control"]
    P5["5.0 Rental Booking Control"]
    P6["6.0 Alerts & Reporting Engine"]

    %% Data Stores
    DB[(SQLite Database)]

    %% Flow Lines
    UserEntity -->|Login / Register Details| P1
    P1 -->|User Profiles| DB
    DB -->|Auth Session State| P1

    UserEntity -->|Upload Image & Coordinates| P2
    P2 -->|Save Upload File| P2
    P2 -->|Forward Raw Image| P3
    P3 -->|Detect License Plate Region| PlateModel
    P3 -->|Detect Potholes/Cracks| DamageModel
    PlateModel -->|Cropped Plate Image| OCR
    OCR -->|Extracted Text| P3
    P3 -->|Save Detection Records| DB

    UserEntity -->|Select Area & Spot ID / Duration| P4
    P4 -->|Write Active Session & Set Spot Occupied| DB
    P4 -->|Calculate Duration & Fees| P4
    DB -->|Get Hourly Tariffs per Location & Vehicle Type| P4

    UserEntity -->|Select Vehicle, Dates & Delivery Address / GPS| P5
    P5 -->|Check Fleet Availability| DB
    P5 -->|Create Booking Record with Delivery Details| DB
    Admin -->|Key Handover State Update| P5

    DB -->|Read Logs & Statuses| P6
    P6 -->|Download CSV Reports| UserEntity
    P6 -->|Display System Alerts| UserEntity
```

---

## 4. Class Diagram

The Class Diagram illustrates the data models and relationships managed by Flask-SQLAlchemy.

```mermaid
classDiagram
    class User {
        +int UserId
        +string Username
        +string PasswordHash
        +string Email
        +string Role
        +string Phone
        +datetime CreatedDate
        +string Status
    }
    
    class ImageUpload {
        +int ImageId
        +int UserId
        +string ImagePath
        +string ImageType
        +datetime UploadDate
        +string ProcessStatus
    }

    class LicensePlate {
        +int PlateId
        +int ImageId
        +string DetectedPlateImage
        +string BoundingBox
        +string DetectionModel
        +float ConfidenceScore
    }

    class VehicleRecognition {
        +int VehicleId
        +int PlateId
        +string VehicleNumber
        +float OCRConfidence
        +boolean IsBlacklisted
        +datetime EntryTime
        +string Status
    }

    class RoadDamage {
        +int DamageId
        +int ImageId
        +string DamageType
        +string Severity
        +numeric Latitude
        +numeric Longitude
        +datetime DetectionDate
        +string Description
    }

    class Alert {
        +int AlertId
        +int VehicleId
        +int DamageId
        +string AlertType
        +string AlertMessage
        +datetime AlertDate
        +boolean IsResolved
    }

    class Report {
        +int ReportId
        +string ReportType
        +datetime GeneratedDate
        +int GeneratedBy
        +string FilePath
        +string Remarks
    }

    class Location {
        +int LocationId
        +string Name
    }

    class LocationTariff {
        +int TariffId
        +int LocationId
        +string VehicleType
        +float HourlyRate
    }

    class ParkingArea {
        +int AreaId
        +int LocationId
        +string Name
    }

    class ParkingSpot {
        +int SpotId
        +int ZoneId
        +int AreaId
        +string SpotNumber
        +string VehicleType
        +boolean IsOccupied
    }

    class ParkingSession {
        +int SessionId
        +int UserId
        +int SpotId
        +string VehicleNumber
        +datetime CheckInTime
        +datetime CheckOutTime
        +float FeeCharged
        +string Status
        +int DurationMinutes
        +datetime ExpiresAt
        +string PaymentMode
        +string PaymentStatus
    }

    class RentalVehicle {
        +int VehicleId
        +string Make
        +string Model
        +int Year
        +string LicensePlate
        +float DailyRate
        +string Status
        +string ImageUrl
    }

    class RentalBooking {
        +int BookingId
        +int UserId
        +int VehicleId
        +datetime StartDate
        +datetime EndDate
        +float TotalCost
        +string Status
        +datetime BookingDate
        +string DeliveryLocation
        +string PaymentMode
        +string PaymentStatus
        +datetime HandoverTime
        +datetime ReturnTime
    }

    User "1" --> "0..*" ImageUpload : uploads
    User "1" --> "0..*" Report : generates
    User "1" --> "0..*" ParkingSession : reserves
    User "1" --> "0..*" RentalBooking : books
    ImageUpload "1" --> "0..*" LicensePlate : contains
    ImageUpload "1" --> "0..*" RoadDamage : contains
    LicensePlate "1" --> "0..*" VehicleRecognition : recognized_as
    VehicleRecognition "1" --> "0..*" Alert : triggers
    RoadDamage "1" --> "0..*" Alert : triggers
    Location "1" --> "0..*" LocationTariff : tariffs
    Location "1" --> "0..*" ParkingArea : areas
    ParkingArea "1" --> "0..*" ParkingSpot : spots
    ParkingSpot "1" --> "0..*" ParkingSession : occupied_by
    RentalVehicle "1" --> "0..*" RentalBooking : rented_for
```

---

## 5. Sequence Diagram

This Sequence Diagram demonstrates the workflow for completing a parking check-in, setting up duration bounds, checking rates, and displaying the status grid.

```mermaid
sequenceDiagram
    autonumber
    actor U as User / Administrator
    participant V as View (parking.html)
    participant C as Controller (routes/parking.py)
    participant M as Model (ParkingSpot / Session)
    participant DB as SQLite DB

    U->>V: Select Location, Area, Spot, Duration & Check-in
    V->>C: POST /parking/check-in
    C->>DB: Fetch Spot, Area & tariff rate
    DB-->>C: Return Spot status & allowed vehicle tariffs
    C->>C: Calculate Expiration Time (CheckInTime + Duration)
    C->>M: Instantiate ParkingSession(Active, ExpiresAt)
    C->>M: Set ParkingSpot.IsOccupied = True
    C->>DB: Commit updates
    DB-->>C: Return commit success
    C-->>V: Redirect to /parking with success flash message
    V-->>U: Render updated page (Occupied spots turn Red, free turn Green)
```

---

## 6. Table Design

Below is the database table design catalog.

### Table: `Users`
Stores account profiles for both standard users and administrators.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **UserId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique identifier for each user profile. |
| **Username** | VARCHAR(100) | UNIQUE, NOT NULL | Account handle chosen by user. |
| **PasswordHash** | VARCHAR(255) | NOT NULL | Hashed representation of account password. |
| **Email** | VARCHAR(150) | UNIQUE, NOT NULL | Primary contact email. |
| **Role** | VARCHAR(20) | NOT NULL (Default: 'User') | System authority level (`Admin` or `User`). |
| **Phone** | VARCHAR(15) | NULL | 10-digit mobile contact number. |
| **CreatedDate** | DATETIME | NOT NULL (Default: UTC Now) | Timestamp when the profile was registered. |
| **Status** | VARCHAR(20) | NOT NULL (Default: 'Active') | Profile lock status (`Active` or `Inactive`). |

### Table: `Locations`
Stores the physical/geographic locations.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **LocationId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique identifier for each location. |
| **Name** | VARCHAR(100) | UNIQUE, NOT NULL | Location name. |

### Table: `LocationTariffs`
Stores rates per vehicle type under specific locations.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **TariffId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique identifier for the tariff entry. |
| **LocationId** | INTEGER | FOREIGN KEY (`Locations.LocationId`), NOT NULL | Mapped location. |
| **VehicleType** | VARCHAR(50) | NOT NULL | Category of allowed vehicles (`Four-Wheeler` / `Two-Wheeler`). |
| **HourlyRate** | FLOAT | NOT NULL | Rate in INR (₹) per hour. |

### Table: `ParkingAreas`
Stores parking sub-areas grouped under locations.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **AreaId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique identifier for the parking area. |
| **LocationId** | INTEGER | FOREIGN KEY (`Locations.LocationId`), NOT NULL | Mapped parent location. |
| **Name** | VARCHAR(100) | NOT NULL | Display name of the area. |

### Table: `ParkingSpots`
Stores individual parking slots.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **SpotId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique spot identifier. |
| **ZoneId** | INTEGER | FOREIGN KEY (`ParkingZones.ZoneId`), NULL | Legacy zone identifier (nullable). |
| **AreaId** | INTEGER | FOREIGN KEY (`ParkingAreas.AreaId`), NULL | Mapped parent parking area. |
| **SpotNumber** | VARCHAR(20) | NOT NULL | Spot index code (e.g., `A-01`, `B-05`). |
| **VehicleType** | VARCHAR(50) | NULL | Spot vehicle type allowance (`Four-Wheeler` / `Two-Wheeler`). |
| **IsOccupied** | BOOLEAN | NOT NULL (Default: `False`) | Occupancy status indicator. |

### Table: `ParkingSessions`
Maintains check-in times and billing states for parking spots.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **SessionId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique transaction instance identifier. |
| **UserId** | INTEGER | FOREIGN KEY (`Users.UserId`), NOT NULL | Account holder who parked. |
| **SpotId** | INTEGER | FOREIGN KEY (`ParkingSpots.SpotId`), NOT NULL | Spot code occupied. |
| **VehicleNumber** | VARCHAR(20) | NOT NULL | License plate text of parked vehicle. |
| **CheckInTime** | DATETIME | NOT NULL (Default: UTC Now) | Parking session check-in timestamp. |
| **CheckOutTime** | DATETIME | NULL | Parking session check-out timestamp. |
| **FeeCharged** | DOUBLE | NULL | Total calculated fee billed in INR (₹). |
| **Status** | VARCHAR(20) | NOT NULL (Default: 'Active') | Session status (`Active` or `Completed`). |
| **DurationMinutes**| INTEGER | NULL | Intended parking duration (in minutes). |
| **ExpiresAt** | DATETIME | NULL | Release timestamp based on booking duration. |
| **PaymentMode** | VARCHAR(50) | NULL | Selected payment mode (`Online` / `In Hand Cash`). |
| **PaymentStatus** | VARCHAR(20) | NOT NULL (Default: 'Pending') | Billing status (`Paid` / `Pending`). |

### Table: `RentalVehicles`
Lists vehicles registered in the active rental fleet.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **VehicleId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique fleet code. |
| **Make** | VARCHAR(100) | NOT NULL | Manufacturer brand. |
| **Model** | VARCHAR(100) | NOT NULL | Model designation. |
| **Year** | INTEGER | NOT NULL | Manufacture year. |
| **LicensePlate** | VARCHAR(20) | UNIQUE, NOT NULL | Alphanumeric plate sequence (normalized string). |
| **DailyRate** | DOUBLE | NOT NULL | Cost in INR (₹) per day. |
| **Status** | VARCHAR(20) | NOT NULL (Default: 'Available') | Fleet availability status (`Available`, `Rented`, `Maintenance`). |
| **ImageUrl** | VARCHAR(255) | NULL | Path to vehicle image graphic. |

### Table: `RentalBookings`
Manages customer reservation cycles and fleet assignments.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **BookingId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique booking code. |
| **UserId** | INTEGER | FOREIGN KEY (`Users.UserId`), NOT NULL | Account booking holder. |
| **VehicleId** | INTEGER | FOREIGN KEY (`RentalVehicles.VehicleId`), NOT NULL | Fleet vehicle assigned. |
| **StartDate** | DATETIME | NOT NULL | Date customer takes possession. |
| **EndDate** | DATETIME | NOT NULL | Date vehicle is scheduled for return. |
| **TotalCost** | DOUBLE | NOT NULL | Total cost for duration in INR (₹). |
| **Status** | VARCHAR(20) | NOT NULL (Default: 'Reserved') | Booking cycle stage (`Reserved`, `Active`, `Completed`, `Cancelled`). |
| **BookingDate** | DATETIME | NOT NULL (Default: UTC Now) | Timestamp when booking was submitted. |
| **DeliveryLocation**| VARCHAR(255)| NULL | Manual address input or GPS coordinates for vehicle delivery. |
| **PaymentMode** | VARCHAR(50) | NULL | Selected payment mode (`Online` / `Cash on Delivery`). |
| **PaymentStatus** | VARCHAR(20) | NOT NULL (Default: 'Pending') | Billing status (`Paid` / `Pending`). |
| **HandoverTime** | DATETIME | NULL | Handover collection timestamp. |
| **ReturnTime** | DATETIME | NULL | Return completion timestamp. |

### Table: `ImageUploads`
Stores references to raw photos captured by users or system feeds.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **ImageId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique identifier for each uploaded image. |
| **UserId** | INTEGER | FOREIGN KEY (`Users.UserId`), NOT NULL | Owner who captured/uploaded the file. |
| **ImagePath** | VARCHAR(255) | NOT NULL | Storage path of the image file on server disk. |
| **ImageType** | VARCHAR(50) | NULL | Upload category (`vehicle` or `road`). |
| **UploadDate** | DATETIME | NOT NULL (Default: UTC Now) | Upload timestamp. |
| **ProcessStatus** | VARCHAR(50) | NOT NULL (Default: 'Pending') | Status of AI pipelines (`Pending`/`Processed`/`Failed`). |

### Table: `LicensePlates`
Stores cropped bounding box plate details localized by the YOLO model.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **PlateId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique plate crop identifier. |
| **ImageId** | INTEGER | FOREIGN KEY (`ImageUploads.ImageId`), NOT NULL | Link to original full-resolution upload. |
| **DetectedPlateImage** | VARCHAR(255) | NOT NULL | Path to cropped plate graphic resource. |
| **BoundingBox** | VARCHAR(100) | NULL | Pixel coordinates of plate bbox (`"x1,y1,x2,y2"`). |
| **DetectionModel** | VARCHAR(100) | NULL | Identifier of model variant. |
| **ConfidenceScore** | FLOAT | NULL | Bounding box detection probability score. |

### Table: `VehicleRecognition`
Contains OCR-extracted alphanumeric results from cropped plates.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **VehicleId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique recognition instance record. |
| **PlateId** | INTEGER | FOREIGN KEY (`LicensePlates.PlateId`), NOT NULL | Reference to plate image segment. |
| **VehicleNumber** | VARCHAR(20) | NOT NULL | Alphanumeric plate sequence (normalized string). |
| **OCRConfidence** | FLOAT | NULL | OCR string reading confidence percentage. |
| **IsBlacklisted** | BOOLEAN | NOT NULL (Default: `False`) | Flag marking suspicious/restricted vehicles. |
| **EntryTime** | DATETIME | NULL | Checked-in timestamp at detection post. |
| **Status** | VARCHAR(50) | NOT NULL (Default: 'Verified') | Recognition quality (`Verified` or `Unreadable`). |

### Table: `RoadDamages`
Stores classification and geolocations of road hazards.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **DamageId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique road damage log entry. |
| **ImageId** | INTEGER | FOREIGN KEY (`ImageUploads.ImageId`), NOT NULL | Link to source photo upload. |
| **DamageType** | VARCHAR(50) | NOT NULL | Damage category (`Pothole`, `Crack`, `Surface`). |
| **Severity** | VARCHAR(20) | NULL | Calculated severity level (`Low`, `Medium`, `High`). |
| **Latitude** | NUMERIC(10, 8) | NULL | GPS latitude fetched from capture device. |
| **Longitude** | NUMERIC(11, 8) | NULL | GPS longitude fetched from capture device. |
| **DetectionDate** | DATETIME | NOT NULL (Default: UTC Now) | Log timestamp. |
| **Description** | VARCHAR(255) | NULL | Textual remarks about road conditions. |

### Table: `Alerts`
Triggered security or maintenance notifications.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **AlertId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique system notification identifier. |
| **VehicleId** | INTEGER | FOREIGN KEY (`VehicleRecognition.VehicleId`), NULL | Link to blacklisted vehicle (if applicable). |
| **DamageId** | INTEGER | FOREIGN KEY (`RoadDamages.DamageId`), NULL | Link to severe road damage (if applicable). |
| **AlertType** | VARCHAR(50) | NOT NULL | Trigger category (`Vehicle` or `Damage`). |
| **AlertMessage** | VARCHAR(255) | NOT NULL | Explanatory message detail. |
| **AlertDate** | DATETIME | NOT NULL (Default: UTC Now) | Alert trigger timestamp. |
| **IsResolved** | BOOLEAN | NOT NULL (Default: `False`) | Toggle marking whether threat/repair has been handled. |

### Table: `Reports`
Logs compiled system report exports generated by administrators.

| Column Name | Data Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| **ReportId** | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique file reference entry. |
| **ReportType** | VARCHAR(50) | NOT NULL | Category of report (`Vehicle`, `Road`, `Summary`). |
| **GeneratedDate** | DATETIME | NOT NULL (Default: UTC Now) | Generation timestamp. |
| **GeneratedBy** | INTEGER | FOREIGN KEY (`Users.UserId`), NOT NULL | Admin user who triggered compilation. |
| **FilePath** | VARCHAR(255) | NULL | Server path to compile CSV spreadsheet. |
| **Remarks** | VARCHAR(255) | NULL | Compilation comment notes. |
