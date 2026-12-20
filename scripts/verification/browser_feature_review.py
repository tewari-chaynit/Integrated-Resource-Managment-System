"""Review ordinary IRMS workflows in an isolated, disposable browser session."""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from urllib.parse import urljoin
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/verification/browser-feature-review"
SHOTS = OUT / "screenshots"


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory(prefix="irms-review-", dir=ROOT / "tmp", ignore_cleanup_errors=True) as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {**os.environ, "DATABASE_URL": "sqlite:///" + (Path(tmp) / "review.sqlite").as_posix(),
               "IRMS_DEMO_PORT": str(port), "NO_SHOW_ENABLED": "false",
               "CAMPUS_TIMEZONE": "Asia/Kolkata", "OPERATING_START": "08:00",
               "OPERATING_END": "18:00", "OPERATING_WEEKDAYS": "0,1,2,3,4,5"}
        server = subprocess.Popen([sys.executable, str(ROOT / "scripts/dev/demo_server.py")],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(150):
                try:
                    urllib.request.urlopen(base + "/health", timeout=1).close()
                    break
                except OSError:
                    if server.poll() is not None:
                        raise RuntimeError("Review server stopped")
                    time.sleep(.2)
            else:
                raise RuntimeError("Review server did not start")

            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                admin = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True)
                student = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True)
                faculty = browser.new_page(viewport={"width": 1440, "height": 900})
                for page, email in ((admin, "admin@irms.edu"), (student, "student@irms.edu"),
                                    (faculty, "faculty@irms.edu")):
                    page.set_default_timeout(6000)
                    page.on("dialog", lambda dialog: dialog.accept())
                    page.goto(base + "/login", wait_until="domcontentloaded")
                    page.get_by_label("Email").fill(email)
                    page.get_by_label("Password").fill("Password123!")
                    page.get_by_role("button", name="Sign in").click()
                    page.wait_for_url("**/dashboard")

                def review(name, page, action):
                    errors, bad = [], []
                    on_error = lambda error: errors.append(str(error))
                    on_response = lambda response: bad.append(f"{response.status} {response.url}") if response.status >= 400 else None
                    on_dialog = lambda dialog: errors.append("Browser alert: " + dialog.message) if dialog.type == "alert" else None
                    page.on("pageerror", on_error)
                    page.on("response", on_response)
                    page.on("dialog", on_dialog)
                    detail = ""
                    try:
                        outcome = action()
                        page.wait_for_timeout(500)
                        if errors or bad:
                            raise AssertionError("; ".join(errors + bad))
                        status = "PASS"
                        if isinstance(outcome, tuple):
                            status, detail = outcome
                    except Exception as exc:
                        status = "FAIL"
                        detail = str(exc).split("Call log:")[0].strip()[:700]
                        if errors or bad:
                            detail += " | " + "; ".join(errors + bad)[:500]
                    finally:
                        page.remove_listener("pageerror", on_error)
                        page.remove_listener("response", on_response)
                        page.remove_listener("dialog", on_dialog)
                    filename = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") + ".png"
                    try:
                        page.evaluate("window.scrollTo(0, 0)")
                        page.screenshot(path=str(SHOTS / filename), full_page=True, timeout=12000)
                    except Exception as exc:
                        detail += " Screenshot: " + str(exc)[:150]
                        status = "FAIL"
                    results.append({"feature": name, "result": status, "url": page.url.replace(base, ""),
                                    "screenshot": "screenshots/" + filename, "detail": detail})
                    print(status, name, detail if status == "FAIL" else "", flush=True)

                def nav(page, label):
                    page.locator("#main-nav").get_by_role("link", name=re.compile("^" + re.escape(label) + r"(,|$)")).click()
                    page.locator("main h1").wait_for()

                for label in ("Dashboard", "Notifications", "Resources", "Bookings", "Allocations",
                              "Maintenance", "Planning", "Reports", "Audit history", "Campus Team", "OS Lab"):
                    review("Admin " + label, admin, lambda label=label: nav(admin, label))

                for label in ("Dashboard", "Notifications", "Resources", "Bookings", "Allocations",
                              "Maintenance", "Planning"):
                    review("Student " + label, student, lambda label=label: nav(student, label))
                for label in ("Dashboard", "Resources", "Bookings", "Maintenance", "Planning"):
                    review("Faculty " + label, faculty, lambda label=label: nav(faculty, label))

                nav(admin, "Planning")
                tabs = admin.locator(".planning-tabs a").all_text_contents()
                for label in [t.strip() for t in tabs]:
                    def open_tab(label=label):
                        admin.locator(".planning-tabs").get_by_role("link", name=label, exact=True).click()
                        admin.locator(".planning-panel:visible").first.wait_for()
                    review("Planning " + label, admin, open_tab)

                def resource_views():
                    nav(admin, "Resources")
                    admin.get_by_role("link", name="Table", exact=True).click()
                    assert admin.locator(".resource-table").is_visible()
                    admin.get_by_role("link", name="Grid", exact=True).click()
                    admin.locator(".inventory-filters input[name=q]").fill("Engineering")
                    admin.get_by_role("button", name="Apply filters").click()
                    assert admin.get_by_role("link", name="Engineering Lab 1").is_visible()
                review("Resource filters and views", admin, resource_views)

                def saved_filters():
                    nav(admin, "Resources")
                    admin.locator(".inventory-filters input[name=q]").fill("Engineering")
                    admin.get_by_role("button", name="Apply filters").click()
                    admin.get_by_role("button", name="Save filters").click()
                    admin.get_by_role("link", name="Clear", exact=True).click()
                    admin.get_by_role("button", name="Load saved filters").click()
                    assert admin.locator(".inventory-filters input[name=q]").input_value() == "Engineering"
                review("Saved resource filters", admin, saved_filters)

                def resource_detail():
                    nav(admin, "Resources")
                    admin.get_by_role("link", name="Engineering Lab 1").click()
                    assert admin.get_by_role("heading", name="Booking timeline").is_visible()
                review("Resource detail", admin, resource_detail)

                def resource_manage():
                    nav(admin, "Resources")
                    admin.get_by_role("article").filter(has_text="Engineering Lab 1").get_by_role("link", name="Manage").click()
                    assert admin.locator("form").first.is_visible()
                review("Resource management page", admin, resource_manage)

                def add_resource():
                    nav(admin, "Resources")
                    admin.locator(".add-resource summary").click()
                    form = admin.locator(".add-resource form")
                    form.locator("[name=name]").fill("Browser Review Station")
                    form.locator("[name=resource_type]").fill("Equipment")
                    form.locator("[name=location_id]").select_option(index=1)
                    form.locator("[name=capacity]").fill("2")
                    form.get_by_role("button", name="Add resource").click()
                    admin.get_by_role("link", name="Browser Review Station").wait_for()
                review("Create resource", admin, add_resource)

                def edit_resource():
                    card = admin.locator(".resource-card").filter(has_text="Browser Review Station")
                    card.get_by_role("link", name="Manage").click()
                    admin.locator("form [name=capacity]").fill("3")
                    admin.get_by_role("button", name="Save changes").click()
                    admin.get_by_role("link", name="Browser Review Station").wait_for()
                review("Save resource changes", admin, edit_resource)

                def calendar_view():
                    nav(admin, "Bookings")
                    admin.get_by_role("link", name="Calendar", exact=True).click()
                    admin.get_by_role("link", name="Next month").click()
                    admin.get_by_role("link", name="Today", exact=True).click()
                    admin.locator(".day-link").first.click()
                    assert admin.locator(".day-details").is_visible()
                review("Booking calendar navigation", admin, calendar_view)

                def global_search():
                    admin.locator("#global-query").fill("Engineering")
                    admin.locator(".global-search button").click()
                    assert admin.get_by_role("heading", name="Search results").is_visible()
                review("Global search", admin, global_search)

                def profile():
                    admin.locator(".user-menu summary").click()
                    admin.get_by_role("link", name="Profile", exact=True).click()
                    assert admin.get_by_role("heading", name="My profile").is_visible()
                review("Profile page", admin, profile)

                def dark_mode():
                    admin.locator(".user-menu summary").click()
                    admin.get_by_role("button", name="Dark mode").click()
                    admin.locator(".user-menu summary").click()
                    assert admin.locator("html").get_attribute("data-theme") == "dark"
                review("Dark mode", admin, dark_mode)
                def light_mode():
                    admin.locator(".user-menu summary").click()
                    admin.get_by_role("button", name="Dark mode").click()
                    admin.locator(".user-menu summary").click()
                light_mode()

                def palette():
                    admin.keyboard.press("Control+k")
                    dialog = admin.get_by_role("dialog")
                    dialog.get_by_placeholder("Find a page or search campus").fill("Planning")
                    dialog.get_by_role("link", name="Planning", exact=True).click()
                    admin.locator(".planning-tabs").wait_for()
                review("Command palette", admin, palette)

                def map_pin():
                    admin.locator(".planning-tabs").get_by_role("link", name="Campus Map").click()
                    admin.locator("#campus-map button").first.click()
                    assert admin.locator("#map-detail").inner_text().strip()
                review("Campus map pin details", admin, map_pin)

                def map_location():
                    admin.locator('form[data-endpoint="/api/advanced/map"] [name=name]').fill("Review Annex")
                    admin.locator('form[data-endpoint="/api/advanced/map"] [name=x]').fill("15")
                    admin.locator('form[data-endpoint="/api/advanced/map"] [name=y]').fill("20")
                    admin.get_by_role("button", name="Save location").click()
                    admin.locator(".map-feedback").filter(has_text="Location saved successfully.").wait_for()
                    pin = admin.locator("#campus-map").get_by_role("button", name="Review Annex")
                    pin.wait_for()
                    assert pin.get_attribute("aria-pressed") == "true"
                    admin.reload(wait_until="domcontentloaded")
                    pin.wait_for()
                review("Add campus location", admin, map_location)

                def move_pin():
                    pin = admin.locator("#campus-map").get_by_role("button", name="Review Annex")
                    before = pin.get_attribute("style")
                    target = admin.locator("#campus-map")
                    pin.drag_to(target, target_position={"x": 450, "y": 250})
                    admin.wait_for_timeout(700)
                    pin = admin.locator("#campus-map").get_by_role("button", name="Review Annex")
                    pin.wait_for()
                    assert pin.get_attribute("style") != before
                review("Move campus map pin", admin, move_pin)

                def upload_map():
                    form = admin.locator('form[enctype="multipart/form-data"]')
                    form.locator("input[type=file]").set_input_files(str(ROOT / "app/static/campus-schematic.png"))
                    with admin.expect_navigation(wait_until="domcontentloaded"):
                        form.get_by_role("button", name="Upload map").click()
                    admin.locator("#campus-map").wait_for()
                review("Upload campus map image", admin, upload_map)

                def qr_label():
                    admin.locator(".planning-tabs").get_by_role("link", name="QR Labels").click()
                    label = admin.get_by_role("link", name="Printable QR label").first
                    href = urljoin(base, label.get_attribute("href"))
                    response = admin.goto(href, wait_until="domcontentloaded")
                    assert response.ok and "svg" in response.headers.get("content-type", "")
                review("Printable QR label", admin, qr_label)

                def checkin_page():
                    admin.goto(base + "/advanced?tab=labels", wait_until="domcontentloaded")
                    admin.get_by_role("link", name="Engineering Lab 1", exact=True).click()
                    admin.get_by_role("heading", name="Resource check-in").wait_for()
                review("Resource check-in page", admin, checkin_page)

                def scan_page():
                    admin.goto(base + "/scan", wait_until="domcontentloaded")
                    assert admin.get_by_role("heading", name="Open a resource label").is_visible()
                review("QR scanner page", admin, scan_page)

                def api_reference():
                    response = admin.goto(base + "/docs", wait_until="domcontentloaded")
                    assert response and response.ok
                    admin.locator("body").wait_for()
                review("API reference page", admin, api_reference)

                def waitlist_load():
                    nav(admin, "Planning")
                    admin.locator(".planning-tabs").get_by_role("link", name="Waitlist").click()
                    admin.get_by_role("button", name="Refresh").click()
                    admin.locator("#waitlist-result .recommendation-row").first.wait_for()
                review("Waitlist refresh", admin, waitlist_load)

                def bundles_load():
                    admin.locator(".planning-tabs").get_by_role("link", name="Bundles").click()
                    admin.get_by_role("button", name="Show bundles").click()
                    assert admin.locator("#bundle-list").count() == 1
                review("Bundle list", admin, bundles_load)

                def forecast_refresh():
                    admin.locator(".planning-tabs").get_by_role("link", name="Forecast").click()
                    admin.get_by_role("button", name="Refresh").click()
                    admin.get_by_text("Peak hours (UTC):", exact=False).wait_for()
                review("Forecast refresh", admin, forecast_refresh)

                def os_cpu():
                    nav(admin, "OS Lab")
                    admin.get_by_role("button", name="Simulate").click()
                    admin.get_by_role("heading", name="Gantt chart").wait_for()
                review("OS CPU simulation", admin, os_cpu)
                def banker():
                    admin.get_by_role("button", name="Calculate safety").click()
                    assert admin.get_by_role("heading", name=re.compile("Safe state|Unsafe state")).is_visible()
                review("Banker calculator", admin, banker)

                def banker_request():
                    admin.get_by_role("button", name="Evaluate request").click()
                    admin.get_by_text(re.compile(r"Request (granted|denied)")).wait_for()
                review("Banker resource request", admin, banker_request)

                def report_filter():
                    nav(admin, "Reports")
                    admin.get_by_role("button", name="Apply range").click()
                    assert admin.get_by_role("heading", name="Resource utilization").is_visible()
                    for label in ("Export PDF", "Export CSV"):
                        link = admin.get_by_role("link", name=label)
                        response = admin.request.get(urljoin(base, link.get_attribute("href")))
                        assert response.ok and len(response.body()) > 0, label
                review("Reports filters and exports", admin, report_filter)

                def audit_filter():
                    nav(admin, "Audit history")
                    admin.get_by_role("button", name="Filter").click()
                    assert admin.get_by_role("heading", name="Recent events").is_visible()
                review("Audit filters", admin, audit_filter)

                def notification_read():
                    nav(admin, "Notifications")
                    admin.get_by_role("button", name="Mark read").first.click()
                    assert admin.locator(".notification-item").first.is_visible()
                review("Mark notification read", admin, notification_read)

                # Exercise a new booking on a future campus operating day.
                day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=10)
                while day.weekday() == 6:
                    day += timedelta(days=1)
                def booking_request():
                    nav(student, "Resources")
                    student.get_by_role("article").filter(has_text="Engineering Lab 1").get_by_role("link", name="Book").click()
                    student.get_by_label("Date", exact=True).fill(day.isoformat())
                    student.get_by_label("Start time", exact=False).fill("09:00")
                    student.get_by_label("End time", exact=False).fill("10:00")
                    student.get_by_role("button", name="Submit request").click()
                    student.get_by_text("Booking request submitted", exact=False).first.wait_for()
                review("Student submit booking", student, booking_request)

                def approve_request():
                    nav(admin, "Bookings")
                    row = admin.locator("tbody tr").filter(has_text="Engineering Lab 1").filter(has_text="Aarav Kumar").filter(has_text="pending").first
                    row.locator("summary").click()
                    row.get_by_role("button", name="Approve").click()
                    admin.get_by_text("Booking approved.", exact=False).wait_for()
                review("Admin approve booking", admin, approve_request)

                def join_waitlist():
                    nav(student, "Planning")
                    student.locator(".planning-tabs").get_by_role("link", name="Waitlist").click()
                    form = student.locator("[data-waitlist-form]")
                    form.locator("[name=resource_id]").select_option(label="Engineering Lab 1 · Block A, Floor 2")
                    form.locator("[name=booking_date]").fill(day.isoformat())
                    form.locator("[name=start_time]").fill("09:00")
                    form.locator("[name=end_time]").fill("10:00")
                    form.get_by_role("button", name="Join waitlist").click()
                    student.get_by_text("Added to the waitlist", exact=False).wait_for()
                review("Student join waitlist", student, join_waitlist)

                def promote_waitlist():
                    nav(admin, "Bookings")
                    row = admin.locator("tbody tr").filter(has_text="Engineering Lab 1").filter(
                        has_text="Aarav Kumar").filter(has_text=day.strftime("%d %b %Y")).filter(has_text="approved").first
                    row.locator("summary").click()
                    row.get_by_role("button", name="Cancel booking").click()
                    admin.get_by_text("Booking cancelled.", exact=False).wait_for()
                    nav(student, "Planning")
                    student.locator(".planning-tabs").get_by_role("link", name="Waitlist").click()
                    student.locator("#waitlist-result").get_by_text("promoted", exact=False).first.wait_for()
                review("Cancel and promote waitlist", student, promote_waitlist)

                def withdraw_waitlist():
                    nav(student, "Planning")
                    student.locator(".planning-tabs").get_by_role("link", name="Waitlist").click()
                    form = student.locator("[data-waitlist-form]")
                    form.locator("[name=resource_id]").select_option(label="Engineering Lab 1 · Block A, Floor 2")
                    form.locator("[name=booking_date]").fill(day.isoformat())
                    form.locator("[name=start_time]").fill("09:00")
                    form.locator("[name=end_time]").fill("10:00")
                    form.get_by_role("button", name="Join waitlist").click()
                    row = student.locator("#waitlist-result .recommendation-row").filter(has_text="waiting").first
                    row.wait_for()
                    row.get_by_role("button", name="Withdraw").click()
                    student.locator("#waitlist-result").get_by_text("withdrawn", exact=False).first.wait_for()
                review("Withdraw waitlist entry", student, withdraw_waitlist)

                def calendar_export():
                    nav(student, "Bookings")
                    row = student.locator("tbody tr").filter(has_text="Engineering Lab 1").filter(
                        has_text=day.strftime("%d %b %Y")).filter(has_text="approved").first
                    row.locator("summary").click()
                    with student.expect_download() as download:
                        row.get_by_role("link", name="Export calendar").click()
                    assert download.value.suggested_filename.endswith(".ics")
                review("Booking calendar export", student, calendar_export)

                def recurring_booking():
                    nav(student, "Bookings")
                    form = student.locator(".booking-form")
                    form.locator("[name=resource_id]").select_option(label="Seminar Hall · Main Building, Floor 1")
                    form.locator("[name=booking_date]").fill((day + timedelta(days=28)).isoformat())
                    form.locator("[name=start_time]").fill("15:00")
                    form.locator("[name=end_time]").fill("16:00")
                    form.locator("[name=repeat_weeks]").select_option("2")
                    form.get_by_role("button", name="Submit request").click()
                    student.get_by_text("2 recurring requests submitted.", exact=False).wait_for()
                    assert student.locator("tbody tr").filter(has_text="Seminar Hall").count() >= 2
                review("Recurring booking request", student, recurring_booking)

                def bulk_reject():
                    nav(admin, "Bookings")
                    for offset in (28, 35):
                        row = admin.locator("tbody tr").filter(has_text="Seminar Hall").filter(
                            has_text=(day + timedelta(days=offset)).strftime("%d %b %Y")).filter(has_text="pending").first
                        row.get_by_role("checkbox").check()
                    admin.get_by_role("button", name="Reject selected").click()
                    admin.get_by_text("Processed 2 requests.", exact=False).wait_for()
                review("Bulk reject bookings", admin, bulk_reject)

                def availability_request():
                    nav(student, "Planning")
                    student.locator(".planning-tabs").get_by_role("link", name="Availability").click()
                    form = student.locator('[data-endpoint="/api/advanced/recommendations"]')
                    form.locator("[name=resource_id]").select_option(label="Engineering Lab 1")
                    form.locator("[name=booking_date]").fill((day + timedelta(days=7)).isoformat())
                    form.locator("[name=start_time]").fill("11:00")
                    form.locator("[name=end_time]").fill("12:00")
                    form.get_by_role("button", name="Find alternatives").click()
                    student.get_by_role("button", name="Request slot").first.wait_for()
                    student.get_by_role("button", name="Request slot").first.click()
                    student.get_by_text("submitted.", exact=False).wait_for()
                review("Student request suggested slot", student, availability_request)

                def maintenance_report():
                    nav(student, "Maintenance")
                    student.locator(".maintenance-form select[name=resource_id]").select_option(label="Engineering Lab 1 · Block A, Floor 2")
                    student.get_by_label("What needs attention?").fill("Browser review: projector cable needs inspection.")
                    student.get_by_role("button", name="Report issue").click()
                    assert student.get_by_text("Browser review: projector cable needs inspection.").is_visible()
                review("Student report maintenance", student, maintenance_report)

                def update_maintenance():
                    nav(admin, "Maintenance")
                    row = admin.locator("tbody tr").filter(has_text="Browser review: projector cable").first
                    row.locator("select[name=status]").select_option("in_progress")
                    row.get_by_role("button", name="Save").click()
                    admin.get_by_text("in progress", exact=True).first.wait_for()
                review("Update maintenance status", admin, update_maintenance)

                def allocation():
                    nav(admin, "Allocations")
                    form = admin.locator(".form-card form").first
                    form.locator("[name=resource_id]").select_option(label="Browser Review Station · Block A, Floor 2")
                    form.locator("[name=user_id]").select_option(label="Aarav Kumar · Student")
                    form.locator("[name=expected_return_at]").fill(day.isoformat() + "T16:00")
                    form.get_by_role("button", name="Allocate resource").click()
                    row = admin.locator("tbody tr").filter(has_text="Browser Review Station").first
                    row.wait_for()
                    row.get_by_role("button", name="Record").click()
                    admin.locator("tbody tr").filter(has_text="Browser Review Station").get_by_text("returned", exact=True).wait_for()
                review("Allocate and return resource", admin, allocation)

                def bundle_request():
                    nav(admin, "Planning")
                    admin.locator(".planning-tabs").get_by_role("link", name="Bundles").click()
                    form = admin.locator('[data-endpoint="/api/advanced/bundles"]')
                    select = form.locator("[name=resource_ids]")
                    ids = select.locator("option").evaluate_all(
                        "(options) => options.filter(o => ['Computer Lab 2','Seminar Hall'].includes(o.textContent.trim())).map(o => o.value)")
                    assert len(ids) == 2
                    select.select_option(value=ids)
                    form.locator("[name=booking_date]").fill((day + timedelta(days=14)).isoformat())
                    form.locator("[name=start_time]").fill("13:00")
                    form.locator("[name=end_time]").fill("14:00")
                    form.get_by_role("button", name="Request bundle").click()
                    row = admin.locator("#bundle-list p").filter(has_text="pending").first
                    row.wait_for()
                    row.get_by_role("button", name="approve", exact=True).click()
                    admin.locator("#bundle-list p").filter(has_text="approved").first.wait_for()
                review("Request and approve bundle", admin, bundle_request)

                def timetable():
                    nav(admin, "Planning")
                    admin.locator(".planning-tabs").get_by_role("link", name="Timetable").click()
                    admin.get_by_label("Plan name").fill("Browser review timetable")
                    admin.get_by_label("Cohort").fill("Review cohort")
                    admin.locator("[data-slot-rows] [data-field=booking_date]").fill((day + timedelta(days=21)).isoformat())
                    admin.get_by_role("button", name="Generate plan").click()
                    admin.get_by_role("button", name="Publish plan").wait_for()
                    admin.get_by_role("button", name="Publish plan").click()
                    admin.get_by_text("published.", exact=False).wait_for()
                review("Generate and publish timetable", admin, timetable)

                def retire_resource():
                    nav(admin, "Resources")
                    admin.locator(".resource-card").filter(has_text="Browser Review Station").get_by_role("link", name="Manage").click()
                    admin.get_by_role("button", name="Retire resource").click()
                    admin.get_by_text("retired", exact=False).first.wait_for()
                review("Retire resource", admin, retire_resource)

                def mobile_navigation():
                    student.set_viewport_size({"width": 390, "height": 844})
                    student.goto(base + "/dashboard", wait_until="domcontentloaded")
                    student.get_by_role("button", name="Expand navigation").click()
                    student.locator("#main-nav").get_by_role("link", name=re.compile("^Bookings")).click()
                    assert student.get_by_role("heading", name="Bookings").is_visible()
                review("Mobile navigation", student, mobile_navigation)
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)

    (OUT / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    lines = ["# IRMS browser feature review", "",
             "Ordinary UI workflows in Chromium using a disposable seeded database. The existing database was unchanged.",
             "Sign-in was used to enter the application. Authentication and password recovery were not tested.", "",
             "| Feature | Result | Screenshot | Notes |", "|---|---|---|---|"]
    for row in results:
        note = row["detail"].replace("|", "/").replace("\n", " ")
        lines.append(f'| {row["feature"]} | {row["result"]} | [Screenshot]({row["screenshot"]}) | {note} |')
    lines += ["", f'Passed {sum(r["result"] == "PASS" for r in results)} of {len(results)} checks.',
              "A pass covers the action described by each check. Device camera hardware and external mail delivery were not exercised."]
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(OUT / "report.md")


if __name__ == "__main__":
    main()
