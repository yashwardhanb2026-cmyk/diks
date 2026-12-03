/* FoodGrade Care: deterministic checks against Open Food Facts records only. */
(() => {
  const API = "https://world.openfoodfacts.org/api/v2/product/";
  const FIELDS = [
    "code", "product_name", "brands", "image_front_url", "ingredients_text", "ingredients_text_en",
    "ingredients_text_with_allergens", "allergens", "allergens_tags",
    "allergens_from_ingredients", "traces", "traces_tags", "nutrient_levels",
    "nutriments", "last_modified_t", "completeness"
  ].join(",");

  const profileNames = {
    "allergy:milk": "Milk allergy",
    "allergy:egg": "Egg allergy",
    "allergy:peanuts": "Peanut allergy",
    "allergy:tree-nuts": "Tree nut allergy",
    "allergy:fish": "Fish allergy",
    "allergy:crustaceans": "Crustacean shellfish allergy",
    "allergy:wheat": "Wheat / gluten allergy",
    "allergy:soy": "Soy allergy",
    "allergy:sesame": "Sesame allergy",
    "allergy:mustard": "Mustard allergy",
    "allergy:celery": "Celery allergy",
    "allergy:molluscs": "Mollusc allergy",
    "condition:celiac": "Coeliac disease",
    "condition:lactose": "Lactose intolerance",
    "condition:diabetes": "Diabetes",
    "condition:hypertension": "High blood pressure",
    "condition:kidney": "Kidney condition",
    "condition:other": "Other condition"
  };

  const allergenRules = {
    milk: { tags: ["milk"], terms: ["milk", "dairy", "whey", "casein", "lactose", "buttermilk", "butter", "cream", "cheese", "yogurt", "yoghurt", "ghee"] },
    egg: { tags: ["egg", "eggs"], terms: ["egg", "eggs", "albumin", "ovalbumin"] },
    peanuts: { tags: ["peanuts", "peanut"], terms: ["peanut", "peanuts", "groundnut", "arachis"] },
    "tree-nuts": { tags: ["nuts", "tree-nuts", "tree-nut"], terms: ["almond", "cashew", "hazelnut", "pecan", "pistachio", "walnut", "macadamia", "brazil nut", "tree nut"] },
    fish: { tags: ["fish"], terms: ["fish", "anchovy", "cod", "salmon", "tuna"] },
    crustaceans: { tags: ["crustaceans", "crustacean"], terms: ["crustacean", "shrimp", "prawn", "crab", "lobster"] },
    wheat: { tags: ["wheat", "gluten"], terms: ["wheat", "gluten", "barley", "rye", "malt", "semolina", "durum", "spelt", "einkorn", "farro"] },
    soy: { tags: ["soybeans", "soybean", "soya", "soy"], terms: ["soy", "soya", "soybean"] },
    sesame: { tags: ["sesame-seeds", "sesame"], terms: ["sesame", "tahini"] },
    mustard: { tags: ["mustard"], terms: ["mustard"] },
    celery: { tags: ["celery"], terms: ["celery", "celeriac"] },
    molluscs: { tags: ["molluscs", "molluscs"], terms: ["mollusc", "mussel", "clam", "oyster", "squid", "octopus"] }
  };

  let selectedProfile = [];
  let currentProduct = null;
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

  function showView(id) {
    document.querySelectorAll(".tab-view").forEach(view => view.classList.toggle("active", view.id === id));
    document.querySelectorAll(".nav-tab").forEach(tab => tab.classList.toggle("active", tab.dataset.view === id));
    if (id !== "tab-scan") stopCamera();
    if (id === "tab-scan" && currentProduct) renderProduct(currentProduct);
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
      pill.textContent = profileNames[key] || key;
      summary.append(pill);
    });
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const next = [...form.querySelectorAll('input[name="profile"]:checked')].map(input => input.value);
    if (!next.length) {
      profileError.hidden = false;
      return;
    }
    profileError.hidden = true;
    selectedProfile = next;
    renderProfileSummary();
    document.querySelector('[data-view="tab-scan"]').disabled = false;
    showView("tab-scan");
  });

  form.addEventListener("change", () => { profileError.hidden = true; });
  $("edit-profile-top").addEventListener("click", () => showView("profile-view"));
  document.querySelectorAll(".nav-tab").forEach(tab => {
    tab.addEventListener("click", () => {
      if (!tab.disabled) showView(tab.dataset.view);
    });
  });

  async function initDetector() {
    if (!("BarcodeDetector" in window)) return;
    try {
      const supported = await BarcodeDetector.getSupportedFormats();
      const formats = ["ean_13", "ean_8", "upc_a", "upc_e", "code_128"]
        .filter(format => supported.includes(format));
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

  function validBarcode(value) {
    return /^\d{8,14}$/.test(String(value || "").trim());
  }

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
      if (detector) scanLoop();
      else startZXingVideo();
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
      const onResult = result => {
        const text = result?.getText?.();
        if (scanActive && text) onBarcode(text);
      };
      if (typeof reader.decodeFromVideoElementContinuously === "function") {
        zxingControls = await reader.decodeFromVideoElementContinuously(video, onResult);
      } else {
        reader.decodeFromVideoElement(video, onResult);
      }
    } catch (_) {
      if (scanActive) setStatus("Barcode scanning could not start. You can still enter the barcode manually.", true);
    }
  }

  async function scanLoop() {
    if (!scanActive || !detector) return;
    if (video.readyState >= HTMLMediaElement.HAVE_ENOUGH_DATA) {
      try {
        const codes = await detector.detect(video);
        if (codes.length) return onBarcode(codes[0].rawValue);
      } catch (_) { /* keep scanning the next frame */ }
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
    } catch (_) {
      setStatus("Could not read that photo. Try a sharper, well-lit barcode image or enter the code manually.", true);
    }
  });

  $("barcode-form").addEventListener("submit", event => {
    event.preventDefault();
    lookupBarcode(barcodeInput.value);
  });

  async function lookupBarcode(value) {
    const code = String(value || "").trim();
    if (!validBarcode(code)) {
      setStatus("Enter a barcode with 8 to 14 digits.", true);
      return;
    }
    stopCamera();
    lookupBtn.disabled = true;
    resultCard.hidden = true;
    setStatus("Looking up this barcode in Open Food Facts…");
    const url = `${API}${encodeURIComponent(code)}.json?fields=${FIELDS}`;
    try {
      const response = await fetch(url, { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(`Open Food Facts returned ${response.status}`);
      const payload = await response.json();
      if (payload.status !== 1 || !payload.product) {
        currentProduct = null;
        setStatus(`Barcode ${code} is not in the Open Food Facts food database. No product assessment was made.`, true);
        return;
      }
      currentProduct = { ...payload.product, code };
      renderProduct(currentProduct);
      setStatus("Product record loaded from Open Food Facts.");
      resultCard.hidden = false;
    } catch (error) {
      setStatus(`Could not reach Open Food Facts: ${error.message}. Check your connection and try again.`, true);
    } finally { lookupBtn.disabled = false; }
  }

  function cleanText(value) {
    if (!value) return "";
    const element = document.createElement("textarea");
    element.innerHTML = String(value);
    return (element.value || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim().toLowerCase();
  }

  function normalizeWords(value) {
    return String(value || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  }

  function wordMatch(text, term) {
    return (` ${normalizeWords(text)} `).includes(` ${normalizeWords(term)} `);
  }

  function profileRule(key) {
    if (key === "condition:celiac") return { tags: ["wheat", "gluten", "barley", "rye"], terms: ["wheat", "gluten", "barley", "rye", "malt"] };
    if (key === "condition:lactose") return { tags: ["milk"], terms: ["lactose", "milk", "milk powder", "whey", "casein"] };
    const allergen = key.split(":")[1];
    return allergenRules[allergen] || null;
  }

  function checkProfile(product, key) {
    const rule = profileRule(key);
    if (!rule) return { type: "unknown", message: "Open Food Facts does not provide a medical suitability rule for this condition. Only the product facts below are shown." };
    const tagsText = [product.allergens, product.allergens_from_ingredients, ...(product.allergens_tags || [])].join(" ").toLowerCase();
    const traceText = [product.traces, ...(product.traces_tags || [])].join(" ").toLowerCase();
    const ingredients = cleanText(`${product.ingredients_text || ""} ${product.ingredients_text_en || ""} ${product.ingredients_text_with_allergens || ""}`);
    const tagHit = rule.tags.some(tag => wordMatch(tagsText, tag) || tagsText.includes(`en:${tag}`));
    const ingredientHit = rule.terms.some(term => wordMatch(ingredients, term));
    const traceHit = rule.tags.some(tag => wordMatch(traceText, tag) || traceText.includes(`en:${tag}`)) || rule.terms.some(term => wordMatch(traceText, term));
    if (key === "condition:lactose" && (tagHit || ingredientHit)) return { type: "review", message: `Milk or lactose-related information appears in the record. Recorded lactose per 100 g: ${nutrient(product, "lactose")}. The amount and your personal tolerance matter; review the package and your clinician's guidance.` };
    if (key === "condition:lactose" && traceHit) return { type: "trace", message: "Open Food Facts records possible milk traces. The record does not establish the lactose amount or your personal tolerance; check the package and follow your clinician's guidance." };
    if (tagHit || ingredientHit) return { type: "conflict", message: `A matching allergen or ingredient is recorded for ${profileNames[key]}. Do not rely on this product as suitable for that profile.` };
    if (traceHit) return { type: "trace", message: `Open Food Facts records a possible trace of a matching allergen for ${profileNames[key]}. Check the current package and get professional allergy guidance.` };
    const hasRelevantData = Boolean(product.ingredients_text || product.ingredients_text_en || product.ingredients_text_with_allergens || product.allergens || product.allergens_tags?.length || product.traces || product.traces_tags?.length);
    if (!hasRelevantData) return { type: "unknown", message: `The product record lacks ingredient or allergen details needed to check ${profileNames[key]}.` };
    if (key === "condition:lactose") return { type: "review", message: `No milk or lactose indicator was found in the available fields. Recorded lactose per 100 g: ${nutrient(product, "lactose")}. This is not confirmation that the product is suitable for you.` };
    return { type: "clear", message: `No matching trigger is recorded in the available product fields for ${profileNames[key]}. Missing or outdated label data can still hide a risk; this is not a safety clearance.` };
  }

  function nutrient(product, name) {
    const n = product.nutriments || {};
    const value = n[`${name}_100g`];
    if (value === null || value === undefined || value === "") return "Not listed";
    return Number.isFinite(Number(value)) && value !== "" ? `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })} g / 100 g` : "Not listed";
  }

  function nutrientLevel(product, name) {
    return product.nutrient_levels?.[name] || "Not listed by Open Food Facts";
  }

  function conditionMessage(product, key) {
    switch (key) {
      case "condition:diabetes":
        return `Open Food Facts nutrition values per 100 g — sugars: ${nutrient(product, "sugars")}; carbohydrates: ${nutrient(product, "carbohydrates")}. Its recorded sugar level is ${nutrientLevel(product, "sugars")}. These values do not determine a safe portion or treatment plan.`;
      case "condition:hypertension":
        return `Open Food Facts nutrition values per 100 g — salt: ${nutrient(product, "salt")}; sodium: ${nutrient(product, "sodium")}. Its recorded salt level is ${nutrientLevel(product, "salt")}. Follow your clinician's individual guidance.`;
      case "condition:kidney":
        return `Open Food Facts values per 100 g — sodium: ${nutrient(product, "sodium")}; potassium: ${nutrient(product, "potassium")}; phosphorus: ${nutrient(product, "phosphorus")}; protein: ${nutrient(product, "proteins")}. Kidney diets are individual; the app cannot classify this product as safe or unsafe.`;
      case "condition:lactose":
        return `Open Food Facts lactose value per 100 g: ${nutrient(product, "lactose")}. The amount and your personal tolerance matter; this app cannot decide whether the product is suitable for you.`;
      case "condition:other":
        return "This condition is not mapped to a product decision. Review the listed ingredients and nutrition with a qualified clinician.";
      default: return "";
    }
  }

  function addResultCard(title, message, type) {
    const card = document.createElement("section");
    card.className = `profile-result ${type}`;
    const heading = document.createElement("h3");
    heading.textContent = title;
    const body = document.createElement("p");
    body.textContent = message;
    card.append(heading, body);
    $("profile-results").append(card);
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

  function renderProduct(product) {
    $("res-title").textContent = product.product_name || "Unnamed product";
    $("res-brand").textContent = [product.brands, product.code].filter(Boolean).join(" • ");
    const image = $("res-image");
    if (product.image_front_url) {
      image.src = product.image_front_url;
      image.hidden = false;
    } else { image.removeAttribute("src"); image.hidden = true; }
    $("off-link").href = `https://world.openfoodfacts.org/product/${encodeURIComponent(product.code)}`;
    $("updated-at").textContent = product.last_modified_t ? `Record updated ${new Date(Number(product.last_modified_t) * 1000).toLocaleDateString()}` : "Update date not listed";

    const results = $("profile-results");
    results.replaceChildren();
    const decisions = selectedProfile.map(key => ({ key, ...(profileRule(key) ? checkProfile(product, key) : { type: "review", message: conditionMessage(product, key) }) }));
    decisions.forEach(item => addResultCard(profileNames[item.key], item.message, item.type));

    const anyConflict = decisions.some(item => item.type === "conflict");
    const anyTrace = decisions.some(item => item.type === "trace");
    const anyUnknown = decisions.some(item => item.type === "unknown");
    const anyReview = decisions.some(item => item.type === "review");
    const overall = $("overall-status");
    overall.className = "overall-status";
    if (anyConflict) {
      overall.classList.add("conflict");
      overall.innerHTML = "<span class=\"status-indicator\">NOT SAFE</span><strong>Potential profile conflict recorded</strong><p>One or more selected triggers appear in this Open Food Facts record. Avoid relying on this product as suitable. Check the current package label.</p>";
    } else if (anyTrace || anyUnknown) {
      overall.classList.add("review");
      overall.innerHTML = "<span class=\"status-indicator\">CHECK FIRST</span><strong>Review required — the record is incomplete or lists possible traces</strong><p>This database result cannot establish that the product is safe. Read the package label and ask the manufacturer or your clinician if uncertain.</p>";
    } else if (anyReview) {
      overall.classList.add("review");
      overall.innerHTML = "<span class=\"status-indicator\">NOT CONFIRMED</span><strong>Health-related nutrition details only</strong><p>Use these recorded values with your personal care plan. This app cannot decide whether the product is medically safe for you.</p>";
    } else {
      overall.classList.add("no-match");
      overall.innerHTML = "<span class=\"status-indicator\">NO MATCH FOUND</span><strong>No selected trigger was found in the available record</strong><p>This is not a safety guarantee. Open Food Facts entries can be incomplete or out of date; check the package.</p>";
    }

    const facts = $("product-facts");
    facts.replaceChildren();
    const heading = document.createElement("h3");
    heading.textContent = "Recorded product facts";
    facts.append(heading);
    const grid = document.createElement("div");
    grid.className = "fact-grid";
    addFact(grid, "Listed allergens", product.allergens || (product.allergens_tags || []).join(", ") || "Not listed");
    addFact(grid, "Listed traces", product.traces || (product.traces_tags || []).join(", ") || "Not listed");
    const selected = selectedProfile;
    if (selected.includes("condition:diabetes")) {
      addFact(grid, "Sugars level (OFF)", nutrientLevel(product, "sugars"));
      addFact(grid, "Carbohydrates / 100 g", nutrient(product, "carbohydrates"));
    }
    if (selected.includes("condition:hypertension")) {
      addFact(grid, "Salt level (OFF)", nutrientLevel(product, "salt"));
      addFact(grid, "Salt / 100 g", nutrient(product, "salt"));
    }
    if (selected.includes("condition:kidney")) {
      addFact(grid, "Potassium / 100 g", nutrient(product, "potassium"));
      addFact(grid, "Phosphorus / 100 g", nutrient(product, "phosphorus"));
      addFact(grid, "Protein / 100 g", nutrient(product, "proteins"));
      addFact(grid, "Sodium / 100 g", nutrient(product, "sodium"));
    }
    facts.append(grid);
    const ingredientLine = document.createElement("p");
    ingredientLine.className = "raw-facts";
    const ingredientText = cleanText(product.ingredients_text_with_allergens || product.ingredients_text_en || product.ingredients_text);
    ingredientLine.textContent = `Ingredients recorded: ${ingredientText || "Not listed"}`;
    facts.append(ingredientLine);
    resultCard.hidden = false;
  }

  // If an existing product is re-evaluated after a profile edit, only its OFF fields are reused.
  window.addEventListener("pagehide", stopCamera);
})();
