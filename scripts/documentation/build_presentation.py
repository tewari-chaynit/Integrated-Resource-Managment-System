from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/pdf/IRMS_PBL_Presentation.pdf"
INK, ACC, BG, MUTED = map(HexColor, ["#0F172A", "#4F46E5", "#F8FAFC", "#475569"])
SLIDES = [
    ("Integrated Resource Management System", ["Campus resource management web application", "Bookings, allocations and maintenance", "Planning, forecasting and reporting"], "dashboard", []),
    ("The campus problem", ["Overlapping resource requests", "Limited visibility of availability", "Scattered maintenance records", "Manual follow-up and reporting"], None, ["Manual requests", "Scheduling conflicts", "Delayed decisions"]),
    ("Our proposed solution", ["Centralized resource inventory", "Online requests and reviews", "Waitlist promotion and notifications", "Maintenance and utilization tracking"], None, ["Campus users", "IRMS workspace", "Shared database"]),
    ("System architecture", ["Browser-based presentation", "Flask workflow services", "SQLAlchemy data access", "Alembic schema migrations"], None, ["Browser / Jinja", "Flask services", "Database"]),
    ("Technology stack", ["Python and Flask for application logic", "HTML, CSS and JavaScript for the interface", "SQLite locally and PostgreSQL for deployment", "Pytest and Playwright for verification", "Compose, Gunicorn and nginx deployment files"], None, ["Interface", "Application", "Data"]),
    ("Dashboard and resources", ["Campus statistics and occupancy", "Resource search and filters", "Resource details and booking links", "Open maintenance report counts"], "resources", []),
    ("Booking workflow", ["Select a resource and time", "Check availability and policy", "Review competing requests", "Approve, reject or cancel", "Export approved bookings to calendar"], "bookings", []),
    ("Database relationships", ["Users request bookings", "Resources link to campus locations", "Maintenance records track issues", "Allocations record physical handover"], None, ["User / booking", "Resource", "Location / maintenance"]),
    ("Planning and waitlists", ["Join a waitlist for a desired slot", "Eligible entries can be promoted", "Bundle multiple resources", "Use campus map and QR check-in", "Generate and publish timetables"], "waitlist", []),
    ("Forecasting and OS Lab", ["Forecast approved resource hours", "Compare holdout MAE with a moving average", "Simulate Banker safety and CPU scheduling", "Inspect Gantt charts and wait-for graphs"], "forecast", []),
    ("Results and verification", ["63 functional tests passed", "7 browser tests passed", "80.5% application line coverage", "PostgreSQL concurrency passed locally", "Docker build and hosted CI remain unverified"], None, []),
    ("Future scope and conclusion", ["Integrate institutional calendars", "Evaluate forecasts across an academic year", "Extend accessibility testing with campus users", "Validate hosted deployment and scheduled services", "Thank you — questions and discussion"], "os-lab", []),
]

def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(OUT), pagesize=(960, 540))
    c.setTitle("IRMS PBL Presentation")
    for index, (title, points, screenshot, flow) in enumerate(SLIDES, 1):
        c.setFillColor(BG); c.rect(0, 0, 960, 540, fill=1, stroke=0)
        c.setFillColor(ACC); c.rect(0, 530, 960, 10, fill=1, stroke=0)
        c.setFont("Helvetica-Bold", 12); c.drawString(42, 495, "IRMS  /  PBL FINAL PHASE")
        c.setFillColor(INK); c.setFont("Helvetica-Bold", 29); c.drawString(42, 450, title)
        for n, point in enumerate(points):
            y = 396 - 48*n
            c.setFillColor(ACC); c.circle(49, y+4, 4, fill=1, stroke=0)
            c.setFillColor(INK); c.setFont("Helvetica", 17); c.drawString(63, y, point)
        if screenshot:
            image = ImageReader(str(ROOT / "docs/screenshots" / (screenshot+".png")))
            c.drawImage(image, 510, 140, width=410, height=256, preserveAspectRatio=True)
            c.setFillColor(MUTED); c.setFont("Helvetica", 11)
            c.drawString(510, 124, "Genuine IRMS application screenshot")
        if flow:
            for n, label in enumerate(flow):
                x = 55 + n*300
                c.setFillColor(HexColor("#E0E7FF")); c.roundRect(x, 115, 245, 55, 10, fill=1, stroke=0)
                c.setFillColor(INK); c.setFont("Helvetica-Bold", 15); c.drawCentredString(x+122, 137, label)
                if n < 2:
                    c.setFillColor(ACC); c.drawString(x+260, 137, "→".replace("→", ">"))
        c.setStrokeColor(HexColor("#CBD5E1")); c.line(42, 50, 918, 50)
        c.setFillColor(MUTED); c.setFont("Helvetica", 11)
        c.drawString(42, 29, "Integrated Resource Management System")
        c.drawRightString(918, 29, f"{index:02d} / 12")
        c.showPage()
    c.save()
    print(OUT)

if __name__ == "__main__":
    main()
