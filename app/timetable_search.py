"""Bounded timetable search with optional faculty, break and room constraints."""
from datetime import date, datetime, timedelta
from flask import current_app


def interval(slot):
    day = date.fromisoformat(slot["booking_date"])
    start = datetime.combine(day, datetime.strptime(slot["start_time"], "%H:%M").time())
    end = datetime.combine(day, datetime.strptime(slot["end_time"], "%H:%M").time())
    if end <= start:
        raise ValueError("End must be after start")
    return start, end


def allocate(sessions, slots, resources, occupied, cohort_slots, breaks, faculty_availability, optimized):
    from .advanced import usable
    def clash(a, b):
        return a[0] < b[1] and b[0] < a[1]
    buffer = timedelta(minutes=max(0, current_app.config["BOOKING_BUFFER_MINUTES"]))
    def resource_clash(a, b):
        return a[0] < b[1] + buffer and b[0] < a[1] + buffer
    blocked = [interval(s) for s in breaks]
    available = {name: [interval(s) for s in windows] for name, windows in faculty_availability.items()}
    existing = [(b.resource_id, (datetime.combine(b.booking_date, b.start_time),
                                  datetime.combine(b.booking_date, b.end_time))) for b in occupied]
    cohorts = [(p["cohort"], interval(p)) for p in cohort_slots]
    candidates = []
    for session in sessions:
        choices = []
        for day, start, end in sorted(set(slots)):
            span = (datetime.combine(day, start), datetime.combine(day, end))
            if any(clash(span, b) for b in blocked):
                continue
            faculty = session.get("faculty", "")
            if faculty and faculty in available and not any(a <= span[0] and span[1] <= b for a,b in available[faculty]):
                continue
            if any(name == session["cohort"] and clash(span, s) for name,s in cohorts):
                continue
            if faculty and any(p.get("faculty") == faculty and clash(span, interval(p)) for p in cohort_slots):
                continue
            for r in resources:
                if (not usable(r) or r.resource_type != session["resource_type"] or r.capacity < int(session.get("capacity", 1))
                    or any(rid == r.id and resource_clash(span, s) for rid,s in existing)):
                    continue
                entry = {"cohort": session["cohort"], "resource_id": r.id, "booking_date": day.isoformat(),
                         "start_time": start.strftime("%H:%M"), "end_time": end.strftime("%H:%M")}
                if faculty:
                    entry["faculty"] = faculty
                choices.append((entry, span, faculty))
        preferred = session.get("preferred_resource_id")
        choices.sort(key=lambda c: (c[0]["resource_id"] != preferred if preferred else False, c[1], c[0]["resource_id"]))
        candidates.append(choices)

    def fits(choice, placed):
        entry, span, faculty = choice
        return all(not (entry["resource_id"] == e["resource_id"] and resource_clash(span, s)) and
            not (clash(span, s) and (entry["cohort"] == e["cohort"] or (faculty and faculty == f)))
            for e,s,f in placed)

    def greedy():
        placed, skipped = [], []
        for i, choices in enumerate(candidates):
            choice = next((c for c in choices if fits(c, placed)), None)
            if choice:
                placed.append(choice)
            else:
                skipped.append(i)
        return placed, skipped

    best, skipped = greedy()
    greedy_count = len(best)
    if optimized:
        order = sorted(range(len(sessions)), key=lambda i: len(candidates[i]))
        count = 0
        def search(index, placed, missed):
            nonlocal best, skipped, count
            count += 1
            if count > 20000 or len(placed) + len(order)-index <= len(best):
                return
            if index == len(order):
                best, skipped = placed[:], missed[:]
                return
            i = order[index]
            for choice in candidates[i]:
                if fits(choice, placed):
                    search(index+1, placed+[choice], missed)
                    if count > 20000:
                        break
            search(index+1, placed, missed+[i])
        search(0, [], [])
    return [entry for entry,_,_ in best], [sessions[i] for i in skipped], greedy_count
