from playwright.sync_api import expect

def test_reports_and_exports(page):
    page.get_by_role("link", name="Reports", exact=True).click()
    expect(page.get_by_role("heading", name="Resource utilization")).to_be_visible()
    expect(page.get_by_role("link", name="Export PDF")).to_be_visible()
    page.locator("#main-content").get_by_role("link", name="Audit history").click()
    expect(page.get_by_role("heading", name="Audit history")).to_be_visible()


def test_planning_and_command_palette(page):
    page.get_by_role("button", name="Command palette").click()
    page.get_by_placeholder("Find a page or search campus").fill("Planning")
    page.get_by_role("dialog").get_by_role("link", name="Planning", exact=True).click()
    page.get_by_role("link", name="Forecast").click()
    expect(page.get_by_role("heading", name="Demand forecast and maintenance")).to_be_visible()


def test_cpu_simulation(page):
    page.get_by_role("link", name="OS Lab").click()
    page.get_by_role("button", name="Simulate").click()
    expect(page.get_by_role("heading", name="Gantt chart")).to_be_visible()


def test_mobile_navigation(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    toggle = page.get_by_role("button", name="Expand navigation")
    assert toggle.get_attribute("aria-expanded") == "false"
    toggle.click()
    expect(page.locator("#main-sidebar").get_by_role("button", name="Close navigation")).to_be_visible()
    page.locator("#main-nav").get_by_role("link", name="Bookings").click()
    page.wait_for_url("**/bookings")
    expect(page.get_by_role("heading", name="Bookings")).to_be_visible()


def test_navigation_pages_have_no_browser_errors(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    links = page.locator("#main-nav a").evaluate_all("(links) => links.map(a => a.href)")
    for url in links:
        response = page.goto(url)
        assert response and response.ok, url
        if "/advanced" in url:
            tabs = page.locator(".planning-tabs a").evaluate_all("(links) => links.map(a => a.href)")
            for tab in tabs:
                response = page.goto(tab)
                assert response and response.ok, tab
    assert not errors, errors


def test_timetable_form_with_optional_constraints(page):
    from datetime import date, timedelta
    page.goto(page.url.split("/dashboard")[0] + "/advanced?tab=timetable")
    day = (date.today() + timedelta(days=4)).isoformat()
    page.get_by_label("Plan name").fill("Campus timetable")
    page.get_by_label("Cohort").fill("Year 1")
    page.get_by_label("Faculty (optional)").fill("Faculty A")
    page.locator("[data-slot-rows] input[data-field=booking_date]").fill(day)
    page.get_by_role("button", name="Add break").click()
    page.locator("[data-break-rows] input[data-field=booking_date]").fill(day)
    page.locator("[data-break-rows] input[data-field=start_time]").fill("12:00")
    page.locator("[data-break-rows] input[data-field=end_time]").fill("13:00")
    page.get_by_role("button", name="Add availability window").click()
    page.locator("[data-faculty-rows] input[data-field=faculty]").fill("Faculty A")
    page.locator("[data-faculty-rows] input[data-field=booking_date]").fill(day)
    with page.expect_response("**/api/advanced/timetables") as response:
        page.get_by_role("button", name="Generate plan").click()
    assert response.value.status == 201
    assert len(response.value.json()["entries"]["scheduled"]) == 1


def test_campus_map_saves_and_updates_without_reload(page):
    page.goto(page.url.split("/dashboard")[0] + "/advanced?tab=map")
    page.get_by_label("Location name").fill("Map test annex")
    page.get_by_label("X (%)", exact=True).fill("15")
    page.get_by_label("Y (%)", exact=True).fill("20")
    page.get_by_role("button", name="Save location").click()
    page.get_by_role("status").filter(has_text="Location saved successfully.").wait_for()
    pin = page.locator("#campus-map").get_by_role("button", name="Map test annex")
    pin.wait_for()
    assert pin.get_attribute("aria-pressed") == "true"
    assert "No linked resources" in page.locator("#map-detail").inner_text()
    assert "locations" not in page.locator(".map-feedback").inner_text()
    import os
    from pathlib import Path
    if os.environ.get("IRMS_MAP_SCREENSHOT"):
        screenshot = Path(os.environ["IRMS_MAP_SCREENSHOT"])
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot), full_page=True)
    page.get_by_label("X (%)", exact=True).fill("35")
    page.get_by_role("button", name="Save location").click()
    page.wait_for_function("""() => document.querySelector('#campus-map button[aria-pressed=true]')?.style.left === '35%'""")
    assert pin.count() == 1
    page.reload()
    pin.wait_for()
    assert "left: 35%" in pin.get_attribute("style")


def test_forecast_comparison_and_report_visuals(page):
    root = page.url.split("/dashboard")[0]
    page.goto(root + "/advanced?tab=forecast")
    comparison = page.get_by_text("Compare actual and predicted hours").first
    comparison.click()
    expect(page.get_by_role("columnheader", name="Predicted").first).to_be_visible()
    page.get_by_role("button", name="Refresh").last.click()
    page.get_by_text("Compare actual and predicted hours").first.wait_for()
    page.goto(root + "/reports")
    expect(page.get_by_role("heading", name="Operational metrics")).to_be_visible()
    expect(page.locator("meter").first).to_be_visible()


def test_student_can_request_suggested_slot(page, demo_url):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    page = page.context.browser.new_page()
    page.goto(demo_url + "/login")
    page.get_by_label("Email").fill("student@irms.edu")
    page.get_by_label("Password").fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url("**/dashboard")
    page.goto(demo_url + "/advanced?tab=availability")
    form = page.locator('form[data-endpoint="/api/advanced/recommendations"]')
    day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=14)
    if day.weekday() == 6:
        day += timedelta(days=1)
    form.get_by_label("Resource").select_option(index=0)
    form.get_by_label("Date").fill(day.isoformat())
    form.get_by_label("Start", exact=False).fill("10:00")
    form.get_by_label("End", exact=False).fill("11:00")
    form.get_by_role("button", name="Find alternatives").click()
    page.get_by_role("button", name="Request slot").first.click()
    page.get_by_role("link", name="View bookings").wait_for()
    assert "pending" in page.locator(".planning-result:visible").first.inner_text().lower()


def test_mobile_pages_fit_viewport(page):
    urls = page.locator("#main-nav a").evaluate_all("links => links.map(link => link.href)")
    page.goto(page.url.split("/dashboard")[0] + "/advanced")
    urls += page.locator(".planning-tabs a").evaluate_all("links => links.map(link => link.href)")
    page.set_viewport_size({"width": 390, "height": 844})
    for url in urls:
        page.goto(url)
        width = page.evaluate("""() => ({page: document.documentElement.scrollWidth, viewport: innerWidth})""")
        assert width["page"] <= width["viewport"], (url, width)


def test_mobile_search_and_map_navigation(page):
    root = page.url.split("/dashboard")[0]
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("button", name="Open search").click()
    expect(page.locator("#global-query")).to_be_visible()
    page.locator("#global-query").fill("Lab")
    page.locator("#global-query").press("Enter")
    page.wait_for_url("**/search?q=Lab")
    page.goto(root + "/advanced?tab=map")
    location = page.locator("#map-locations button").first
    location.wait_for()
    location.click()
    assert location.get_attribute("aria-pressed") == "true"
    assert page.locator("#map-detail").inner_text()
