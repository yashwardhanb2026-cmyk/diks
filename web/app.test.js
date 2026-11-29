const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadApp(extraGlobals = {}) {
  const source = fs.readFileSync(path.join(__dirname, "app.js"), "utf8");
  const context = {
    console,
    document: { addEventListener() {} },
    window: {},
    localStorage: { getItem: () => "[]" },
    navigator: {},
    alert() {},
    requestAnimationFrame() {},
    ...extraGlobals
  };
  context.window = { ...context.window, ...(extraGlobals.window || {}) };
  vm.createContext(context);
  vm.runInContext(`${source}\nglobalThis.NutriScoreApp = NutriScoreApp; globalThis.analyzeIngredientText = analyzeIngredientText;`, context);
  return context;
}

test("parses total fat and protein from a two-column label row", () => {
  const { NutriScoreApp } = loadApp();
  const app = Object.create(NutriScoreApp.prototype);
  const result = app.parseNutritionFromText([
    "Energy 483 kcal 4%",
    "Added Sugars, g 38.5 13% Total Fat, g 19.5 5% Protein, g 5.2 4%",
    "Saturated Fat, g 9.7 7% Total Sugars, g 38.9",
    "Sodium, mg 430 4%"
  ].join("\n"));

  assert.equal(result.nutrition["energy-kcal_100g"], 483);
  assert.equal(result.nutrition.fat_100g, 19.5);
  assert.equal(result.nutrition.proteins_100g, 5.2);
  assert.equal(result.nutrition.sugars_100g, 38.9);
  assert.equal(result.nutrition["saturated-fat_100g"], 9.7);
  assert.equal(result.nutrition.salt_100g, 1.08);
  assert.equal(result.foundCount, 5);
});

test("parses values on wrapped rows and preserves a printed zero", () => {
  const { NutriScoreApp } = loadApp();
  const app = Object.create(NutriScoreApp.prototype);
  const result = app.parseNutritionFromText([
    "Total Fat, g",
    "19.5 5%",
    "Protein, g",
    "5.2 4%",
    "Total Sugars, g 0"
  ].join("\n"));

  assert.equal(result.nutrition.fat_100g, 19.5);
  assert.equal(result.nutrition.proteins_100g, 5.2);
  assert.equal(result.nutrition.sugars_100g, 0);
  assert.equal(result.foundCount, 2);
});

test("extracts the ingredient list without nutrition and allergen text", () => {
  const { NutriScoreApp } = loadApp();
  const app = Object.create(NutriScoreApp.prototype);
  const ingredients = app.extractIngredientsText(
    "NUTRITION INFORMATION Protein 5.2 g INGREDIENTS: Refined wheat flour, palmolein, invert sugar, emulsifier (322). Allergen Information: Contains wheat."
  );

  assert.equal(ingredients, "Refined wheat flour, palmolein, invert sugar, emulsifier (322).");
});

test("ingredient words never produce a nutrition grade by themselves", () => {
  const { analyzeIngredientText } = loadApp();
  const review = analyzeIngredientText("Ingredients: Sugar");

  assert.equal(review.grade, null);
  assert.deepEqual(Array.from(review.items), ["Sugar"]);
  assert.equal(review.signals[0].label, "Sugar source listed");
  assert.match(review.signals[0].detail, /does not determine a grade/);
  assert.match(review.message, /nutrition panel/);
});

test("ingredient review preserves nested commas and reports neutral label signals", () => {
  const { analyzeIngredientText } = loadApp();
  const review = analyzeIngredientText(
    "Ingredients: Sugar, whole wheat flour, nuts (almonds, cashews), emulsifier (INS 322)"
  );

  assert.equal(review.grade, null);
  assert.deepEqual(Array.from(review.items), [
    "Sugar", "whole wheat flour", "nuts (almonds, cashews)", "emulsifier (INS 322)"
  ]);
  assert.deepEqual(Array.from(review.signals, signal => signal.label), [
    "Sugar source listed",
    "Whole-grain ingredient recognized",
    "Nuts, seeds, or legumes recognized",
    "Additive or processing term listed",
    "Additive code listed"
  ]);
});

