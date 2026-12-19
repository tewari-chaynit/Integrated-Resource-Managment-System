# Architecture

~~~mermaid
flowchart LR
  Browser[Browser / installed web app] --> Web[Flask web routes]
  Browser --> API[Versioned JSON API]
  Web --> Services[Workflow services]
  API --> Services
  Services --> Planning[Planning and algorithms]
  Services --> DB[(SQLAlchemy database)]
  Planning --> DB
  DB --> Outbox[Email outbox]
  Outbox --> Mail[Scheduled mail delivery]
  API --> Stream[Occupancy event stream]
  Stream --> Browser
~~~

# Entity relationships

~~~mermaid
erDiagram
  USER ||--o{ BOOKING : requests
  RESOURCE ||--o{ BOOKING : reserved_for
  CAMPUS_LOCATION ||--o{ RESOURCE : contains
  RESOURCE ||--o{ MAINTENANCE : has
  USER ||--o{ MAINTENANCE : reports
  USER ||--o{ RESOURCE_ALLOCATION : holds
  RESOURCE ||--o{ RESOURCE_ALLOCATION : allocated
  BOOKING o|--o{ RESOURCE_ALLOCATION : links
  USER ||--o{ NOTIFICATION : receives
  USER ||--o{ WAITLIST_ENTRY : joins
  RESOURCE ||--o{ WAITLIST_ENTRY : requested
  BOOKING_BUNDLE ||--o{ BUNDLE_ITEM : contains
  BOOKING ||--o| BUNDLE_ITEM : grouped
~~~

# Booking state

~~~mermaid
stateDiagram-v2
  [*] --> pending
  pending --> approved: review or policy
  pending --> rejected: review
  pending --> cancelled: cancel
  approved --> cancelled: cancel
  approved --> no_show: missed check-in window
  approved --> approved: check in
  rejected --> [*]
  cancelled --> [*]
  no_show --> [*]
~~~

An allocation is a separate physical handover record. Waitlist promotion creates an approved booking when an eligible interval is available.
