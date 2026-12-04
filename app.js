/* Browser-only controls: profile selection, camera scanning, and result display. */
(() => {
  let selectedProfile = [];
  let currentResult = null;
  let cameraStream = null;
  let scanActive = false;
  let detector = null;
  let reader = null;
  let zxingControls = null;
  let lastBarcode = "";

  const $ = id => document.getElementById(id);
  const form = $("profile-form");
  const profileError = $("profile-error");
  const video = $("camera-video");
  const scanStatus = $("scan-status");
  const barcodeInput = $("barcode-input");
  const resultCard = $("result-card");
  const lookupBtn = $("lookup-btn");
  const profileNames = new Map([...form.querySelectorAll('input[name="profile"]')].map(input => [input.value, input.closest("label").querySelector("span").textContent]));

  function showView(id) {
    document.querySelectorAll(".tab-view").forEach(view => view.classList.toggle("active", view.id === id));
    document.querySelectorAll(".nav-tab").forEach(tab => tab.classList.toggle("active", tab.dataset.view === id));
    if (id !== "tab-scan") stopCamera();
    if (id === "tab-scan" && currentResult) renderProduct(currentResult);
  }

  function setStatus(message, isError = false) {
    scanStatus.textContent = message;
    scanStatus.classList.toggle("error", isError);
  }

  function renderProfileSummary() {
    const summary = $("profile-summary");
    summary.replaceChildren();
    selectedProfile.forEach(key => {
      const pill = document.createElement("span");
      pill.className = "profile-pill";
      pill.textContent = profileNames.get(key) || key;
      summary.append(pill);
    });
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const next = [...form.querySelectorAll('input[name="profile"]:checked')].map(input => input.value);
    if (!next.length) { profileError.hidden = false; return; }
    profileError.hidden = true;
    selectedProfile = next;
    renderProfileSummary();
    document.querySelector('[data-view="tab-scan"]').disabled = false;
    showView("tab-scan");
  });

  form.addEventListener("change", () => { profileError.hidden = true; });
  $("edit-profile-top").addEventListener("click", () => showView("profile-view"));
  document.querySelectorAll(".nav-tab").forEach(tab => tab.addEventListener("click", () => {
    if (!tab.disabled) showView(tab.dataset.view);
  }));

  async function initDetector() {
    if (!("BarcodeDetector" in window)) return;
    try {
      const supported = await BarcodeDetector.getSupportedFormats();
      const formats = ["ean_13", "ean_8", "upc_a", "upc_e", "code_128"].filter(format => supported.includes(format));
      if (formats.length) detector = new BarcodeDetector({ formats });
    } catch (_) { detector = null; }
  }
  const detectorReady = initDetector();

  function stopCamera() {
    scanActive = false;
    try { zxingControls?.stop?.(); } catch (_) {}
    zxingControls = null;
    try { reader?.reset?.(); } catch (_) {}
    if (cameraStream) cameraStream.getTracks().forEach(track => track.stop());
    cameraStream = null;
    if (video) video.srcObject = null;
    if ($("start-cam-btn")) $("start-cam-btn").style.display = "inline-flex";
    if ($("stop-cam-btn")) $("stop-cam-btn").style.display = "none";
  }

  function validBarcode(value) { return /^\d{8,14}$/.test(String(value || "").trim()); }

  function onBarcode(value) {
    const code = String(value || "").trim();
    if (!validBarcode(code) || (scanActive && code === lastBarcode)) return;
    lastBarcode = code;
    stopCamera();
    barcodeInput.value = code;
    lookupBarcode(code);
  }

  async function startCamera() {
    await detectorReady;
    if (!navigator.mediaDevices?.getUserMedia) {
      setStatus("Camera access needs a secure page. Open this app at localhost, or enter the barcode manually.", true);
      return;
    }
    if (!detector && !(window.ZXingBrowser?.BrowserMultiFormatReader || window.ZXing?.BrowserMultiFormatReader)) {
      setStatus("This browser has no barcode decoder available. Upload a barcode photo or enter the number manually.", true);
      return;
    }
    try {
      cameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
      video.srcObject = cameraStream;
      await video.play();
      scanActive = true;
      lastBarcode = "";
      $("start-cam-btn").style.display = "none";
      $("stop-cam-btn").style.display = "inline-flex";
      setStatus("Camera is on. Hold the barcode inside the frame.");
      if (detector) scanLoop(); else startZXingVideo();
    } catch (error) {
      stopCamera();
      setStatus(`Camera could not start: ${error.message || "permission was denied"}. Enter the barcode manually.`, true);
    }
  }

  async function startZXingVideo() {
    const Reader = window.ZXingBrowser?.BrowserMultiFormatReader || window.ZXing?.BrowserMultiFormatReader;
    if (!Reader || !scanActive) return;
    try {
      reader = new Reader();
      const onResult = result => { const text = result?.getText?.(); if (scanActive && text) onBarcode(text); };
      if (typeof reader.decodeFromVideoElementContinuously === "function") zxingControls = await reader.decodeFromVideoElementContinuously(video, onResult);
      else reader.decodeFromVideoElement(video, onResult);
    } catch (_) { if (scanActive) setStatus("Barcode scanning could not start. You can still enter the barcode manually.", true); }
  }

  async function scanLoop() {
    if (!scanActive || !detector) return;
    if (video.readyState >= HTMLMediaElement.HAVE_ENOUGH_DATA) {
      try {
        const codes = await detector.detect(video);
        if (codes.length) return onBarcode(codes[0].rawValue);
      } catch (_) { /* Continue scanning the next frame. */ }
    }
    if (scanActive) requestAnimationFrame(scanLoop);
  }

  $("start-cam-btn").addEventListener("click", startCamera);
  $("stop-cam-btn").addEventListener("click", stopCamera);
  $("upload-barcode-btn").addEventListener("click", () => $("barcode-file-input").click());
  $("barcode-file-input").addEventListener("change", async event => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    await detectorReady;
    setStatus("Reading barcode from the image…");
    try {
      let code = null;
      if (detector) {
        const bitmap = await createImageBitmap(file);
        const found = await detector.detect(bitmap);
        bitmap.close?.();
        code = found[0]?.rawValue || null;
      }
      if (!code) {
        const Reader = window.ZXingBrowser?.BrowserMultiFormatReader || window.ZXing?.BrowserMultiFormatReader;
        if (Reader) {
          const imageUrl = URL.createObjectURL(file);
          try {
            const image = new Image();
            image.src = imageUrl;
            await image.decode();
            const imageReader = new Reader();
            const result = await imageReader.decodeFromImageElement(image);
            code = result?.getText?.() || null;
            imageReader.reset?.();
          } finally { URL.revokeObjectURL(imageUrl); }
        }
      }
      if (code) onBarcode(code);
      else setStatus("No barcode was detected in that photo. Try a closer, sharper image or enter the code manually.", true);
    } catch (_) { setStatus("Could not read that photo. Try a sharper, well-lit barcode image or enter the code manually.", true); }
  });

  $("barcode-form").addEventListener("submit", event => {
    event.preventDefault();
    lookupBarcode(barcodeInput.value);
  });

  async function lookupBarcode(value) {
    const code = String(value || "").trim();
    if (!validBarcode(code)) { setStatus("Enter a barcode with 8 to 14 digits.", true); return; }
    stopCamera();
    lookupBtn.disabled = true;
    resultCard.hidden = true;
    setStatus("Looking up this barcode in Open Food Facts…");
    try {
      const response = await fetch("/api/food_scan", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ code, profiles: selectedProfile })
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || `The checker returned ${response.status}`);
      if (payload.status === "not_found") {
        currentResult = null;
        setStatus(`Barcode ${code} is not in the Open Food Facts food database. No product assessment was made.`, true);
        return;
      }
      currentResult = payload;
      renderProduct(payload);
      setStatus("Product record loaded from Open Food Facts.");
      resultCard.hidden = false;
    } catch (error) {
      setStatus(`Could not complete the Open Food Facts check: ${error.message}. Check your connection and try again.`, true);
    } finally { lookupBtn.disabled = false; }
  }

  function addFact(grid, label, value) {
    const fact = document.createElement("div");
    fact.className = "fact";
    const name = document.createElement("span");
    name.textContent = label;
    const data = document.createElement("strong");
    data.textContent = value || "Not listed";
    fact.append(name, data);
    grid.append(fact);
  }

  function renderProduct(result) {
    const product = result.product;
    const assessment = result.assessment;
    $("res-title").textContent = product.product_name || "Unnamed product";
    $("res-brand").textContent = [product.brands, product.code].filter(Boolean).join(" • ");
    const image = $("res-image");
    if (product.image_front_url) { image.src = product.image_front_url; image.hidden = false; }
    else { image.removeAttribute("src"); image.hidden = true; }
    $("off-link").href = `https://world.openfoodfacts.org/product/${encodeURIComponent(product.code)}`;
    $("updated-at").textContent = product.last_modified_t ? `Record updated ${new Date(Number(product.last_modified_t) * 1000).toLocaleDateString()}` : "Update date not listed";

    const overall = $("overall-status");
    overall.className = `overall-status ${assessment.status === "SAFE" ? "no-match" : "conflict"}`;
    const indicator = document.createElement("span");
    indicator.className = "status-indicator";
    indicator.textContent = assessment.status;
    const explanation = document.createElement("p");
    explanation.textContent = assessment.explanation;
    overall.replaceChildren(indicator, explanation);

    const facts = $("product-facts");
    facts.replaceChildren();
    const heading = document.createElement("h3");
    heading.textContent = "Recorded product facts";
    facts.append(heading);
    const grid = document.createElement("div");
    grid.className = "fact-grid";
    assessment.facts.forEach(fact => addFact(grid, fact.label, fact.value));
    facts.append(grid);
    const ingredientLine = document.createElement("p");
    ingredientLine.className = "raw-facts";
    ingredientLine.textContent = `Ingredients recorded: ${assessment.ingredients || "Not listed"}`;
    facts.append(ingredientLine);
  }

  window.addEventListener("pagehide", stopCamera);
})();