test("live scanner uses ZXing's continuous video reader and forwards its result", () => {
  let deliverResult;
  class MockReader {
    decodeFromVideoElementContinuously(video, callback) {
      assert.equal(video.id, "camera-video");
      deliverResult = callback;
    }
  }
  const { NutriScoreApp } = loadApp({ window: { ZXingBrowser: { BrowserMultiFormatReader: MockReader } } });
  const app = Object.create(NutriScoreApp.prototype);
  app.video = { id: "camera-video" };
  app.isScanning = true;
  app.scannerMode = "barcode";
  let detected = null;
  app.onBarcodeDetected = value => { detected = value; };

  app.initZxingReader();
  deliverResult({ getText: () => "0123456789012" }, null, null);

  assert.equal(detected, "0123456789012");
});

test("starting the camera starts continuous barcode scanning", async () => {
  const cameraCalls = [];
  const { NutriScoreApp } = loadApp({
    navigator: {
      mediaDevices: {
        getUserMedia: async constraints => {
          cameraCalls.push(constraints);
          return { getTracks: () => [] };
        }
      }
    },
    window: { ZXingBrowser: { BrowserMultiFormatReader: class {} } }
  });
  const app = Object.create(NutriScoreApp.prototype);
  app.barcodeDetectorReady = Promise.resolve();
  app.barcodeDetector = null;
  app.scannerMode = "barcode";
  app.video = { srcObject: null, play: async () => {} };
  app.cameraStream = null;
  app.isScanning = false;
  app.startCamBtn = { style: {} };
  app.stopCamBtn = { style: {} };
  app.captureOcrBtn = null;
  let continuousScanStarted = false;
  app.initZxingReader = () => { continuousScanStarted = true; };
  app.scanLoop = () => {};

  await app.startCamera();

  assert.equal(app.isScanning, true);
  assert.equal(continuousScanStarted, true);
  assert.equal(cameraCalls[0].video.facingMode.ideal, "environment");
});

test("native detector scan loop automatically forwards a live video barcode", async () => {
  const { NutriScoreApp } = loadApp();
  const app = Object.create(NutriScoreApp.prototype);
  app.isScanning = true;
  app.scannerMode = "barcode";
  app.video = { readyState: 4, HAVE_ENOUGH_DATA: 4 };
  app.barcodeDetector = { detect: async () => [{ rawValue: "0123456789012" }] };
  let detected = null;
  app.onBarcodeDetected = value => { detected = value; };

  await app.scanLoop();

  assert.equal(detected, "0123456789012");
});

test("OCR compares layout variants and keeps the read with the most nutrition fields", async () => {
  const { NutriScoreApp } = loadApp({ window: { Tesseract: {} } });
  const app = Object.create(NutriScoreApp.prototype);
  app.isProcessingOcr = false;
  app.ocrLoadingOverlay = null;
  app.ocrStatusText = null;
  app.createOCRVariants = () => ["upscaled", "high-contrast"];
  let pageMode = null;
  app.getOCRWorker = async () => ({
    setParameters: async ({ tessedit_pageseg_mode }) => { pageMode = tessedit_pageseg_mode; },
    recognize: async () => ({
      data: {
        text: pageMode === "6" ? "Protein, g 5.2" : "Energy 483 kcal\nTotal Fat, g 19.5\nTotal Sugars, g 38.9\nProtein, g 5.2",
        confidence: 70
      }
    })
  });
  let selectedText = null;
  app.processOCRResult = text => { selectedText = text; };

  await app.runOCRFromCanvas({ width: 1200, height: 1600 });

  assert.match(selectedText, /Total Fat, g 19\.5/);
  assert.match(selectedText, /Protein, g 5\.2/);
  assert.equal(app.isProcessingOcr, false);
});

test("OCR preprocessing upscales small labels and creates a contrast variant", () => {
  const canvases = [];
  const filters = [];
  const { NutriScoreApp } = loadApp({
    document: {
      addEventListener() {},
      createElement: () => {
        const canvas = {
          width: 0,
          height: 0,
          filter: "",
          getContext: () => ({
            set filter(value) { filters.push(value); },
            drawImage() {},
          })
        };
        canvases.push(canvas);
        return canvas;
      }
    }
  });
  const app = Object.create(NutriScoreApp.prototype);
  const [upscaled, enhanced] = app.createOCRVariants({ width: 1200, height: 1600 });

  assert.equal(upscaled.width, 1950);
  assert.equal(upscaled.height, 2600);
  assert.equal(enhanced.width, 1950);
  assert.equal(canvases.length, 2);
  assert.ok(filters.includes("grayscale(1) contrast(1.55) brightness(1.08)"));
});
