# PackSense India dataset

`packsense-india.csv` is the PackSense India product catalogue snapshot dated 2026-11-03. It contains 25,209 barcode-keyed product records and is derived from Open Food Facts.

## How training uses it

`train.py` uses eligible rows as additional numeric-model training data. `train_packsense.py` can tune a numeric model directly on the dataset using class-balanced weights, stratified cross-validation, and a held-out test split. A row is eligible only if it has a valid A–E Nutri-Score, zero open error-level flags, an explicit `nutrition_per=100g` basis, is not marked as prepared nutrition, and has at least four valid nutrition features. This prevents mixing per-100-ml, serving, or unknown-basis values into the model's per-100-g feature space. Rows with barcodes already present in the sampled ingredient-bearing training/evaluation set are skipped when `train.py` combines sources.

The dataset has **no ingredient text**, so it does not add training examples to the ingredients-only or hybrid model. Its source is Open Food Facts community data and may contain missing, inaccurate, outdated, or non-food records. Nutri-Score labels are inherited source labels, not independently verified ground truth. The snapshot is not a beverage-only training set.

The quality-filtered file has only 292 beverage records with per-100-g values (one grade A) and 156 with per-100-ml values (one grade A). Both beverage subsets are too sparse and imbalanced to claim a reliable beverage-specific five-grade model. The trained model therefore remains a general per-100-g product model; it must not be used to score per-100-ml labels without a properly trained volume-basis model and more beverage examples.

## Attribution and licence

Contains data from Open Food Facts, via PackSense. Database: [Open Database License 1.0 (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/); individual contents: Database Contents License. Attribute Open Food Facts and PackSense when redistributing. A publicly shared adapted database must comply with ODbL share-alike terms.

Source: [PackSense India catalogue](https://huggingface.co/datasets/PackSense/packsense-india), release dated 2026-11-03.
