# IRMS PBL evaluation

## Problem and objectives

Shared campus rooms and equipment need a single place to check availability, request time, record decisions and track returns. Separate registers make coordination and reporting difficult.

| Objective | Measure | Target | Evidence |
|---|---|---|---|
| Fast booking | Time from finding a resource to submitting a request | Under 60 seconds | User study pending |
| Prevent clashes | Overlapping approved bookings for one resource | Zero | PostgreSQL concurrency test passed locally on 16.16 |
| Trace decisions | Requests with a visible current state | 100% of requests | Workflow tests and interface |
| Improve visibility | Staff can obtain utilization for a selected date range | One report per range | Reports page and export |

Targets are proposals. The project has no measured user-study result yet.

## Existing approaches

| Approach | Strength | Limitation |
|---|---|---|
| Paper register | Simple offline access | Manual conflict checks and reporting |
| Spreadsheet | Flexible shared records | Concurrent edits and consistency need coordination |
| Google Calendar | Familiar event and availability views | Inventory, handover and maintenance require additional processes |
| Commercial system | May offer integrated workflows | Cost and fit depend on the product and institution |
| IRMS | Booking, inventory, reporting and planning together | Local operation and maintenance are required |

## Requirements and user stories

| ID | Requirement | Story |
|---|---|---|
| FR1 | Browse resources | As a student, I want to find a suitable lab. |
| FR2 | Request and track a slot | As faculty, I want to see the decision on my request. |
| FR3 | Review requests | As an administrator, I want to resolve competing requests. |
| FR4 | Maintain inventory and reports | As staff, I want to see maintenance and return history. |
| FR5 | Join an occupied slot's waitlist | As a student, I want an eligible slot offered when it becomes free. |
| NFR1 | Campus-local dates and operating windows | Display the campus timezone and reject closed-hour requests. |
| NFR2 | Responsive interface | Support narrow screens and keyboard navigation. |
| NFR3 | Consistent history | Preserve resource references and record workflow events. |

## Use cases

```mermaid
flowchart LR
  Student --> Browse[Browse resources]
  Student --> Request[Request booking]
  Student --> Wait[Join waitlist]
  Faculty --> Browse
  Faculty --> Request
  Admin --> Review[Review requests]
  Admin --> Inventory[Manage inventory]
  Admin --> Reports[View reports]
```

## Approval sequence

```mermaid
sequenceDiagram
  actor Admin
  participant UI as Browser
  participant Service as Booking service
  participant DB as Database
  Admin->>UI: Approve pending request
  UI->>Service: Submit review
  Service->>DB: Check approved intervals
  alt Slot available
    Service->>DB: Save approval and notification
    Service-->>UI: Show approved
  else Conflict
    Service-->>UI: Show conflict
  end
```

## Data flow

```mermaid
flowchart LR
  User -->|Request| IRMS[IRMS application]
  IRMS -->|Status and reports| User
  IRMS -->|Read and write| DB[(Campus database)]
  DB -->|Records| IRMS
```

```mermaid
flowchart TB
  User --> Request[1. Booking request]
  Request --> Policy[2. Validate policy]
  Policy --> Bookings[(Booking records)]
  Admin --> Review[3. Review]
  Bookings --> Review
  Review --> Bookings
  Review --> Notice[(Notifications)]
  Notice --> User
```

## Entity relationships

```mermaid
erDiagram
  USER ||--o{ BOOKING : requests
  RESOURCE ||--o{ BOOKING : reserved_for
  CAMPUS_LOCATION ||--o{ RESOURCE : contains
  USER ||--o{ NOTIFICATION : receives
  RESOURCE ||--o{ MAINTENANCE : has
  RESOURCE ||--o{ ALLOCATION : issued_as
  USER ||--o{ WAITLIST_ENTRY : joins
  RESOURCE ||--o{ WAITLIST_ENTRY : requested
  BOOKING ||--o| BUNDLE_ITEM : grouped_in
  BUNDLE ||--o{ BUNDLE_ITEM : contains
```

## Functional test record

| ID | Requirement | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| CAL-01 | NFR1 | 00:30 IST | Current campus date | Next local date | Pass |
| CAL-02 | NFR1 | Saturday 18:30–19:30 | Outside window | Rejected by window predicate | Pass |
| CAL-03 | NFR1 | Sunday 09:00–10:00 | Closed | Rejected by window predicate | Pass |
| MET-01 | FR4 | Two open reports, one closed | Dashboard and badge both 2 | Both 2 | Pass |
| SEED-01 | FR4 | Fresh fictional dataset | Varied activity | Seed tests passed | Pass |

BND-01 passed: a conflicting resource rejects the complete bundle and leaves it pending. The selected local functional run passed 32 tests. Run the associated pytest files to reproduce. These cases describe functional checks, not a complete deployment certification.

## User validation plan

Recruit 15–20 voluntary participants across student and faculty roles. Interview a lab assistant or head of department about current coordination, delays and exceptions. Obtain consent and avoid recording unnecessary personal information. Ask each participant to find a resource, submit a request and check its status. Record completion, time and observed difficulties. Repeat the same task using the existing process where practical.

Use the standard ten-item System Usability Scale. Score odd items as response minus 1 and even items as 5 minus response. Sum and multiply by 2.5. Report sample size and mean score. Interview and survey results remain pending.

| Participant code | Role | Before seconds | IRMS seconds | Task completed | SUS |
|---|---|---|---|---|---|
| To collect | | | | | |

## Team process

Complete these fields from actual team records.

| Member | Role | Contribution | Commit or evidence |
|---|---|---|---|
| To complete | | | |

| Week | Goal | Work completed | Challenge and lesson | Evidence |
|---|---|---|---|---|
| To complete | | | | |

## Course mapping

| Course | Application |
|---|---|
| Operating systems | Scheduling, Banker safety and wait-for graph simulation |
| DBMS | Foreign keys, transactions, migrations and PostgreSQL exclusion constraints |
| Software engineering | Requirements, tests, workflow design and version control |
| Networking | HTTP requests and server-sent occupancy events |

## Privacy and limitations

Account names, email addresses, roles and operational records are stored. Restrict access to operational needs and agree on retention with the institution. Bundle approval uses a Banker request check for one process that needs all resources together. The model has no partial holds. The OS Lab derives a wait-for graph from pending and approved bookings. It does not establish that a real deadlock exists. Static QR labels do not establish physical presence.

## Handover

See the README for setup and fictional evaluator accounts. Record the actual release tag, license decision and team contributions before submission. Hosted CI, container deployment and real-user validation require evidence from the target environment. Consult the Flask, SQLAlchemy, PostgreSQL and Alembic documentation and the standard SUS questionnaire.
