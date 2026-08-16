# SmartCity Civic Management Platform

A professional Flask + MySQL smart-city complaint management platform.

## Features
- Citizen registration/login/logout
- Admin and officer roles
- Complaint creation and tracking
- Image evidence upload
- GPS coordinates and interactive Leaflet map
- Automatic category/department/priority suggestion
- Duplicate complaint detection by location/category
- Admin complaint management
- Officer assignment and resolution workflow
- Complaint timeline
- Citizen feedback
- Notifications
- Analytics dashboard
- Responsive UI with dark/light mode
- Search, filters and pagination

## Setup

1. Install MySQL and create the database:
   `mysql -u root -p < database/schema.sql`

2. Create a virtual environment:
   `python -m venv venv`

3. Activate it:
   Windows: `venv\Scripts\activate`
   Linux/macOS: `source venv/bin/activate`

4. Install packages:
   `pip install -r requirements.txt`

5. Copy `.env.example` to `.env` and enter your MySQL password.

6. Run:
   `python app.py`

7. Open:
   http://127.0.0.1:5000

## Demo accounts
After first run, use the Register page to create a citizen. The app also creates:
admin@smartcity.local / Admin@123
officer@smartcity.local / Officer@123

Change these passwords for real deployment.
