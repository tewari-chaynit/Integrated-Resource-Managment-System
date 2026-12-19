(() => {
  const target = document.querySelector("#dashboard-live");
  if (!target) return;
  const events = new EventSource("/api/advanced/live/events");
  events.onmessage = event => {
    const data = JSON.parse(event.data);
    target.textContent = data.occupied_resource_ids.length + " of " + data.resources +
      " resources occupied · " + data.active_bookings + " current bookings · " +
      data.active_allocations + " active allocations · Updated " + new Date().toLocaleTimeString();
  };
  events.onerror = () => { target.textContent = "Reconnecting to live occupancy."; };
  window.addEventListener("pagehide", () => events.close(), {once: true});
})();
