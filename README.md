# Food Grade Scanner (Nutri-Score A–E predictor)

Scan or photograph a food label and get an **A–E grade** (A = best, E = worst), like the Nutri-Score system used in Europe.
Machine-learning models trained on the [Open Food Facts](https://world.openfoodfacts.org/data) database predict the grade for products that have no official grade.
Everything runs **on your own device**, no internet needed after setup.

## How it works

1. **OCR** (RapidOCR) reads the nutrition table and ingredients from a photo of the label.
2. You can **correct** any value the OCR got wrong.
3. A trained model predicts the grade:
   - nutrition values available → **XGBoost** (or hybrid XGBoost + ingredients)
   - only ingredients available → **TF-IDF + Logistic Regression**
4. **SHAP** shows which nutrients pushed the grade up or down.

The reusable Python domain and orchestration code is in `foodgrade/`. `FoodProduct` owns
validated product data, `NutritionFacts` keeps label basis explicit, scanner adapters
produce OCR parse results, and `GradePipeline` picks a compatible trained predictor.
The pipeline reports the selected model's explanation with the grade; it never invents
a grade if the required trained artifact is missing.

For a file-by-file walkthrough of each OOP pillar, start with [`OOP_GUIDE.md`](OOP_GUIDE.md).
For a short, runnable polymorphism and operator-overloading example and a separate scanner demo, see [`polymorphsim.py`](polymorphsim.py) and [`scan_simple.py`](scan_simple.py). These are educational examples; the application's trained-model grading flow remains in `foodgrade/`.

### OOP design

- **Encapsulation:** nutrient values, product metadata, raw OCR text, and prediction
  probabilities are validated and exposed through controlled properties or read-only views.
- **Abstraction:** `BaseGradePredictor` and `BaseLabelScanner` define abstract contracts.
- **Inheritance:** numeric, text, and explanation mixins share `BaseComponent`.
- **Polymorphism:** each predictor implements `predict` and `explain`; the pipeline and
  reporter use those interfaces by capability, so compatible custom implementations work.
- **Diamond inheritance:** `HybridGradePredictor` combines the numeric, text, and
  explanation mixins. Cooperative `super()` follows Python's C3 method resolution order,
  so the shared `BaseComponent` initializer runs once.

Models compared in `train.py`: TF-IDF + Logistic Regression (baseline), XGBoost (nutrition), Hybrid XGBoost (nutrition + ingredients). `distilbert.py` adds a fine-tuned DistilBERT on ingredients only.

## 📱 Android Mobile App & APK Download

Download the APK directly to your phone from **[GitHub Releases](https://github.com/yashwardhanb2026-cmyk/oop-project/releases)**:
* **Download APK v1.0.1:** [`NutriScore-v1.0.1.apk`](https://github.com/yashwardhanb2026-cmyk/oop-project/releases/download/v1.0.1/NutriScore-v1.0.1.apk)

### Mobile App Highlights
* **100% Offline On-Device ML:** Runs calibrated XGBoost trees and TF-IDF NLP models on your phone with zero network lag.
* **Camera Barcode & Label Scanner:** Instant hardware-accelerated scanning.
* **Interactive What-If Tuner:** Drag sliders for Energy, Sugars, Sat Fat, Salt, Fiber, and Protein to see grades change in real time.
* **Ingredients NLP:** Predicts grades from raw text and highlights whole vs ultra-processed ingredients.

## Project structure

| File / Folder | What it does |
|---|---|
| `android/` | Android native project (compile with Gradle into an APK) |
| `.github/workflows/build-apk.yml` | GitHub Actions CI/CD to build & release the versioned Android APK automatically |
| `web/` | Standalone PWA & mobile web application |
| `mobile_app/` | Flutter evaluators & compact model JSON assets |
| `export_mobile.py` | Exports calibrated compact ML models for mobile |
| `train.py` | Loads Open Food Facts plus eligible PackSense India nutrition rows, then trains and compares models |
| `train_packsense.py` | Tunes the numeric model on PackSense India, exports it to offline scanners, and prints 10 random product checks |
| `foodgrade/` | Validated domain, OCR, predictor hierarchy, pipeline, and reporter |
| `polymorphsim.py` | Small rule-based example showing predictor polymorphism and Python operator overloading |
| `scan_simple.py` | Standalone barcode/photo/webcam demo using the example predictors |
| `predict.py` | Backward-compatible `predict_grade()` function and CLI |
| `desktop_gui.py` | Desktop GUI (photo or webcam → OCR → grade) |
| `distilbert.py` | Fine-tunes DistilBERT on ingredient text |

## Install

Needs **Python 3.10 or newer**.

```bash
git clone https://github.com/yashwardhanb2026-cmyk/oop-project.git
cd oop-project

python -m venv .venv
# Windows:  .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate

pip install -r requirements.txt
```

Linux only: if the GUI says Tkinter is missing, run `sudo apt install python3-tk`.

## Step 1: Get the data

Download the Open Food Facts CSV (a few GB) and put it in the project folder, **without unzipping**:

https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz

The file name must be `en.openfoodfacts.org.products.csv.gz`.

## Step 2: Train the models

```bash
python train.py
```

This creates:
- `models/` the saved models (used by the app)
- `results.csv` the model comparison table
- `confusion_matrix.png` and `shap_importance.png`
- `clean_data.csv.gz` the cleaned dataset (used by `distilbert.py`)

Short on RAM? Lower `SAMPLE` at the top of `train.py` (for example `100_000`).

## Step 3: Run the app

```bash
python desktop_gui.py
```

1. Click **Open photo** (or **Capture from webcam**, press SPACE to take the picture).
2. Confirm the label basis, enter serving size if needed, and correct OCR values.
3. Click **Get grade**. Per-100-ml labels are not converted to mass without a beverage-specific model or density.

Run the dependency-free domain, parser, pipeline, and MRO checks with:

```bash
python -m unittest discover -s tests -v
```

Test the model without the GUI:

```bash
python predict.py
```

## Optional: DistilBERT (ingredients only)

Upload `distilbert.py` and `clean_data.csv.gz` to Google Colab with a GPU, then:

```bash
pip install transformers accelerate scikit-learn pandas torch
python distilbert.py
```

## Optional: web page

Open `web/index.html` through a local server (the camera needs localhost or https):

```bash
cd web
python -m http.server 8000
```

Then open http://localhost:8000. It looks up the official Nutri-Score by barcode and needs internet.

## Limitations

- Ingredient lists have no quantities, so the ingredients-only model is less exact (neighbouring grades like B and C get confused). The nutrition model is much more accurate.
- Nutri-Score was designed for European diets and may grade some Indian foods (ghee, dal, paneer) unfairly.
- OCR can struggle with glare, tiny print, folds, curved surfaces, or multiple nutrition columns. Check parsed values and warnings before grading.
- Grade quality depends on the dataset and trained model artifact. The current checked-out project has no `models/` artifacts; train with the documented dataset before running real inference.
- Grades are predictions, not official Nutri-Score ratings.

## Data

[Open Food Facts](https://world.openfoodfacts.org/), licensed under the Open Database License (ODbL).

The included [`data/packsense-india.csv`](data/packsense-india.csv) is a PackSense India snapshot derived from Open Food Facts. `train.py` adds eligible rows to **numeric model training only**. Run `python train_packsense.py` to tune the numeric model directly on this snapshot with class-balanced weights, stratified cross-validation, a held-out evaluation set, and ten seeded random product checks. It exports the trained weights to the Python numeric model and offline web/Android scanners. Training uses only records with a known A–E Nutri-Score, no open error-level flags, explicit per-100-g basis, and at least four usable nutrient values. Per-100-ml and unspecified-basis values are excluded to avoid mixing units. The file contains no ingredient text, so it cannot train the ingredient NLP or hybrid models. See [`data/README.md`](data/README.md) for attribution and the beverage coverage limitation.
