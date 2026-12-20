# Browser review findings

The review ran against a disposable local database in Chromium. The existing
project database was unchanged.

The feature review recorded 72 passes, one partial result and one failure
across 74 checks. The existing browser test suite also passed 7 of 7 tests.
See [browser test results](e2e-results.xml).

## 1. Student suggested-slot request — failed

1. Open Planning → Availability as a student.
2. Select a resource and a future operating-hours interval.
3. Choose Find alternatives.
4. Click Request slot on a suggestion.

The browser displayed `Cannot read properties of undefined (reading 'value')`.
The request did not complete through that button. The student form has no
priority selector, while the suggestion action attempts to read its value.

[Screenshot of the suggested-slot page](screenshots/student-request-suggested-slot.png)

## 2. New campus location — partial

1. Open Planning → Campus Map as an administrator.
2. Enter a new location name and coordinates.
3. Select Save location.

The location was saved. The map did not display the new pin immediately.
Reloading the page showed the pin. The form also displayed the raw response.

[Before refresh](screenshots/add-campus-location-before-refresh.png) ·
[After refresh](screenshots/add-campus-location.png)

## Scope

The review covers page navigation and the specific interactions listed in
[the report](report.md). Physical camera scanning, external email delivery,
scheduled execution over time, authentication and password recovery were not
tested. QR label display and the scanner page were opened.
