"""Operating-system demonstrations used by the IRMS dashboard and JSON API."""

from datetime import datetime, timezone


def bankers_algorithm(available, allocated, maximum):
    """Return a safety verdict, safe sequence, and remaining need matrix."""
    if not available or len(allocated) != len(maximum):
        raise ValueError("available, allocated, and maximum must describe the same system")
    width = len(available)
    if any(len(row) != width for row in allocated + maximum):
        raise ValueError("every resource row must match available's length")
    if any(maximum[i][j] < allocated[i][j] for i in range(len(allocated)) for j in range(width)):
        raise ValueError("maximum demand cannot be smaller than allocated resources")

    need = [[maximum[i][j] - allocated[i][j] for j in range(width)] for i in range(len(allocated))]
    work, finished, sequence = list(available), [False] * len(allocated), []
    progressed = True
    while progressed:
        progressed = False
        for process, row in enumerate(need):
            if not finished[process] and all(row[j] <= work[j] for j in range(width)):
                work = [work[j] + allocated[process][j] for j in range(width)]
                finished[process] = True
                sequence.append(process)
                progressed = True
    return {"safe": all(finished), "safe_sequence": sequence, "need": need, "final_available": work}


def find_deadlock_cycles(wait_for):
    """Find directed cycles in a wait-for graph using DFS."""
    wait_for = {str(node): [str(neighbor) for neighbor in neighbors]
                for node, neighbors in wait_for.items()}
    visited, active, trail, cycles = set(), set(), [], []

    def visit(node):
        visited.add(node)
        active.add(node)
        trail.append(node)
        for neighbor in wait_for.get(node, []):
            if neighbor not in visited:
                visit(neighbor)
            elif neighbor in active:
                start = trail.index(neighbor)
                cycle = trail[start:] + [neighbor]
                if cycle not in cycles:
                    cycles.append(cycle)
        trail.pop()
        active.remove(node)

    for process in wait_for:
        if process not in visited:
            visit(process)
    return cycles


def schedule_bookings(bookings, policy="fcfs", now=None):
    """Order serializable booking dictionaries by FCFS or priority-with-aging."""
    if policy == "fcfs":
        return sorted(bookings, key=lambda item: (item["created_at"], item["id"]))
    if policy == "priority":
        now = now or datetime.now(timezone.utc).replace(tzinfo=None)

        def priority_key(item):
            created = datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
            if created.tzinfo:
                created = created.astimezone(timezone.utc).replace(tzinfo=None)
            age_days = max(0, (now - created).days)
            return item["priority"] - age_days, created, item["id"]

        return sorted(bookings, key=priority_key)
    raise ValueError("policy must be 'fcfs' or 'priority'")


def build_wait_for_graph(bookings):
    """Map pending users to approved holders when they request an overlapping slot."""
    graph = {}
    approved = [b for b in bookings if b.status == "approved"]
    for waiting in (b for b in bookings if b.status == "pending"):
        graph.setdefault(waiting.user_id, set())
        for holder in approved:
            overlaps = (waiting.booking_date == holder.booking_date
                        and waiting.start_time < holder.end_time
                        and waiting.end_time > holder.start_time)
            if waiting.resource_id == holder.resource_id and overlaps and waiting.user_id != holder.user_id:
                graph[waiting.user_id].add(holder.user_id)
    return {str(user): [str(holder) for holder in sorted(holders)] for user, holders in graph.items()}


def banker_steps(available, allocated, maximum):
    result = bankers_algorithm(available, allocated, maximum)
    work, finished, steps = list(available), set(), []
    for process in result["safe_sequence"]:
        before = work[:]
        work = [a+b for a, b in zip(work, allocated[process])]
        finished.add(process)
        steps.append({"process": process, "before": before, "need": result["need"][process], "after": work[:]})
    return steps


def resource_request(available, allocated, maximum, process, request):
    result = bankers_algorithm(available, allocated, maximum)
    if not 0 <= process < len(allocated) or len(request) != len(available) or any(
            type(n) is not int or n < 0 for n in request):
        raise ValueError("Invalid process or request vector")
    if any(n > result["need"][process][i] for i, n in enumerate(request)):
        return {"granted": False, "reason": "Request exceeds remaining need"}
    if any(n > available[i] for i, n in enumerate(request)):
        return {"granted": False, "reason": "Resources are not currently available"}
    work = [a-n for a, n in zip(available, request)]
    allocation = [row[:] for row in allocated]
    allocation[process] = [a+n for a, n in zip(allocation[process], request)]
    safety = bankers_algorithm(work, allocation, maximum)
    return {"granted": safety["safe"], "reason": "Safe state" if safety["safe"] else "Unsafe state",
            "safety": safety}


def simulate_cpu(processes, policy="sjf", quantum=2):
    """Simulate nonpreemptive SJF/priority and round robin on integer time units."""
    if policy not in {"sjf", "priority", "rr"} or not 1 <= quantum <= 100:
        raise ValueError("Invalid policy or quantum")
    if not isinstance(processes, list) or not 1 <= len(processes) <= 50:
        raise ValueError("Provide 1 to 50 processes")
    jobs = []
    for i, item in enumerate(processes):
        arrival, burst, priority = (int(item.get(k, default)) for k, default in
                                    [("arrival", 0), ("burst", 1), ("priority", 3)])
        if not 0 <= arrival <= 10000 or not 1 <= burst <= 1000:
            raise ValueError("Invalid arrival or burst")
        jobs.append({"id": i, "arrival": arrival, "burst": burst, "priority": priority, "left": burst})
    pending = sorted(jobs, key=lambda j: (j["arrival"], j["id"]))
    ready, chart, completed, clock = [], [], {}, 0
    while pending or ready:
        if not ready and pending and clock < pending[0]["arrival"]:
            clock = pending[0]["arrival"]
        while pending and pending[0]["arrival"] <= clock:
            ready.append(pending.pop(0))
        if policy == "sjf":
            ready.sort(key=lambda j: (j["burst"], j["arrival"], j["id"]))
        elif policy == "priority":
            ready.sort(key=lambda j: (j["priority"], j["arrival"], j["id"]))
        job = ready.pop(0)
        duration = min(job["left"], quantum) if policy == "rr" else job["left"]
        chart.append({"process": job["id"], "start": clock, "end": clock+duration})
        clock += duration
        job["left"] -= duration
        while pending and pending[0]["arrival"] <= clock:
            ready.append(pending.pop(0))
        if job["left"]:
            ready.append(job)
        else:
            turnaround = clock-job["arrival"]
            completed[job["id"]] = {"turnaround": turnaround, "waiting": turnaround-job["burst"]}
    return {"chart": chart, "jobs": completed,
            "average_waiting": sum(j["waiting"] for j in completed.values())/len(jobs),
            "average_turnaround": sum(j["turnaround"] for j in completed.values())/len(jobs)}
