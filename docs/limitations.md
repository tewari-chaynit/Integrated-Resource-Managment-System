# Limitations and future work

---

## Current limits

- Timetable search stops after a bounded number of nodes.
- Forecasts rely on historical approved hours and can miss holidays.
- Maintenance scores are heuristic indicators.
- PostgreSQL enforces approved interval overlap in the database. SQLite does not.
- Campus intervals crossing a UTC date boundary need a richer storage model.

---

## Next steps

- Validate forecasts against a full academic year.
- Connect institutional calendars and staffing data.
- Run scheduled workers and rehearse database recovery.
- Measure accessibility with students and faculty.
