# FoodGrade Care - Open Food Facts profile checker

This is a separate web alternative based on the existing FoodGrade scanner interface. The original scanner stylesheet and browser scanning controls are reused. Barcode lookup and all profile assessment rules run in Python (`foodgrade_logic.py`); the small `app.js` file only handles browser camera controls and displays the response. The app has no model files, model requests, sample products, or locally cached classifications.

## Run locally

1. Install Python 3.10 or newer.
2. Open a terminal in this folder.
3. Run `python server.py`.
4. Open http://127.0.0.1:8010.
5. Choose your profile, then scan a barcode with the camera, upload a barcode photo, or enter the digits.

Camera access works on localhost or a secure HTTPS page. The page needs internet access for Open Food Facts and for the ZXing fallback used in browsers without the built-in BarcodeDetector API.

## Data use

The selected profile is sent to this app's Python checker for the scan and is not stored by the app. Only the barcode is sent to the Open Food Facts product API. The app uses recorded ingredients, allergens, traces, nutrient levels, and nutrients. Ingredient matching uses allergen tags and common English terms, so translated or incomplete entries can be missed. It does not reuse the previous ML model or invent results for products not in the database. No OCR fallback is provided because that would assess label text outside the requested Open Food Facts product record.

## Safety limits

A matching allergen or trace is surfaced as a potential conflict. A missing match is not called safe. Open Food Facts is community-contributed and entries can be incomplete or stale. This tool is not a medical device or diagnosis; always check the current package and follow your clinician's instructions.
