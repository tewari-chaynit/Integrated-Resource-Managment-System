"""Build the illustrated IRMS project guide from the current implementation."""
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/pdf/IRMS_Complete_Guide_and_Limitations.pdf"
SECTIONS = [
    ("Purpose and scope", [
        ("Campus problem", "A college shares laboratories, classrooms and equipment across departments. Separate spreadsheets make it difficult to see whether a resource is available, who approved a reservation and who is responsible for returning equipment. IRMS brings these records into one workspace."),
        ("Operating model", "A resource has a type, capacity, location and operational status. A booking reserves a time interval. An allocation records physical handover and expected return. Maintenance records capture issues and their resolution. These records serve different purposes and retain their own histories."),
        ("Users", "Students request resources and follow their bookings and notifications. Faculty can request resources and may receive automatic approval under the configured duration limit. Administrators review requests, coordinate inventory and use reports, planning and the OS Lab."),
        ("Project boundary", "The system is designed for a college project and a small campus group. The seed dataset is fictional and supports repeatable demonstrations. Institutional deployment requires local operating settings, hosting and scheduled processing.")]),
    ("Architecture and data flow", [
        ("Application layers", "Flask renders Jinja pages and provides JSON endpoints. Workflow functions in services.py coordinate bookings, reviews, allocations and notifications. Planning functions in advanced.py combine resource availability, waitlists, bundles and timetables. SQLAlchemy maps these objects to the database."),
        ("A booking request", "The browser submits resource and time fields. The service parses the interval, applies the role policy and checks for conflicting approved bookings. It creates a pending or automatically approved booking, records the relevant activity and returns the result. A later review repeats the conflict check."),
        ("Live updates", "The occupancy stream sends server-sent events to connected browser clients. The page updates occupancy information from those events. Each worker maintains its own connection handling, so deployment capacity depends on the number of threads and connected clients."),
        ("Persistence", "Alembic revisions describe schema evolution. SQLite is convenient for local use. The Compose configuration provides PostgreSQL, the application and nginx. The proxy forwards requests and allows event streams to remain open.")]),
    ("Data model and history", [
        ("Core records", "Users request bookings for resources. A resource references a campus location and also retains a location label for existing views. Maintenance and allocation rows refer to a resource. Notifications belong to a user, and audit records describe important workflow actions."),
        ("Planning records", "A waitlist entry describes a desired resource and interval. A bundle groups bookings for several resources. A timetable plan stores scheduled and unscheduled sessions, comparison information and publication state. Campus locations hold map coordinates and may share an uploaded map image."),
        ("Retirement", "Resource retirement preserves historical records. The workflow blocks retirement while active allocations or future unresolved bookings remain. Administrators resolve those obligations before retiring the resource. User soft deletion remains outside the implemented workflow."),
        ("Integrity", "Booking intervals must end after they start. PostgreSQL adds an exclusion constraint for overlapping approved intervals on the same resource. Application checks also enforce the configured buffer. SQLite lacks the PostgreSQL constraint, so its concurrent behavior needs separate evaluation.")]),
    ("Campus time and operating hours", [
        ("Input and storage", "The default campus timezone is Asia/Kolkata. Browser forms interpret dates and times in the campus zone and convert them to UTC for storage. The API uses UTC by default and accepts time_zone=campus for campus input. Display helpers convert stored timestamps back to the configured zone."),
        ("Example", "A 09:00 to 10:00 IST reservation corresponds to 03:30 to 04:30 UTC on the same date. The visible time label identifies the campus zone. Changing the configured zone changes display and operating-window interpretation, so administrators should review existing schedules before changing it."),
        ("Capacity", "Operating hours default to 08:00 to 18:00 Monday through Saturday. The available hours in a date range are the sum of each open day's window. For six open days, one resource has 60 available hours. Twelve booked hours within those windows imply 20 percent utilization."),
        ("Boundaries", "Reports clip booking duration to operating windows. New requests must fit the campus operating window. Existing historical intervals are clipped for reporting. The current date-plus-time representation cannot represent a campus interval that crosses a UTC date boundary. Such input is rejected. Overnight operating windows require a different storage model.")]),
    ("Resources and campus map", [
        ("Inventory", "The Resources workspace supports searching and filtering the inventory, switching views and opening a resource detail page. Details connect the resource to booking and maintenance actions. Capacity and status help users judge whether a space or item meets their needs."),
        ("Locations", "A campus location is a database record with a name and map coordinates. Resources link to it by ID. Existing location labels are backfilled during migration. The application keeps the legacy label aligned when resource records change."),
        ("Map workflow", "An administrator can upload a campus image and position location pins by dragging them. The map uses relative coordinates so pins scale with the displayed image. Selecting a location reveals the resources associated with that location."),
        ("QR labels", "Resource labels open the resource QR page. The scanner can use a supported browser camera or accept a pasted label link. Check-in depends on the booking time window and the associated resource. A QR label alone does not establish physical presence.")]),
    ("Booking lifecycle", [
        ("Request", "A user selects a resource and interval. The service checks the interval, resource availability and weekly allowance. Student and faculty priorities are derived from the role. Faculty requests shorter than the configured threshold can be approved automatically."),
        ("Review", "Pending requests can be approved or rejected by an administrator. Before approval, the service checks for an existing approved reservation and the configured buffer. The review records its time and note and creates a notification. Competing requests can be reviewed together."),
        ("Recurring requests", "A recurring request creates weekly occurrences for up to ten weeks. The workflow creates the occurrences together. If validation fails during creation, the transaction is rolled back. Each resulting booking remains a separate record for later review."),
        ("Calendar and cancellation", "The Bookings workspace offers list and calendar views. Approved bookings can be exported as calendar files. Cancelling a booking frees its interval and triggers a waitlist promotion attempt. A physical allocation is tracked separately from the reservation.")]),
    ("Waitlists, bundles and check-in", [
        ("Waitlist", "A user joins a waitlist for a resource and time interval. Duplicate waiting entries for the same user and interval are rejected. Promotion considers priority and age, then attempts to create an eligible booking. A successful promotion records the resulting state and notifies the user."),
        ("Example", "Suppose a lab has an approved 10:00 to 11:00 booking and another user waits for that interval. When the original booking is cancelled, promotion checks the waiting entry against current availability and policies. A successful promotion creates an approved booking."),
        ("Bundles", "A bundle groups two or more resources needed for the same activity. Creation and review operate across the constituent bookings in a transaction. A failed component prevents partial completion. Cancelling a bundle attempts promotion for each affected resource."),
        ("No-shows", "An approved booking can be checked in through the resource QR workflow within the allowed window. The release process marks eligible unclaimed bookings as no-shows and tries the waitlist. Request-driven sweeps are throttled. The Compose scheduler runs release-no-shows every five minutes and send-mail every minute.")]),
    ("Allocations and maintenance", [
        ("Handover", "An allocation represents a physical issue of a resource to a user. It records the expected return and can reference a booking. Staff can record a return and inspect whether the item came back after its expected time."),
        ("Maintenance", "A maintenance report describes a problem with a resource. Its status tracks progress through resolution. Resource availability is recalculated as operational records change. A resource under maintenance may be unavailable for new reservations."),
        ("Late returns", "The report calculates the late-return rate from returned allocations in the selected date range. The numerator is the number returned after the expected return time. The denominator is all returned allocations in that range. An empty denominator is displayed as no data."),
        ("Operational example", "A projector may have a future reservation while another record tracks its current physical handover. If damage is reported, staff resolve the maintenance issue and review affected reservations. Keeping the records separate preserves the timeline of each activity.")]),
    ("Forecasts and evaluation", [
        ("Method", "The forecast builds a daily series of approved booking hours per resource. It fits a linear trend and calculates average residuals by weekday. Future values combine the trend and the weekday adjustment, bounded between zero and that day's operating capacity."),
        ("Backtesting", "The final seven historical days are withheld. The model is trained on the earlier days and predicts the withheld week. Mean absolute error is the average of the absolute differences between predicted and observed hours. An MAE of 1.2 means an average error of 1.2 hours per day."),
        ("Baseline", "The comparison uses the mean of the preceding seven training days as a moving-average baseline. Both predictions are capped by operating capacity. A lower MAE is better on that holdout. One week of evaluation cannot establish accuracy across an entire academic year."),
        ("Maintenance indicator", "The maintenance score combines open reports, recent reports and overdue allocations into a capped heuristic. It helps identify resources to inspect. It is not a measured probability of failure. Holidays and changes in teaching schedules can affect forecast reliability.")]),
    ("Timetable generation", [
        ("Inputs", "A plan contains sessions with a cohort, resource type, capacity and optional faculty or room preference. Candidate slots contain a date, start and end. Optional breaks block intervals. Faculty availability limits a named faculty member to the supplied windows."),
        ("Greedy search", "The greedy approach considers sessions in order and takes the first feasible candidate. A candidate must fit the resource type and capacity and avoid resource, cohort and faculty conflicts. Resource conflicts include the configured buffer."),
        ("Bounded search", "The optimized option explores alternative placements, prioritizing sessions with fewer choices. The search stops after a bounded number of nodes. It compares its scheduled count with the greedy result. A higher count shows an improvement for that input, while the bound prevents a guarantee of global optimality."),
        ("Publication", "A generated plan is a draft. Publishing creates approved reservations after checking current conflicts and previously published cohort and faculty slots. Changes between generation and publication may invalidate the draft. Regenerate or resolve conflicts before trying again.")]),
    ("Reports and audit history", [
        ("Utilization", "Reports accept an inclusive campus date range. For each resource the system sums approved hours within operating windows and divides by available operating hours. The table provides booking counts, hours and percentages. Export the selected range as PDF or CSV."),
        ("Peak starts", "The heatmap counts approved booking starts by weekday and hour. A darker cell indicates more starts. This is a count of starts, so it does not directly measure how long the resource remained occupied during that hour."),
        ("Review and attendance", "Average approval time uses the elapsed time between request creation and review for approved bookings. The no-show rate compares no-show records with bookings selected in the range. Returns are filtered by return date for late-return calculations."),
        ("Audit history", "The audit workspace provides filters for actor, action, entity and date and can export the filtered history as CSV. An audit entry records the operation and associated context. Use it to reconstruct a sequence of changes alongside booking and allocation records.")]),
    ("Operating systems laboratory", [
        ("Banker safety", "The Banker demonstration compares each process's remaining need with the work vector. A process whose need fits can finish and release its allocation. The visualization shows the sequence and work-vector changes. If no unfinished process can proceed, the state is unsafe."),
        ("Resource requests", "A request must fit the process's remaining need and the currently available vector. The algorithm tentatively allocates the requested units and runs the safety check. It grants the request only if the resulting state is safe."),
        ("CPU scheduling", "The simulator supports shortest job first, priority scheduling and round robin. SJF and priority choose among ready jobs. Round robin gives a job up to the selected time quantum before returning unfinished work to the queue. The Gantt chart shows execution intervals."),
        ("Metrics and graphs", "Turnaround time is completion minus arrival. Waiting time is turnaround minus CPU burst for the simulated jobs. The wait-for graph connects a waiting user to a holder of an overlapping resource slot. A directed cycle is highlighted for discussion; the graph is an educational model.")]),
    ("Worked example: Banker safety", [
        ("Initial state", "Consider two resource types and two processes. Available is [1, 1]. P0 holds [0, 1] and declares maximum [1, 2]. P1 holds [1, 0] and declares maximum [2, 1]. Subtract allocation from maximum to obtain need [1, 1] for both processes."),
        ("Safety sequence", "P0's need fits the initial work vector [1, 1]. When P0 finishes, add its allocation to work, giving [1, 2]. P1 can now finish and release [1, 0], giving [2, 2]. The sequence P0 then P1 is a witness that the state is safe."),
        ("A resource request", "Starting again from the initial state, let P1 request [1, 0]. It fits both need and availability. Tentatively set available to [0, 1] and P1 allocation to [2, 0]. P1's remaining need becomes [0, 1], so P1 can finish first. The resulting work is [2, 1], enough for P0 to finish."),
        ("Interpreting the result", "A safe sequence proves that all processes can complete under the declared maximum demands. An unsafe state lacks such a sequence under this test. It does not necessarily mean that every process is already deadlocked.")]),
    ("Worked example: CPU scheduling", [
        ("Input", "Use P0 with arrival 0 and burst 5, P1 with arrival 1 and burst 3, and P2 with arrival 2 and burst 4. The units are abstract CPU time units. Each job needs one CPU burst."),
        ("Shortest job first", "Nonpreemptive SJF starts P0 at time 0 because it is the only ready job. At time 5, P1 is shorter than P2, so P1 runs until 8 and P2 until 12. Waiting times are 0, 4 and 6. Their mean is 3.33. Turnaround times are 5, 7 and 10, averaging 7.33."),
        ("Round robin", "With quantum 2, the execution sequence is P0 0-2, P1 2-4, P2 4-6, P0 6-8, P1 8-9, P2 9-11 and P0 11-12. Completion times are 12, 9 and 11. Waiting times are 7, 5 and 5, averaging 5.67."),
        ("Reading the chart", "Each Gantt segment shows which process owns the CPU during that interval. Round robin provides earlier turns to later arrivals in this example. The mean waiting time depends on the input and quantum. Try changing the arrival times to compare the policies.")]),
    ("API and background processing", [
        ("Interface", "The versioned JSON interface is available under /api/v1. Existing /api routes remain available. The OpenAPI document is at /api/v1/openapi.json and the browsable reference is at /docs. Resource and booking lists support page and per_page parameters."),
        ("Time contract", "API booking input uses UTC by default. Clients that send campus-local values should include time_zone=campus. Use the configured timezone when presenting returned times. Conflicting requests can produce a conflict response, and invalid input produces an error response."),
        ("Notifications", "Workflow events create in-app notifications. When mail delivery is configured, relevant messages are added to an outbox. The send-mail command delivers queued messages. The Compose scheduler runs send-mail every minute. Monitor delivery failures and configure SMTP for actual delivery."),
        ("Health and streams", "The /health endpoint checks database connectivity. The live occupancy endpoint streams updates to browser clients. Long-lived connections consume server resources. Monitor worker capacity and use the proxy configuration supplied with Compose.")]),
    ("Interface and accessibility", [
        ("Navigation", "The top bar includes search, notifications and a user menu. Sidebar items are grouped by workspace. Planning combines availability, waitlists, bundles, map, QR labels, forecasts and timetables. Administrative workspaces appear for administrators."),
        ("Small screens", "The responsive interface uses a menu drawer on narrow screens. Cards and form fields reflow, and tables can scroll horizontally where necessary. The command palette opens with Ctrl+K or Cmd+K and links to common pages."),
        ("Feedback", "Forms show validation messages and workflow feedback. Status labels distinguish pending, approved and other states. Notifications can be marked as read. Saved resource filters reduce repeated selection for frequent searches."),
        ("Verification", "Playwright tests exercise the reports, command palette, planning and scheduling views. An axe audit checks the dashboard against selected WCAG A and AA rules. Automated checks cover only part of accessibility. Keyboard, screen-reader and real-user testing remain valuable.")]),
    ("Migrations and deployment", [
        ("Fresh installation", "Create a Python virtual environment, install requirements, run flask --app wsgi db upgrade, then run the seed command if you want the fictional campus dataset. Start app.py for local development. The README contains PowerShell examples."),
        ("Existing data", "The local launcher checks an unversioned SQLite schema against the baseline. For compatible databases it creates a timestamped backup in the database's backups folder, stamps the baseline and applies migrations. A later revision restores missing booking and resource checks. Incompatible schemas stop for review. The manual adopt-db command also validates and backs up before stamping."),
        ("Container stack", "Compose starts PostgreSQL, the Gunicorn application and nginx. Set the environment values described in the README and run docker compose up --build -d. The application applies migrations on startup. The backup script creates a PostgreSQL dump from the database container."),
        ("Deployment limits", "Compose configuration validated locally using Docker Compose 5.8.1. The build could not connect to the Docker engine. Hosted GitHub Actions remains unverified. A live deployment needs an institutional hosting account and configuration. Test database restoration, scheduled jobs and the expected number of concurrent users in the target environment.")]),
    ("Navigation and daily operations", [
        ("Dashboard and navigation", "The sidebar groups dashboard, notifications, resources, bookings, allocations, maintenance and planning. Administrators also see reports, audit history, campus team and OS Lab. The top bar provides search, notifications and a user menu. The mobile drawer opens from Menu."),
        ("Bookings and handover", "Use Bookings to switch between list and calendar views. Create a request from a resource or the booking form. Review eligible requests, export approved reservations as calendar files and record physical handovers under Allocations."),
        ("Maintenance", "Report an issue against a resource. Administrators can move reports through pending, in progress and done. The dashboard and sidebar count open reports using the same rule. Multiple reports may refer to one resource."),
        ("Planning", "Planning includes availability suggestions, waitlists, bundles, campus map, QR labels, forecasts and timetable generation. Select a location pin to inspect linked resources. Faculty availability and breaks can be entered using the timetable form.")]),
    ("Known faults and limitations", [
        ("Scheduling and data", "SQLite does not enforce the PostgreSQL overlap constraint. Campus intervals crossing a UTC date boundary are rejected by the current date-and-time model. Timetable search is bounded and can stop before finding a global optimum."),
        ("Forecast limitations", "Forecasts use approved booking history and weekday adjustments. Holidays and abrupt timetable changes can reduce accuracy. Maintenance indicators are heuristic scores and do not measure failure probability. A seven-day holdout gives limited evidence."),
        ("Operational dependencies", "Mail delivery needs institution-specific SMTP configuration and a running scheduler. QR camera scanning depends on browser and device support. A pasted label link is available as a fallback. Campus map images and locations require local setup."),
        ("Verification gaps", "Compose configuration passed locally. The build requires a running Docker engine, which was unavailable. Hosted GitHub Actions remains unverified. PostgreSQL concurrency passed locally. Authentication and role verification require separate review before deployment. User retirement and optional language support remain future work.")]),
    ("Testing and limitations", [
        ("Local checks", "The functional suite uses isolated SQLite databases and covers booking, planning, reporting and migration behavior. Browser tests launch a temporary server and dataset. The repository includes GitHub Actions jobs for functional tests, coverage and browser accessibility checks."),
        ("Concurrency", "The PostgreSQL simultaneous-approval test is skipped by default when IRMS_TEST_POSTGRES_URL is absent. It passed separately on PostgreSQL 16.16. The CI workflow is configured to run it with PostgreSQL and btree_gist. A hosted run has not been verified."),
        ("Evidence", "An earlier local functional run recorded 63 passing tests and one skipped PostgreSQL test, with 80.5 percent application line coverage. Seven browser tests passed. PostgreSQL 16.16 passed separately, including overlap rejection and adjacent interval acceptance. These historical totals predate the current calendar changes. The follow-up selected suite passed 36 tests, recorded in output/verification/followup-functional.xml."),
        ("Future work", "Validate forecasts across a full academic year, expand browser and accessibility coverage, and rehearse recovery with real operating procedures. User retirement, optional language support and institution-specific integrations remain future work. Review authentication and role verification separately before deployment.")]),
    ("PBL problem and objectives", [
        ("Problem", "Shared rooms and equipment are often managed through paper registers or separate spreadsheets. Staff need a common view of availability, approvals, returns and maintenance."),
        ("Measurable targets", "Proposed targets are a booking request in under one minute, no overlapping approved reservations for a resource, and a visible status for every request. These are evaluation targets. Collect timed observations and test results to assess them."),
        ("Scope", "The project supports students, faculty and administrators for a small campus group. Institutional adoption requires local policies, operational ownership and feedback from actual users."),
        ("Evidence status", "The fictional seed supports repeatable demonstrations. Interviews, surveys and before-and-after timing have not been collected. Use docs/pbl_study_kit.md and the anonymous CSV template to record actual observations. The analysis script calculates completion and SUS scores.")]),
    ("PBL existing systems and requirements", [
        ("Comparison", "Paper registers are accessible offline but require manual conflict checks. Spreadsheets are flexible but need coordination. Google Calendar shows events and availability. Commercial systems may offer additional workflows with subscription and configuration costs."),
        ("Functional requirements", "Students request and track bookings. Faculty reserve resources and view outcomes. Administrators review requests, maintain inventory, manage maintenance and inspect reports. Waitlists support eligible requests for occupied slots."),
        ("Quality requirements", "Show campus-local times, support narrow screens, preserve history and provide clear validation. Prevent conflicting approvals using application checks and the PostgreSQL database constraint. Measure response times in the intended environment."),
        ("User stories", "As a student, I want to find a free lab slot. As faculty, I want to track a reservation. As an administrator, I want to review competing requests and inspect utilization before assigning resources.")]),
    ("PBL validation and teamwork", [
        ("User study", "Invite a lab assistant or head of department for a voluntary interview and recruit 15 to 20 students and faculty for a task study. Ask participants to find a resource, request a slot and check its status. Record completion and elapsed time."),
        ("Usability score", "After the tasks, administer the ten standard System Usability Scale questions on a five-point scale. For odd items subtract one from the response. For even items subtract the response from five. Multiply the sum by 2.5."),
        ("Team evidence", "Record actual names, roles, contributions and weekly milestones. Link commits to delivered work and describe challenges and lessons. These records require the team’s own evidence."),
        ("Test evidence", "Maintain a table with case ID, requirement, input, expected outcome, actual outcome and result. Include invalid dates, closed hours, conflicting requests, cancellation and campus midnight. Record the execution date and environment.")]),
    ("Course links and responsible use", [
        ("Course mapping", "Operating systems concepts include scheduling, resource safety and wait-for graphs. Database concepts include keys, transactions, constraints and migrations. Software engineering covers requirements, testing and version control. Networking covers HTTP and server-sent events."),
        ("Privacy", "The system stores account names, email addresses, role, booking activity and audit records. Users see their own work; administrators manage campus operations. Limit access to operational needs and define a retention policy with the college."),
        ("OS model boundary", "Bundle approval applies the Banker request check to one process needing each resource in the bundle. All resources must be available together. This model has no partial holds. The OS Lab derives a wait-for graph from pending and approved bookings. The waitlist ranks requests by priority adjusted for age."),
        ("References and handover", "Consult the Flask, SQLAlchemy, PostgreSQL and Alembic documentation and the standard SUS questionnaire. Record the release tag, actual contributors and license before submission. Evaluator access is described in the project README.")]),
    ("Viva walkthrough", [
        ("Opening", "Begin on the dashboard and explain resource counts, live occupancy and the review queue. Open a resource and show its location, capacity and booking action. Use a future interval so the workflow can be completed during the presentation."),
        ("Coordination", "Submit a request, inspect competing requests as an administrator and approve one. Show the calendar entry and export. Join a waitlist for an occupied interval, then cancel the original booking and inspect the promotion result."),
        ("Planning", "Open the campus map and select a pin. Explain the location relationship and QR check-in window. Compare forecast MAE with the moving-average baseline. Generate a timetable and compare the greedy and bounded-search scheduled counts."),
        ("Closing", "Run a CPU simulation and explain one Gantt interval and its waiting time. Show date-filtered reports and audit history. Finish with hosted CI and deployment checks. PostgreSQL concurrency passed locally on version 16.16. The live walkthrough includes captions and synthesized English narration. Voice attribution is in output/video/Voice_Attribution.txt.")]),
]

