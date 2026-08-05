# RoadSentinel AI

**License Plate Recognition + Road Damage Detection**, integrated with a hierarchical **Parking Management system** and **Vehicle Rental logistics**, combined into a single unified Flask + HTML/CSS/JS dashboard platform.

---

## 🛠️ System Overview & Core Pipelines

1. **License Plate Recognition Pipeline** (`plate_detection.py`)
   - YOLO locates the plate, and EasyOCR extracts text using a multi-preprocessed correction engine.
   - Locale-specific character correction handles letter/digit confusion (e.g., `B`↔`8`, `O`↔`0`), repairs state codes, strips `IND` badges, and standardizes layouts.
   - Raises real-time alerts if a detected vehicle number matches an admin-managed blacklist.

2. **Road Damage Detection Pipeline** (`road_damage_detection.py`)
   - YOLO classifies road hazards (e.g., potholes, cracks, surface wear).
   - Captures GPS coordinates automatically using the browser's Geolocation API.
   - Heuristically evaluates damage severity (Low, Medium, High) based on relative bounding box ratios. High-severity hazards automatically trigger repair alerts.

3. **Hierarchical Parking Management** (`routes/parking.py`)
   - Models a strict hierarchy: **Create Location ➔ Create Parking Area ➔ Generate Slots**.
   - Admins define distinct tariffs/rates for each vehicle type (**Four-Wheeler** or **Two-Wheeler**) per location.
   - Slots are categorized by vehicle type and render as interactive grids (Green = Vacant, Red = Occupied) in both the User and Admin portals.
   - Supports duration-based check-in (in minutes) with an automated release mechanism (`release_expired_slots`) and checkout billing.

4. **Vehicle Rental Services** (`routes/rentals.py`)
   - Allows users to book fleet vehicles.
   - Users can choose a delivery location either by entering an address manually or sharing their current coordinates via GPS.
   - Admin manages the key handover lifecycle by advancing states (`Reserved` ➔ `Active` (Handed Over) ➔ `Completed` (Returned) / `Cancelled`).

---

## 🚀 Setup & Execution

### 1. Environment Setup

```bash
# Navigate to the project directory
cd "ROADSENTINEL FINAL(FIXED)"

# Create a virtual environment
python -m venv venv

# Activate the virtual environment
# Windows:
.\venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Configure YOLO Weights

Place your trained YOLO weights in the `models/` directory:
- `models/plate_best.pt` - License plate detector
- `models/damage_best.pt` - Road damage detector

*Note: If these files are missing, the application will still launch successfully, but inference features will display placeholder warnings rather than crashing.*

### 3. Run the Server

```bash
python app.py
```

Open `http://127.0.0.1:5000` in your browser. The SQLite database (`roadsentinel.db`) and static storage folders are created automatically.

---

## 👤 Authentication & Dashboard UI

- **Unified Interface:** The sign-in and registration pages are styled with the modern sidebar layout matching the rest of the application dashboard.
- **Role Allocation:** The first registered account is automatically promoted to **Administrator**. Subsequent accounts are registered as **Standard Users**. Admins can manage account active/inactive statuses and promote/demote users.
- **Strict Validation Rules:**
  - **Phone Number:** Must be exactly **10 digits** (validated via regex on both frontend and backend).
  - **Password:** Must be at least **6 characters** long.

---

## 📊 Documentation & System Design

All design blueprints and schemas have been updated to reflect the new hierarchical models, delivery options, and authentication constraints.

- **System Design Document:** Detailed architecture, DFD, Class, and Sequence diagrams are in [system_design_documentation.md](docs/system_design_documentation.md).
- **Printable PDF:** A professionally compiled PDF containing Use Cases, DFD, Class Diagram, Sequence Diagram, and database Table Designs is available at:
  - [system_design_documentation.pdf](docs/system_design_documentation.pdf)
  - [C:\Users\user\Downloads\System_Design_Documentation.pdf](file:///C:/Users/user/Downloads/System_Design_Documentation.pdf)
