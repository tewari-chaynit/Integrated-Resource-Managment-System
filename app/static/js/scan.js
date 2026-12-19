(() => {
  const video = document.querySelector("#qr-video"), feedback = document.querySelector("#scan-feedback");
  const start = document.querySelector("#start-scan"), stop = document.querySelector("#stop-scan");
  let stream;
  function openLabel(value) {
    try {
      const url = new URL(value, location.origin);
      if (url.origin !== location.origin || !/^\/advanced\/resources\/\d+\/scan$/.test(url.pathname)) throw new Error();
      location.assign(url.pathname);
    } catch (_) { feedback.textContent = "Use an IRMS resource scan link."; }
  }
  function finish() {
    stream?.getTracks().forEach(track => track.stop());
    stream = null; video.hidden = true; start.hidden = false; stop.hidden = true;
  }
  start.addEventListener("click", async () => {
    if (!("BarcodeDetector" in window) || !navigator.mediaDevices) {
      feedback.textContent = "Camera scanning is unavailable in this browser. Paste the label link instead."; return;
    }
    try {
      const detector = new BarcodeDetector({formats: ["qr_code"]});
      stream = await navigator.mediaDevices.getUserMedia({video: {facingMode: "environment"}});
      video.srcObject = stream; video.hidden = false; start.hidden = true; stop.hidden = false;
      await video.play();
      const scan = async () => {
        if (!stream) return;
        try {
          const codes = await detector.detect(video);
          if (codes.length) { finish(); openLabel(codes[0].rawValue); return; }
        } catch (_) { finish(); feedback.textContent = "Unable to read the camera."; return; }
        requestAnimationFrame(scan);
      };
      scan();
    } catch (_) { finish(); feedback.textContent = "Camera unavailable. Paste the label link instead."; }
  });
  stop.addEventListener("click", finish);
  window.addEventListener("pagehide", finish);
  document.querySelector("#paste-qr").addEventListener("submit", event => {
    event.preventDefault(); openLabel(event.currentTarget.elements.link.value);
  });
})();
