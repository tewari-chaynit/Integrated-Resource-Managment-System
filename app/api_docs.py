"""OpenAPI description for the versioned IRMS interface."""
import re

BOOKING = {"type": "object", "required": ["resource_id", "booking_date", "start_time", "end_time"],
           "properties": {"resource_id": {"type": "integer"}, "booking_date": {"type": "string", "format": "date"},
                          "start_time": {"type": "string", "example": "09:00"},
                          "end_time": {"type": "string", "example": "11:00"},
                          "priority": {"type": "integer", "minimum": 1, "maximum": 5}}}


def openapi_spec(app):
    paths = {}
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/v1/") or rule.rule.endswith("openapi.json"):
            continue
        names = re.findall(r"<(?:[^:>]+:)?([^>]+)>", rule.rule)
        path = re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"{\1}", rule.rule)
        operations = {}
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            operation = {"summary": method + " " + path,
                         "responses": {"200": {"description": "Successful response"},
                                       "400": {"description": "Invalid input"},
                                       "409": {"description": "State conflict"}}}
            if names:
                operation["parameters"] = [{"name": n, "in": "path", "required": True,
                                            "schema": {"type": "integer"}} for n in names]
            if method == "POST" and path in {"/api/v1/bookings", "/api/v1/advanced/recommendations",
                                             "/api/v1/advanced/waitlist"}:
                operation["requestBody"] = {"required": True, "content": {"application/json": {"schema": BOOKING}}}
            operations[method.lower()] = operation
        paths[path] = operations
    return {"openapi": "3.0.3", "info": {"title": "IRMS API", "version": "1.0.0",
            "description": "Versioned campus resource management interface. Times are UTC unless time_zone is campus."},
            "paths": paths}