NAVY = colors.HexColor("#0F172A")
INDIGO = colors.HexColor("#4F46E5")
MUTED = colors.HexColor("#64748B")
PALE = colors.HexColor("#EEF2FF")
W, H = A4


def paragraph(c, text, x, y, width, size=10.5, color=NAVY, leading=15):
    style = ParagraphStyle("body", fontName="Helvetica", fontSize=size, leading=leading,
                           textColor=color, alignment=TA_LEFT)
    p = Paragraph(escape(text), style)
    _, height = p.wrap(width, H)
    p.drawOn(c, x, y-height)
    return y-height


def frame(c, number, label):
    c.setFillColor(INDIGO)
    c.rect(0, H-7, W, 7, fill=1, stroke=0)
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(INDIGO)
    c.drawString(42, H-33, "IRMS  /  PROJECT GUIDE")
    c.setStrokeColor(colors.HexColor("#E2E8F0"))
    c.line(42, 40, W-42, 40)
    c.setFont("Helvetica", 8)
    c.setFillColor(MUTED)
    c.drawString(42, 25, label)
    c.drawRightString(W-42, 25, str(number))


def heading(c, title):
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 24)
    c.drawString(42, H-78, title)
    return H-102


def diagram_page(c, number):
    frame(c, number, "Architecture and booking states")
    heading(c, "Workflow diagrams")
    def box(x, y, w, text):
        c.setFillColor(PALE)
        c.setStrokeColor(INDIGO)
        c.roundRect(x, y, w, 36, 7, fill=1, stroke=1)
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 10)
        c.drawCentredString(x+w/2, y+13, text)
    def arrow(x1, y1, x2, y2):
        from math import atan2, cos, sin, pi
        c.setStrokeColor(INDIGO)
        c.setFillColor(INDIGO)
        c.line(x1, y1, x2, y2)
        a = atan2(y2-y1, x2-x1)
        p = c.beginPath()
        p.moveTo(x2, y2)
        for t in (a+5*pi/6, a-5*pi/6):
            p.lineTo(x2+8*cos(t), y2+8*sin(t))
        p.close()
        c.drawPath(p, fill=1, stroke=0)
    c.setFillColor(INDIGO)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(42, 710, "Application data flow")
    for y, text in ((650, "Browser"), (575, "Flask web / JSON API"), (500, "Workflow and planning services"), (425, "SQLAlchemy / database")):
        box(140, y, 315, text)
    for y in (650, 575, 500):
        arrow(297, y, 297, y-39)
    c.setFillColor(INDIGO)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(42, 367, "Booking state transitions")
    box(42, 290, 120, "Pending")
    box(230, 290, 120, "Approved")
    box(422, 290, 120, "No-show")
    arrow(162, 308, 230, 308)
    arrow(350, 308, 422, 308)
    box(42, 205, 120, "Rejected")
    box(230, 205, 120, "Cancelled")
    arrow(80, 290, 80, 241)
    arrow(290, 290, 290, 241)
    arrow(162, 290, 230, 223)
    paragraph(c, "Review or policy approves a pending booking. Review may reject it. Cancellation is available for eligible pending or approved bookings. A missed check-in window can produce a no-show.", 42, 165, W-84)
    c.showPage()


