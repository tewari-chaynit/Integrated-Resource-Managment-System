(() => {
  const zone = document.body.dataset.campusZone;
  const localSlot = slot => {
    const date = new Date(slot.booking_date + "T" + slot.start_time + "Z");
    const end = new Date(slot.booking_date + "T" + slot.end_time + "Z");
    const parts = value => Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
      timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23"
    }).formatToParts(value).filter(p => p.type !== "literal").map(p => [p.type, p.value]));
    const a = parts(date), b = parts(end);
    return {booking_date: a.year + "-" + a.month + "-" + a.day,
      start_time: a.hour + ":" + a.minute, end_time: b.hour + ":" + b.minute};
  };
  const element = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const request = async (url, data) => {
    const options = data === undefined ? {} : {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)
    };
    const response = await fetch(url, options);
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Request failed");
    return result;
  };
  const show = (node, result) => {
    if (node) node.textContent = result;
  };
  const button = (label, action) => {
    const node = element("button", label);
    node.type = "button";
    node.className = "button button-small";
    node.addEventListener("click", async () => {
      node.disabled = true;
      try { await action(); } catch (error) { window.alert(error.message); }
      finally { node.disabled = false; }
    });
    return node;
  };
  function formData(form) {
    if (form.matches("[data-timetable]")) {
      const readRows = (selector) => Array.from(form.querySelectorAll(selector), row => {
        const item = {};
        row.querySelectorAll("[data-field]").forEach(field => {
          item[field.dataset.field] = field.type === "number" ? Number(field.value) : field.value.trim();
        });
        return item;
      });
      const breaks = readRows("[data-break-rows] .planning-row");
      const faculty_availability = {};
      for (const row of readRows("[data-faculty-rows] .planning-row")) {
        const {faculty, ...window} = row;
        (faculty_availability[faculty] ||= []).push(window);
      }
      return {time_zone: "campus", name: form.elements.name.value.trim(), optimized: form.elements.optimized.value === "true",
        breaks, faculty_availability,
        sessions: readRows("[data-session-rows] .planning-row"), slots: readRows("[data-slot-rows] .planning-row")};
    }
    const data = Object.fromEntries(new FormData(form));
    data.time_zone = "campus";
    form.querySelectorAll("select[multiple]").forEach(select => {
      data[select.name] = Array.from(select.selectedOptions, option => Number(option.value));
    });
    form.querySelectorAll("[data-json]").forEach(input => { data[input.name] = JSON.parse(input.value); });
    return data;
  }
  const timetable = document.querySelector("[data-timetable]");
  if (timetable) {
    timetable.querySelectorAll("[data-add-constraint]").forEach(button => {
      button.addEventListener("click", () => {
        const kind = button.dataset.addConstraint;
        const fragment = timetable.querySelector("[data-constraint-template]").content.cloneNode(true);
        const faculty = fragment.querySelector('[data-field="faculty"]');
        if (kind === "break") fragment.querySelector("[data-faculty-name]").remove();
        else faculty.required = true;
        fragment.querySelector("[data-remove-row]").addEventListener("click", event => event.currentTarget.closest(".planning-row").remove());
        timetable.querySelector("[data-" + kind + "-rows]").append(fragment);
      });
    });
    const addRow = (kind) => {
      const target = timetable.querySelector("[data-" + kind + "-rows]");
      const fragment = timetable.querySelector("[data-" + kind + "-template]").content.cloneNode(true);
      if (kind === "slot") {
        fragment.querySelector('[data-field="booking_date"]').value =
          new Date(Date.now() + 86400000).toISOString().slice(0, 10);
      }
      fragment.querySelector("[data-remove-row]").addEventListener("click", event => {
        if (target.querySelectorAll(".planning-row").length > 1) {
          event.currentTarget.closest(".planning-row").remove();
        }
        updateRemoveButtons(target);
      });
      target.append(fragment);
      updateRemoveButtons(target);
    };
    const updateRemoveButtons = target => {
      const buttons = target.querySelectorAll("[data-remove-row]");
      buttons.forEach(button => { button.disabled = buttons.length === 1; });
    };
    for (const kind of ["session", "slot"]) {
      timetable.querySelector("[data-add-" + kind + "]").addEventListener("click", () => addRow(kind));
      addRow(kind);
    }
  }
  document.querySelectorAll("form[data-endpoint]").forEach(form => {
    const submit = async url => {
      const output = form.parentElement.querySelector(".planning-result");
      const buttons = Array.from(form.querySelectorAll("button[type=submit], button:not([type]), [data-submit-to]"));
      if (form.dataset.submitting === "true") return;
      form.dataset.submitting = "true";
      buttons.forEach(button => { button.disabled = true; });
      try {
        const result = await request(url, formData(form));
        if (url === "/api/advanced/map") {
          renderMap(result.locations, form.elements.name.value.trim());
          show(output, "Location saved successfully.");
        } else if (!result.recommendations) show(output, "Changes saved successfully.");
        if (result.entry && url.endsWith("/waitlist")) {
          const entry = result.entry;
          show(output, entry.status === "promoted"
            ? "Slot assigned. Your approved booking is now in Bookings."
            : "Added to the waitlist for " + entry.resource_name + ".");
          const tab = document.querySelector('.planning-tabs a[href*="tab=waitlist"]');
          if (tab && !form.matches("[data-waitlist-form]")) {
            const link = element("a", " View waitlist");
            link.href = tab.href;
            output.append(link);
          }
          await load("/api/advanced/waitlist").catch(error => {
            show(document.querySelector("#waitlist-result"), error.message);
          });
        }
        if (result.entries && form.matches("[data-timetable]")) {
          output.replaceChildren(element("strong", "Plan #" + result.id + " generated"));
          if (result.entries.comparison) output.append(element("p", "Greedy: " + result.entries.comparison.greedy +
            " scheduled · Selected: " + result.entries.comparison.selected));
          for (const entry of result.entries.scheduled) {
            output.append(element("p", entry.cohort + " · Resource #" + entry.resource_id + " · " +
              localSlot(entry).booking_date + " " + localSlot(entry).start_time + "–" + localSlot(entry).end_time + " " + zone));
          }
          for (const entry of result.entries.unscheduled) {
            output.append(element("p", "Unscheduled · " + entry.cohort + " · " + entry.resource_type));
          }
          if (!result.entries.unscheduled.length) output.append(button("Publish plan", async () => {
            await request("/api/advanced/timetables/" + result.id + "/publish", {});
            show(output, "Plan #" + result.id + " published.");
          }));
        }
        if (result.bundle) {
          show(output, "Bundle #" + result.bundle.id + " · " + result.bundle.status + ".");
          await load("/api/advanced/bundles");
        }
        if (result.recommendations) {
          output.replaceChildren(element("strong", "Available alternatives"));
          if (!result.recommendations.length) output.append(element("p", "No matching slots found."));
          result.recommendations.forEach(slot => {
            const row = element("div");
            row.className = "recommendation-row";
            const local = localSlot(slot);
            row.append(element("span", slot.resource_name + " · " + local.booking_date + " · " +
              local.start_time + "–" + local.end_time + " " + zone));
            row.append(button("Use slot", () => {
              for (const key of ["resource_id", "booking_date", "start_time", "end_time"]) {
                form.elements[key].value = key === "resource_id" ? slot[key] : local[key];
              }
              form.elements.start_time.focus();
            }));
            row.append(button("Request slot", async () => {
              try {
                const booking = await request("/api/bookings", {...slot, priority: form.elements.priority?.value || 3});
                show(output, "Booking #" + booking.booking.id + " · " + booking.booking.status + ". ");
                const link = element("a", "View bookings");
                link.href = "/bookings#booking-" + booking.booking.id;
                output.append(link);
              } catch (error) {
                row.append(element("small", error.message));
              }
            }));
            output.append(row);
          });
        }
      } catch (error) { show(output, error.message); }
      finally {
        form.dataset.submitting = "false";
        buttons.forEach(button => { button.disabled = false; });
      }
    };
    form.addEventListener("submit", event => { event.preventDefault(); submit(form.dataset.endpoint); });
    form.querySelectorAll("[data-submit-to]").forEach(node => node.addEventListener("click", () => {
      if (form.reportValidity()) submit(node.dataset.submitTo);
    }));
  });
  async function load(url) {
    const data = await request(url);
    if (url.endsWith("/waitlist")) {
      const root = document.querySelector("#waitlist-result");
      root.replaceChildren();
      if (!data.entries.length) root.append(element("p", "You have no waitlist entries yet."));
      for (const entry of data.entries) {
        const row = element("div");
        row.className = "recommendation-row";
        const local = localSlot(entry);
          row.append(element("span", entry.resource_name + " · " + local.booking_date + " · " +
            local.start_time + "–" + local.end_time + " " + zone + " · " + entry.status +
            (entry.queue_position ? " · Queue position " + entry.queue_position : "")));
          if (entry.blocking_until) {
            const until = new Intl.DateTimeFormat("en-GB", {timeZone: zone, dateStyle: "medium", timeStyle: "short"})
              .format(new Date(entry.blocking_until));
            row.append(element("small", "Current booking blocks the slot until " + until + " " + zone));
          }
        if (entry.status === "waiting") {
          row.append(button("Withdraw", async () => {
            await request(url + "/" + entry.id + "/withdraw", {});
            await load(url);
          }));
        }
        root.append(row);
      }
    } else if (url.endsWith("/bundles")) {
      const root = document.querySelector("#bundle-list");
      root.replaceChildren();
      if (!data.bundles.length) root.append(element("p", "No resource bundles yet."));
      for (const bundle of data.bundles) {
        const row = element("p", "Bundle #" + bundle.id + " · " + bundle.status + " · " +
          bundle.bookings.map(b => b.resource_name).join(", ") + " ");
        const actions = bundle.status === "pending" ? ["cancel"] : bundle.status === "approved" ? ["cancel"] : [];
        if (bundle.status === "pending" && document.querySelector('[data-admin="true"]')) actions.unshift("approve", "reject");
        actions.forEach(action => row.append(button(action, async () => {
          await request(url + "/" + bundle.id + "/action", {action});
          await load(url);
        })));
        root.append(row);
      }
    } else if (url.endsWith("/timetables")) {
      const root = document.querySelector("#plan-list");
      root.replaceChildren();
      for (const plan of data.plans) {
        const row = element("article");
        row.className = "forecast-card";
        row.append(element("h3", plan.name + (plan.published ? " · Published" : "")));
        for (const entry of plan.entries.scheduled || []) {
          const local = localSlot(entry);
          row.append(element("p", entry.cohort + " · Resource #" + entry.resource_id + " · " +
            local.booking_date + " " + local.start_time + "–" + local.end_time + " " + zone));
        }
        for (const entry of plan.entries.unscheduled || []) {
          row.append(element("p", "Unscheduled · " + entry.cohort + " · " + entry.resource_type));
        }
        if (!plan.published && !plan.entries.unscheduled.length) row.append(button("Publish", async () => {
          await request(url + "/" + plan.id + "/publish", {});
          await load(url);
        }));
        root.append(row);
      }
    } else if (url.endsWith("/insights")) {
      const root = document.querySelector("#insights-result");
      root.replaceChildren(element("p", data.method));
      root.append(element("p", "Forecast scale · 0–" + data.forecast_scale + " hours per day"));
      const peaks = data.peak_hours.slice(0, 5).map(p => String(p.hour).padStart(2, "0") + ":00");
      root.append(element("p", "Peak hours (" + zone + "): " + (peaks.join(", ") || "No history")));
      for (const resource of data.resources) {
        const card = element("article");
        card.className = "forecast-card";
        card.append(element("h3", resource.name));
        const metrics = element("div");
        metrics.className = "forecast-metrics";
        for (const [label, value] of [["Booked hours", resource.booked_hours + "h"],
          ["Utilization", resource.utilization_percent + "%"], ["Backtest MAE", resource.backtest_mae + "h"],
          ["Moving average MAE", resource.moving_average_mae + "h"],
          ["Maintenance indicator", resource.maintenance_risk + "/100"]]) {
          const item = element("span");
          item.append(element("small", label), element("strong", value));
          metrics.append(item);
        }
        card.append(metrics);
        const bars = element("div");
        bars.className = "forecast-bars";
        for (const day of resource.forecast) {
          const item = element("div");
          const track = element("span");
          track.className = "forecast-track";
          track.setAttribute("role", "img");
          track.setAttribute("aria-label", day.date + ": " + day.hours + " forecast hours");
          const bar = element("i");
          bar.style.height = (day.hours / data.forecast_scale * 100) + "%";
          track.append(bar);
          item.append(element("small", day.date.slice(5)), track, element("small", day.hours + "h"));
          bars.append(item);
        }
        card.append(bars);
        const comparison = element("details");
        comparison.className = "forecast-backtest";
        comparison.append(element("summary", "Compare actual and predicted hours"));
        const table = element("table");
        const head = element("thead"), header = element("tr"), body = element("tbody");
        for (const title of ["Date", "Actual", "Predicted", "Absolute error"]) header.append(element("th", title));
        head.append(header);
        for (const day of resource.backtest) {
          const row = element("tr");
          [day.date, day.actual + "h", day.predicted + "h", Math.abs(day.actual - day.predicted).toFixed(2) + "h"]
            .forEach((value, index) => {
              const cell = element("td", value);
              cell.dataset.label = ["Date", "Actual", "Predicted", "Absolute error"][index];
              row.append(cell);
            });
          body.append(row);
        }
        table.append(head, body);
        const wrap = element("div");
        wrap.className = "table-wrap";
        wrap.append(table);
        comparison.append(wrap);
        card.append(comparison);
        root.append(card);
      }
    }
  }
  document.querySelectorAll("[data-load]").forEach(node => node.addEventListener("click", async () => {
    try { await load(node.dataset.load); } catch (error) { window.alert(error.message); }
  }));
  const map = document.querySelector("#campus-map");
  if (!map) return;
  function renderMap(locations, selectedName) {
    map.replaceChildren();
    const list = document.querySelector("#map-locations");
    list.replaceChildren();
    if (!locations.length) {
      map.append(element("p", "An administrator can place campus locations."));
    }
    const detail = document.querySelector("#map-detail");
    const selectLocation = loc => {
      detail.replaceChildren(element("strong", loc.name), element("span", " · "));
      if (!loc.resources.length) detail.append(element("span", "No linked resources"));
      loc.resources.forEach((resource, index) => {
        if (index) detail.append(element("span", ", "));
        const link = element("a", resource.name + " (" + resource.status + ")");
        link.href = "/resources/" + resource.id;
        detail.append(link);
      });
      const editForm = document.querySelector('form[data-endpoint="/api/advanced/map"]');
      if (editForm) {
        const edit = button("Edit position", () => {
          for (const key of ["name", "x", "y"]) editForm.elements[key].value = loc[key];
          editForm.scrollIntoView({block: "center", behavior: "smooth"});
          editForm.elements.x.focus();
        });
        detail.append(element("span", " "), edit);
      }
      map.querySelectorAll("button").forEach(pin => {
        pin.setAttribute("aria-pressed", String(pin.dataset.locationName === loc.name));
      });
      list.querySelectorAll("button").forEach(item => {
        item.setAttribute("aria-pressed", String(item.dataset.locationName === loc.name));
      });
    };
    locations.forEach((loc, index) => {
      const pin = button(loc.name, () => selectLocation(loc));
      pin.classList.add("map-pin");
      pin.dataset.locationName = loc.name;
      pin.setAttribute("aria-label", loc.name);
      pin.title = loc.name;
      pin.replaceChildren(element("span", loc.name), element("span", String(index + 1)));
      pin.lastChild.className = "pin-number";
      const item = button((index + 1) + " · " + loc.name, () => selectLocation(loc));
      item.dataset.locationName = loc.name;
      item.setAttribute("aria-pressed", "false");
      list.append(item);
      pin.setAttribute("aria-pressed", "false");
      pin.style.left = loc.x + "%";
      pin.style.top = loc.y + "%";
      if (document.querySelector('#planning[data-admin="true"]')) {
        pin.draggable = true;
        pin.addEventListener("dragstart", event => event.dataTransfer.setData("text/plain", loc.name));
      }
      map.append(pin);
    });
    const selected = locations.find(loc => loc.name === selectedName);
    if (selected) selectLocation(selected);
  }
  request("/api/advanced/map").then(data => {
    renderMap(data.locations);
    if (document.querySelector('#planning[data-admin="true"]')) {
      map.addEventListener("dragover", event => event.preventDefault());
      map.addEventListener("drop", async event => {
        event.preventDefault();
        const name = event.dataTransfer.getData("text/plain");
        const rect = map.getBoundingClientRect();
        const x = Math.max(0, Math.min(100, (event.clientX-rect.left)/rect.width*100));
        const y = Math.max(0, Math.min(100, (event.clientY-rect.top)/rect.height*100));
        try {
          const result = await request("/api/advanced/map", {name, x, y});
          renderMap(result.locations, name);
        } catch (error) { document.querySelector("#map-detail").textContent = error.message; }
      });
    }
  }).catch(error => { map.textContent = error.message; });
  const refresh = async () => {
    try {
      const live = await request("/api/advanced/live");
      document.querySelector("#live-stats").textContent = live.occupied_resource_ids.length +
        " of " + live.resources + " resources occupied · " + live.active_bookings +
        " current bookings · " + live.active_allocations + " allocations";
      document.querySelector("#live-time").textContent = "Updated " + new Date().toLocaleTimeString();
    } catch (error) { document.querySelector("#live-time").textContent = error.message; }
  };
  refresh();
  const events = new EventSource("/api/advanced/live/events");
  events.onmessage = event => {
    const live = JSON.parse(event.data);
    document.querySelector("#live-stats").textContent = live.occupied_resource_ids.length +
      " of " + live.resources + " resources occupied · " + live.active_bookings +
      " current bookings · " + live.active_allocations + " allocations";
    document.querySelector("#live-time").textContent = "Updated " + new Date().toLocaleTimeString();
  };
  window.addEventListener("pagehide", () => events.close(), {once: true});
  load("/api/advanced/waitlist").catch(error => show(document.querySelector("#waitlist-result"), error.message));
  load("/api/advanced/bundles").catch(() => {});
})();
