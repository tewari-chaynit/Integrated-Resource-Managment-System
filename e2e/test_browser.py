def test_reports_and_exports(page):
    page.get_by_role("link", name="Reports", exact=True).click()
    assert page.get_by_role("heading", name="Resource utilization").is_visible()
    assert page.get_by_role("link", name="Export PDF").is_visible()
    page.locator("#main-content").get_by_role("link", name="Audit history").click()
    assert page.get_by_role("heading", name="Audit history").is_visible()


def test_planning_and_command_palette(page):
    page.get_by_role("button", name="Command palette").click()
    page.get_by_placeholder("Find a page or search campus").fill("Planning")
    page.get_by_role("dialog").get_by_role("link", name="Planning", exact=True).click()
    page.get_by_role("link", name="Forecast").click()
    assert page.get_by_role("heading", name="Demand forecast and maintenance").is_visible()


def test_cpu_simulation(page):
    page.get_by_role("link", name="OS Lab").click()
    page.get_by_role("button", name="Simulate").click()
    assert page.get_by_role("heading", name="Gantt chart").is_visible()


def test_mobile_navigation(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    toggle = page.get_by_role("button", name="Expand navigation")
    assert toggle.get_attribute("aria-expanded") == "false"
    toggle.click()
    assert page.locator("#main-sidebar").get_by_role("button", name="Close navigation").is_visible()
    page.locator("#main-nav").get_by_role("link", name="Bookings").click()
    page.wait_for_url("**/bookings")
    assert page.get_by_role("heading", name="Bookings").is_visible()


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