def entity_page(c, number):
    frame(c, number, "Entity relationships")
    heading(c, "Core entity relationships")
    pairs = (("User", "Booking", "requests"), ("Resource", "Booking", "reserved for"),
             ("Campus location", "Resource", "contains"), ("User", "Notification", "receives"),
             ("User", "Waitlist entry", "joins"), ("Resource", "Waitlist entry", "requested"),
             ("Resource", "Maintenance", "has"), ("Resource", "Allocation", "issued as"),
             ("Bundle", "Bundle item", "contains"), ("Booking", "Bundle item", "grouped in"))
    for i, (left, right, relation) in enumerate(pairs):
        y = 686-i*52
        for x, name in ((42, left), (397, right)):
            c.setFillColor(PALE)
            c.setStrokeColor(INDIGO)
            c.roundRect(x, y, 155, 32, 6, fill=1, stroke=1)
            c.setFillColor(NAVY)
            c.setFont("Helvetica-Bold", 10)
            c.drawCentredString(x+77.5, y+11, name)
        c.setStrokeColor(MUTED)
        c.line(197, y+16, 397, y+16)
        c.setFillColor(colors.white)
        c.rect(237, y+18, 120, 12, fill=1, stroke=0)
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 8)
        c.drawCentredString(297, y+20, relation)
    paragraph(c, "Each row shows a relationship between records. Cardinalities and additional entities appear in docs/architecture.md.", 42, 125, W-84)
    c.showPage()


