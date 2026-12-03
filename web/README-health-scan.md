# Open Food Facts health profile scanner

A separate health-profile page that reuses the FoodGrade scanner styles and barcode workflow. It does not use the original food-grade ML model.

## Open it

From the project root, run `npm start`, then visit `http://127.0.0.1:8000/health.html`. The existing FoodGrade header now includes an **Allergy scan** link to this page.

## Data handling

The selected profile stays in page memory. Only the product barcode is sent to the Open Food Facts API. The app uses the matching product record's ingredient, allergen, trace, nutrient-level, and nutrition fields. It does not use sample-product records or an ML prediction. A missing product or missing field is reported as unknown.

Barcode camera, barcode photo, and manual entry are supported. Ingredient OCR is intentionally left out because it would assess text outside the Open Food Facts product record requested for this alternative.

This is not a medical diagnosis or safety guarantee. A missing match is not proof that a product is safe; check the current package label and follow your clinician's advice.
