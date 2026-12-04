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
    "condition:prediabetes": "Prediabetes",
    "condition:triglycerides": "High triglycerides",
    "condition:hypertension": "High blood pressure",
    "condition:heart": "Heart condition",
    "condition:cholesterol": "High cholesterol",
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
    if (key === "condition:lactose") {
      const amount = product.nutriments?.lactose_100g;
      const amountIsListed = amount !== null && amount !== undefined && amount !== "" && Number.isFinite(Number(amount));
      if (traceHit) return { type: "trace", message: "Possible milk traces are listed; check the package." };
      if (tagHit || ingredientHit) return { type: "conflict", message: `Milk or a milk ingredient is listed; lactose is ${nutrient(product, "lactose")} per 100 g.` };
      if (!hasIngredientData(product)) return { type: "unknown", message: "Ingredient and allergen details are missing." };
      if (amountIsListed && Number(amount) === 0) return { type: "clear", message: "No milk trigger was found and listed lactose is 0 g per 100 g." };
      return { type: "unknown", message: `Lactose amount is ${nutrient(product, "lactose")} per 100 g, so this record cannot verify it.` };
    }
    if (tagHit || ingredientHit) return { type: "conflict", message: `${profileNames[key]} trigger appears in the recorded ingredients or allergens.` };
    if (traceHit) return { type: "trace", message: `Possible ${profileNames[key]} trigger is listed under traces.` };
    if (!hasIngredientData(product)) return { type: "unknown", message: "Ingredient and allergen details are missing." };
    return { type: "clear", message: `No ${profileNames[key]} trigger appears in the listed ingredients or allergens.` };
  }

  function hasIngredientData(product) {
    return Boolean(product.ingredients_text || product.ingredients_text_en || product.ingredients_text_with_allergens || product.allergens || product.allergens_from_ingredients || product.allergens_tags?.length || product.traces || product.traces_tags?.length);
  }

  function nutrient(product, name) {
    const n = product.nutriments || {};
    const value = n[`${name}_100g`];
    if (value === null || value === undefined || value === "") return "Not listed";
    const unit = name === "energy-kcal" ? "kcal" : name === "cholesterol" ? "mg" : "g";
    return Number.isFinite(Number(value)) ? `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })} ${unit} / 100 g` : "Not listed";
  }

  function nutrientLevel(product, name) {
    return product.nutrient_levels?.[name] || "Not listed by Open Food Facts";
  }

  function checkCondition(product, key) {
    const singleLevel = (name, label) => {
      const level = nutrientLevel(product, name).toLowerCase();
      if (level === "low") return { type: "clear", message: `${label} level is listed as low; ${label.toLowerCase()} is ${nutrient(product, name)}.` };
      return { type: "review", message: `${label} level is ${level}; ${label.toLowerCase()} is ${nutrient(product, name)}.` };
    };
    if (["condition:diabetes", "condition:prediabetes", "condition:triglycerides"].includes(key)) {
      return singleLevel("sugars", "Sugar");
    }
    if (key === "condition:hypertension") return singleLevel("salt", "Salt");
    if (key === "condition:cholesterol") return singleLevel("saturated-fat", "Saturated fat");
    if (key === "condition:heart") {
      const salt = nutrientLevel(product, "salt").toLowerCase();
      const satFat = nutrientLevel(product, "saturated-fat").toLowerCase();
      if (salt === "low" && satFat === "low") return { type: "clear", message: "Salt and saturated-fat levels are both listed as low." };
      return { type: "review", message: `Salt is ${salt} and saturated fat is ${satFat}.` };
    }
    if (key === "condition:kidney") return { type: "review", message: `Kidney limits vary; recorded values per 100 g are potassium ${nutrient(product, "potassium")}, phosphorus ${nutrient(product, "phosphorus")}, sodium ${nutrient(product, "sodium")}, and protein ${nutrient(product, "proteins")}.` };
    if (key === "condition:other") return { type: "review", message: "This condition has no matching rule in this checker." };
    return null;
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

    const decisions = selectedProfile.map(key => {
      const result = profileRule(key) ? checkProfile(product, key) : checkCondition(product, key);
      return { key, ...(result || { type: "review", message: "No matching check is available for this selection." }) };
    });

    const unsafe = decisions.some(item => item.type !== "clear");
    const overall = $("overall-status");
    overall.className = "overall-status";
    overall.classList.add(unsafe ? "conflict" : "no-match");
    const indicator = document.createElement("span");
    indicator.className = "status-indicator";
    indicator.textContent = unsafe ? "UNSAFE" : "SAFE";
    const explanation = document.createElement("p");
    const reasons = decisions.filter(item => item.type !== "clear").map(item => `${profileNames[item.key]}: ${item.message}`);
    explanation.textContent = unsafe
      ? reasons.slice(0, 3).join(" ") + (reasons.length > 3 ? ` ${reasons.length - 3} more selected checks need review.` : "")
      : "No selected trigger was found in the available Open Food Facts fields.";
    overall.replaceChildren(indicator, explanation);

    const facts = $("product-facts");
    facts.replaceChildren();
    const heading = document.createElement("h3");
    heading.textContent = "Recorded product facts";
    facts.append(heading);
    const grid = document.createElement("div");
    grid.className = "fact-grid";
    addFact(grid, "Listed allergens", product.allergens || (product.allergens_tags || []).join(", ") || "Not listed");
    addFact(grid, "Listed traces", product.traces || (product.traces_tags || []).join(", ") || "Not listed");
    const nutritionRows = new Map([
      ["Energy", "energy-kcal"], ["Protein", "proteins"], ["Carbohydrates", "carbohydrates"],
      ["Sugars", "sugars"], ["Fat", "fat"], ["Saturated fat", "saturated-fat"],
      ["Fibre", "fiber"], ["Salt", "salt"]
    ]);
    if (selectedProfile.includes("condition:heart") || selectedProfile.includes("condition:kidney")) nutritionRows.set("Sodium", "sodium");
    if (selectedProfile.includes("condition:kidney")) {
      nutritionRows.set("Potassium", "potassium");
      nutritionRows.set("Phosphorus", "phosphorus");
    }
    if (selectedProfile.includes("condition:cholesterol")) nutritionRows.set("Cholesterol", "cholesterol");
    if (selectedProfile.includes("condition:lactose")) nutritionRows.set("Lactose", "lactose");
    nutritionRows.forEach((key, label) => addFact(grid, `${label} / 100 g`, nutrient(product, key)));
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