def pbl_diagram_page(c, number, kind):
    titles = {"cases": "Use cases and approval sequence", "flow": "Data flow diagrams",
              "entities": "Entity relationships and cardinality"}
    frame(c, number, "PBL design diagrams")
    heading(c, titles[kind])

    def box(x, y, width, label):
        c.setFillColor(PALE)
        c.setStrokeColor(INDIGO)
        c.roundRect(x, y, width, 34, 6, fill=1, stroke=1)
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(x + width/2, y+12, label)

    def line(x1, y1, x2, y2):
        from math import atan2, cos, sin, pi
        c.setStrokeColor(INDIGO)
        c.setFillColor(INDIGO)
        c.line(x1, y1, x2, y2)
        angle = atan2(y2-y1, x2-x1)
        path = c.beginPath()
        path.moveTo(x2, y2)
        for a in (angle+5*pi/6, angle-5*pi/6):
            path.lineTo(x2+7*cos(a), y2+7*sin(a))
        path.close()
        c.drawPath(path, fill=1, stroke=0)

    if kind == "cases":
        paragraph(c, "Actors and permitted workflows", 42, 730, 500, 12, INDIGO)
        for y, actor, actions in ((665, "Student", "Browse / request / waitlist"),
                                  (610, "Faculty", "Browse / request / track"),
                                  (555, "Administrator", "Review / manage / report")):
            box(42, y, 130, actor)
            box(250, y, 295, actions)
            line(172, y+17, 250, y+17)
        paragraph(c, "Approval sequence", 42, 510, 500, 12, INDIGO)
        for x, label in ((42, "Admin"), (210, "Browser"), (378, "Service / DB")):
            box(x, 448, 150, label)
            c.setStrokeColor(MUTED)
            c.line(x+75, 448, x+75, 215)
        for y, x1, x2, label in ((410,117,285,"Approve"), (365,285,453,"Check interval"),
                                  (315,453,285,"Save or conflict"), (265,285,117,"Show result")):
            line(x1, y, x2, y)
            c.setFillColor(NAVY)
            c.setFont("Helvetica", 9)
            c.drawCentredString((x1+x2)/2, y+6, label)
    elif kind == "flow":
        paragraph(c, "Level 0  |  System context", 42, 730, 500, 12, INDIGO)
        for x, label in ((42, "Campus users"), (210, "IRMS"), (378, "Database")):
            box(x, 655, 150, label)
        line(192, 675, 210, 675)
        line(360, 675, 378, 675)
        paragraph(c, "Requests and decisions flow through IRMS. The database stores the resulting records.", 42, 630, 500)
        paragraph(c, "Level 1  |  Booking workflow", 42, 550, 500, 12, INDIGO)
        for y, label in ((465, "1. Receive request"), (385, "2. Validate policy"),
                         (305, "3. Review request"), (225, "4. Save and notify")):
            box(145, y, 305, label)
        for y in (465, 385, 305):
            line(297, y, 297, y-46)
        paragraph(c, "Booking records and notifications provide persistent outputs for the user and administrator.", 42, 175, 500)
    else:
        paragraph(c, "Each parent can have zero or more related records. Each child references one parent in the relationships shown.", 42, 730, 500)
        for i, (parent, child) in enumerate((("User", "Booking"), ("Resource", "Booking"),
            ("Campus location", "Resource"), ("User", "Notification"), ("Resource", "Maintenance"),
            ("Resource", "Allocation"), ("User", "Waitlist entry"), ("Resource", "Waitlist entry"),
            ("Bundle", "Bundle item"))):
            y = 650-i*56
            box(42, y, 180, parent)
            box(365, y, 180, child)
            line(222, y+17, 365, y+17)
            c.setFillColor(NAVY)
            c.setFont("Helvetica", 9)
            c.drawCentredString(293, y+23, "1 to 0..many")
    c.showPage()


