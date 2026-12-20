# IRMS browser feature review

Ordinary UI workflows in Chromium using a disposable seeded database. The existing database was unchanged.
Sign-in was used to enter the application. Authentication and password recovery were not tested.

| Feature | Result | Screenshot | Notes |
|---|---|---|---|
| Admin Dashboard | PASS | [Screenshot](screenshots/admin-dashboard.png) |  |
| Admin Notifications | PASS | [Screenshot](screenshots/admin-notifications.png) |  |
| Admin Resources | PASS | [Screenshot](screenshots/admin-resources.png) |  |
| Admin Bookings | PASS | [Screenshot](screenshots/admin-bookings.png) |  |
| Admin Allocations | PASS | [Screenshot](screenshots/admin-allocations.png) |  |
| Admin Maintenance | PASS | [Screenshot](screenshots/admin-maintenance.png) |  |
| Admin Planning | PASS | [Screenshot](screenshots/admin-planning.png) |  |
| Admin Reports | PASS | [Screenshot](screenshots/admin-reports.png) |  |
| Admin Audit history | PASS | [Screenshot](screenshots/admin-audit-history.png) |  |
| Admin Campus Team | PASS | [Screenshot](screenshots/admin-campus-team.png) |  |
| Admin OS Lab | PASS | [Screenshot](screenshots/admin-os-lab.png) |  |
| Student Dashboard | PASS | [Screenshot](screenshots/student-dashboard.png) |  |
| Student Notifications | PASS | [Screenshot](screenshots/student-notifications.png) |  |
| Student Resources | PASS | [Screenshot](screenshots/student-resources.png) |  |
| Student Bookings | PASS | [Screenshot](screenshots/student-bookings.png) |  |
| Student Allocations | PASS | [Screenshot](screenshots/student-allocations.png) |  |
| Student Maintenance | PASS | [Screenshot](screenshots/student-maintenance.png) |  |
| Student Planning | PASS | [Screenshot](screenshots/student-planning.png) |  |
| Faculty Dashboard | PASS | [Screenshot](screenshots/faculty-dashboard.png) |  |
| Faculty Resources | PASS | [Screenshot](screenshots/faculty-resources.png) |  |
| Faculty Bookings | PASS | [Screenshot](screenshots/faculty-bookings.png) |  |
| Faculty Maintenance | PASS | [Screenshot](screenshots/faculty-maintenance.png) |  |
| Faculty Planning | PASS | [Screenshot](screenshots/faculty-planning.png) |  |
| Planning Availability | PASS | [Screenshot](screenshots/planning-availability.png) |  |
| Planning Waitlist | PASS | [Screenshot](screenshots/planning-waitlist.png) |  |
| Planning Bundles | PASS | [Screenshot](screenshots/planning-bundles.png) |  |
| Planning Campus Map | PASS | [Screenshot](screenshots/planning-campus-map.png) |  |
| Planning QR Labels | PASS | [Screenshot](screenshots/planning-qr-labels.png) |  |
| Planning Forecast | PASS | [Screenshot](screenshots/planning-forecast.png) |  |
| Planning Timetable | PASS | [Screenshot](screenshots/planning-timetable.png) |  |
| Resource filters and views | PASS | [Screenshot](screenshots/resource-filters-and-views.png) |  |
| Saved resource filters | PASS | [Screenshot](screenshots/saved-resource-filters.png) |  |
| Resource detail | PASS | [Screenshot](screenshots/resource-detail.png) |  |
| Resource management page | PASS | [Screenshot](screenshots/resource-management-page.png) |  |
| Create resource | PASS | [Screenshot](screenshots/create-resource.png) |  |
| Save resource changes | PASS | [Screenshot](screenshots/save-resource-changes.png) |  |
| Booking calendar navigation | PASS | [Screenshot](screenshots/booking-calendar-navigation.png) |  |
| Global search | PASS | [Screenshot](screenshots/global-search.png) |  |
| Profile page | PASS | [Screenshot](screenshots/profile-page.png) |  |
| Dark mode | PASS | [Screenshot](screenshots/dark-mode.png) |  |
| Command palette | PASS | [Screenshot](screenshots/command-palette.png) |  |
| Campus map pin details | PASS | [Screenshot](screenshots/campus-map-pin-details.png) |  |
| Add campus location | PARTIAL | [Screenshot](screenshots/add-campus-location.png) | Location saved and appeared after reload. The map did not refresh immediately. See [before refresh](screenshots/add-campus-location-before-refresh.png). |
| Move campus map pin | PASS | [Screenshot](screenshots/move-campus-map-pin.png) |  |
| Upload campus map image | PASS | [Screenshot](screenshots/upload-campus-map-image.png) |  |
| Printable QR label | PASS | [Screenshot](screenshots/printable-qr-label.png) |  |
| Resource check-in page | PASS | [Screenshot](screenshots/resource-check-in-page.png) |  |
| QR scanner page | PASS | [Screenshot](screenshots/qr-scanner-page.png) |  |
| API reference page | PASS | [Screenshot](screenshots/api-reference-page.png) |  |
| Waitlist refresh | PASS | [Screenshot](screenshots/waitlist-refresh.png) |  |
| Bundle list | PASS | [Screenshot](screenshots/bundle-list.png) |  |
| Forecast refresh | PASS | [Screenshot](screenshots/forecast-refresh.png) |  |
| OS CPU simulation | PASS | [Screenshot](screenshots/os-cpu-simulation.png) |  |
| Banker calculator | PASS | [Screenshot](screenshots/banker-calculator.png) |  |
| Banker resource request | PASS | [Screenshot](screenshots/banker-resource-request.png) |  |
| Reports filters and exports | PASS | [Screenshot](screenshots/reports-filters-and-exports.png) |  |
| Audit filters | PASS | [Screenshot](screenshots/audit-filters.png) |  |
| Mark notification read | PASS | [Screenshot](screenshots/mark-notification-read.png) |  |
| Student submit booking | PASS | [Screenshot](screenshots/student-submit-booking.png) |  |
| Admin approve booking | PASS | [Screenshot](screenshots/admin-approve-booking.png) |  |
| Student join waitlist | PASS | [Screenshot](screenshots/student-join-waitlist.png) |  |
| Cancel and promote waitlist | PASS | [Screenshot](screenshots/cancel-and-promote-waitlist.png) |  |
| Withdraw waitlist entry | PASS | [Screenshot](screenshots/withdraw-waitlist-entry.png) |  |
| Booking calendar export | PASS | [Screenshot](screenshots/booking-calendar-export.png) |  |
| Recurring booking request | PASS | [Screenshot](screenshots/recurring-booking-request.png) |  |
| Bulk reject bookings | PASS | [Screenshot](screenshots/bulk-reject-bookings.png) |  |
| Student request suggested slot | FAIL | [Screenshot](screenshots/student-request-suggested-slot.png) | Locator.wait_for: Timeout 6000ms exceeded. / Browser alert: Cannot read properties of undefined (reading 'value') |
| Student report maintenance | PASS | [Screenshot](screenshots/student-report-maintenance.png) |  |
| Update maintenance status | PASS | [Screenshot](screenshots/update-maintenance-status.png) |  |
| Allocate and return resource | PASS | [Screenshot](screenshots/allocate-and-return-resource.png) |  |
| Request and approve bundle | PASS | [Screenshot](screenshots/request-and-approve-bundle.png) |  |
| Generate and publish timetable | PASS | [Screenshot](screenshots/generate-and-publish-timetable.png) |  |
| Retire resource | PASS | [Screenshot](screenshots/retire-resource.png) |  |
| Mobile navigation | PASS | [Screenshot](screenshots/mobile-navigation.png) |  |

Passed 72 of 74 checks.
A pass covers the action described by each check. Device camera hardware and external mail delivery were not exercised.