SCREEN_PAGES = (
    ("Dashboard", "dashboard"), ("Resource inventory", "resources"),
    ("Booking calendar", "bookings"), ("Waitlist", "waitlist"),
    ("Campus map", "map"), ("Forecast", "forecast"), ("Reports", "reports"),
    ("OS Lab", "os-lab"), ("Student dashboard", "student-dashboard"),
    ("Mobile navigation", "mobile-navigation"), ("Dark mode", "dark-dashboard"),
    ("Sign-in page", "login"),
)

PBL_TABLES = (
    ("Existing system comparison", [
        ["Approach", "Strength", "Limitation"],
        ["Paper register", "Works offline", "Manual clash checks and reporting"],
        ["Spreadsheet", "Flexible shared records", "Concurrent edits need coordination"],
        ["Google Calendar", "Familiar event views", "Handover and maintenance need extra processes"],
        ["Commercial tool", "May offer integrated workflows", "Cost and fit depend on the product"],
        ["IRMS", "Booking, inventory and reporting together", "Requires local operation and maintenance"],
    ], [105, 175, 231], "Qualitative comparison. Verify local costs and workflows with the institution."),
    ("Functional test evidence", [
        ["ID", "Requirement", "Input", "Expected", "Actual", "Result"],
        ["CAL-01", "Campus date", "00:30 IST", "Local date", "Next campus date", "Pass"],
        ["CAL-02", "Open hours", "Sat 18:30", "Reject", "Rejected", "Pass"],
        ["CAL-03", "Open day", "Sun 09:00", "Reject", "Rejected", "Pass"],
        ["MET-01", "Counts", "2 open reports", "Both show 2", "Both show 2", "Pass"],
        ["SEED-01", "Seed activity", "Fresh database", "Varied records", "Seed test passed", "Pass"],
    ], [55, 80, 95, 92, 125, 64], "Local functional run: 36 selected tests passed, including study scoring checks. See docs/pbl_evidence.md for requirements and reproduction details."),
    ("Team and user study records", [
        ["Record", "Evidence to collect", "Status"],
        ["Team matrix", "Member, role, contribution and commit reference", "Pending"],
        ["Weekly log", "Week, goal, outcome, challenge and lesson", "Pending"],
        ["Interview", "Lab assistant or HOD, date, consent and findings", "Pending"],
        ["Task study", "15–20 participants, role, completion and elapsed time", "Pending"],
        ["SUS", "Ten responses per participant, score and sample mean", "Pending"],
    ], [100, 315, 96], "Use actual team and participant records. The study plan has not yet produced measured outcomes."),
)


def pbl_table_page(c, number, title, rows, widths, note):
    frame(c, number, "PBL evidence")
    y = heading(c, title)
    style = ParagraphStyle("cell", fontName="Helvetica", fontSize=9, leading=13, textColor=NAVY)
    cells = [[Paragraph(escape(value), style) for value in row] for row in rows]
    table = Table(cells, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PALE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), .5, colors.HexColor("#E2E8F0")),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    _, height = table.wrap(W-84, H)
    table.drawOn(c, 42, y-20-height)
    paragraph(c, note, 42, y-42-height, W-84, 10, MUTED)
    c.showPage()


def screenshot_page(c, number, title, name):
    frame(c, number, "Application screen")
    heading(c, title)
    image = ImageReader(str(ROOT / "docs/screenshots" / (name + ".png")))
    width, height = image.getSize()
    scale = min((W-84)/width, (H-175)/height)
    w, h = width*scale, height*scale
    c.drawImage(image, (W-w)/2, 78+(H-175-h)/2, w, h)
    paragraph(c, "Full-page browser capture from an isolated fictional campus dataset.", 42, 62, W-84, 9, MUTED, 11)
    c.showPage()


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(OUT), pagesize=A4)
    c.setTitle("IRMS Professional Project Guide")
    frame(c, 1, "Integrated Resource Management System")
    c.setFillColor(PALE)
    c.roundRect(42, 230, W-84, 420, 18, fill=1, stroke=0)
    c.setFillColor(INDIGO)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(65, 603, "COLLEGE PROJECT  /  FINAL PHASE")
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 38)
    c.drawString(65, 540, "IRMS")
    c.setFont("Helvetica-Bold", 22)
    c.drawString(65, 503, "Professional Project Guide")
    paragraph(c, "An illustrated explanation of campus resource management, booking coordination, planning, reporting and operating systems algorithms.", 65, 463, W-130, 13, MUTED, 20)
    paragraph(c, "Includes implementation notes, worked examples, verification results and a presentation walkthrough.", 65, 325, W-130, 11, NAVY, 16)
    c.showPage()
    frame(c, 2, "Contents")
    y = heading(c, "Contents")
    index = [(title, i) for i, (title, _) in enumerate(SECTIONS, 3)]
    first_diagram = len(SECTIONS) + 3
    index += [("Workflow diagrams", first_diagram), ("Core entity relationships", first_diagram+1),
              ("PBL use cases and sequence", first_diagram+2), ("PBL data flows", first_diagram+3),
              ("PBL entity cardinality", first_diagram+4)]
    index += [(title, first_diagram+5+i) for i, (title, *_) in enumerate(PBL_TABLES)]
    index += [(title, first_diagram+5+len(PBL_TABLES)+i) for i, (title, _) in enumerate(SCREEN_PAGES)]
    spacing = min(18, (y-55)/len(index))
    for title, number in index:
        c.setFont("Helvetica", 10)
        c.setFillColor(NAVY)
        c.drawString(44, y, title)
        c.setFillColor(INDIGO)
        c.drawRightString(W-44, y, str(number))
        y -= spacing
    c.showPage()
    for number, (title, blocks) in enumerate(SECTIONS, 3):
        frame(c, number, title)
        y = heading(c, title)
        for subtitle, text in blocks:
            c.setFillColor(INDIGO)
            c.setFont("Helvetica-Bold", 12)
            c.drawString(42, y-10, subtitle)
            y = paragraph(c, text, 42, y-20, W-84, 11.5, NAVY, 17)-23
        if y < 48:
            raise ValueError(f"Content overflow on page {number}")
        c.showPage()
    number = len(SECTIONS)+3
    diagram_page(c, number)
    entity_page(c, number+1)
    for offset, kind in enumerate(("cases", "flow", "entities"), 2):
        pbl_diagram_page(c, number+offset, kind)
    for i, (title, rows, widths, note) in enumerate(PBL_TABLES, number+5):
        pbl_table_page(c, i, title, rows, widths, note)
    for i, (title, name) in enumerate(SCREEN_PAGES, number+5+len(PBL_TABLES)):
        screenshot_page(c, i, title, name)
    c.save()
    print(OUT)


if __name__ == "__main__":
    main()
