"""Tune the numeric grade model on the included PackSense India snapshot.

Run: python train_packsense.py
The saved numeric artifact replaces models/xgb_nutrition.joblib.
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import RandomizedSearchCV, StratifiedKFold, train_test_split
from sklearn.utils.class_weight import compute_sample_weight
from export_mobile import export_xgb, mirror_xgb

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "packsense-india.csv"
MODEL_PATH = ROOT / "models" / "xgb_nutrition.joblib"
MOBILE_MODEL_PATH = ROOT / "mobile_app" / "assets" / "ml" / "xgb_nutrition.json"
WEB_MODEL_PATHS = [ROOT / "web" / "xgb-model.js",
                   ROOT / "android" / "app" / "src" / "main" / "assets" / "www" / "xgb-model.js"]
SEED = 2026
GRADES = list("abcde")
FEATURES = ["energy-kcal_100g", "sugars_100g", "saturated-fat_100g",
            "salt_100g", "fiber_100g", "proteins_100g"]
SOURCE_COLUMNS = ["code", "product_name", "nutrition_per", "nutrition_preparation",
                  "nutriscore_grade", "energy_kcal", "sugars", "saturated_fat",
                  "salt", "fiber", "proteins", "open_error_flags"]


def load_training_rows() -> pd.DataFrame:
    if not DATA_PATH.is_file():
        raise FileNotFoundError(f"PackSense dataset not found: {DATA_PATH}")
    data = pd.read_csv(DATA_PATH, usecols=SOURCE_COLUMNS, dtype={"code": "string"},
                       low_memory=False)
    data = data[
        data["nutrition_per"].eq("100g")
        & data["nutrition_preparation"].ne("prepared")
        & data["nutriscore_grade"].isin(GRADES)
        & data["open_error_flags"].eq(0)
    ].copy()
    data = data.rename(columns={
        "energy_kcal": "energy-kcal_100g", "sugars": "sugars_100g",
        "saturated_fat": "saturated-fat_100g", "salt": "salt_100g",
        "fiber": "fiber_100g", "proteins": "proteins_100g",
    })
    for feature in FEATURES:
        data[feature] = pd.to_numeric(data[feature], errors="coerce")
    data.loc[~data[FEATURES[0]].between(0, 900), FEATURES[0]] = np.nan
    for feature in FEATURES[1:]:
        data.loc[~data[feature].between(0, 100), feature] = np.nan
    data = data[data[FEATURES].notna().sum(axis=1) >= 4]
    data = data.drop_duplicates("code").reset_index(drop=True)
    data["grade"] = data["nutriscore_grade"].str.upper()
    data["target"] = data["grade"].map({grade.upper(): i for i, grade in enumerate(GRADES)})
    if data["target"].nunique() != len(GRADES):
        raise ValueError("Training data must contain eligible examples for all five grades A–E.")
    return data


def main() -> None:
    data = load_training_rows()
    train, test = train_test_split(data, test_size=0.2, random_state=SEED,
                                  stratify=data["target"])
    x_train, x_test = train[FEATURES], test[FEATURES]
    y_train, y_test = train["target"], test["target"]
    weights = compute_sample_weight(class_weight="balanced", y=y_train)
    estimator = xgb.XGBClassifier(
        objective="multi:softprob", eval_metric="mlogloss", tree_method="hist",
        n_jobs=-1, random_state=SEED,
    )
    search = RandomizedSearchCV(
        estimator,
        param_distributions={
            "n_estimators": [100, 180, 260, 360],
            "max_depth": [2, 3, 4],
            "learning_rate": [0.025, 0.04, 0.06, 0.08],
            "min_child_weight": [2, 4, 7],
            "subsample": [0.75, 0.9, 1.0],
            "colsample_bytree": [0.75, 0.9, 1.0],
            "reg_lambda": [2.0, 5.0, 10.0],
        },
        n_iter=12,
        scoring="f1_macro",
        cv=StratifiedKFold(n_splits=3, shuffle=True, random_state=SEED),
        n_jobs=1,
        random_state=SEED,
        refit=True,
    )
    search.fit(x_train, y_train, sample_weight=weights)
    model = search.best_estimator_
    predicted = model.predict(x_test)
    probability = model.predict_proba(x_test)
    mobile_model = export_xgb(model, MOBILE_MODEL_PATH)
    export_rows = x_test.sample(n=min(10, len(x_test)), random_state=SEED)
    reference_probs = model.predict_proba(export_rows)
    mirrored_probs = np.asarray([
        mirror_xgb(mobile_model, [None if pd.isna(value) else value for value in row])
        for row in export_rows.to_numpy()
    ])
    export_error = float(np.abs(reference_probs - mirrored_probs).max())
    model_script = "globalThis.NUTRISCORE_XGB = " + json.dumps(mobile_model, separators=(",", ":")) + ";\n"
    for path in WEB_MODEL_PATHS:
        path.write_text(model_script, encoding="utf-8")
    accuracy = accuracy_score(y_test, predicted)
    macro_f1 = f1_score(y_test, predicted, average="macro")
    within_one = float(np.mean(np.abs(y_test.to_numpy() - predicted) <= 1))

    print(f"Eligible PackSense rows: {len(data):,}")
    print(f"Train/test rows: {len(train):,}/{len(test):,}")
    print("Grade counts:", data["grade"].value_counts().sort_index().to_dict())
    print("Best CV macro F1:", round(search.best_score_, 4))
    print("Selected parameters:", json.dumps(search.best_params_, sort_keys=True))
    print(f"Held-out accuracy: {accuracy:.4f}; macro F1: {macro_f1:.4f}; within one grade: {within_one:.4f}")
    print(f"Offline export parity max probability difference: {export_error:.8f}")
    print(classification_report(y_test, predicted, labels=range(5), target_names=[g.upper() for g in GRADES],
                                zero_division=0))

    random_positions = test.sample(n=10, random_state=SEED).index
    test_positions = {index: position for position, index in enumerate(test.index)}
    print("Ten seeded random held-out product checks (predicted vs source grade):")
    for index in random_positions:
        position = test_positions[index]
        row = test.loc[index]
        actual = GRADES[int(y_test.loc[index])].upper()
        prediction = GRADES[int(predicted[position])].upper()
        confidence = float(probability[position].max())
        print(f"{row['code']} | {row['product_name'] or 'Unnamed product'} | "
              f"expected {actual}, predicted {prediction}, confidence {confidence:.1%}, "
              f"{'PASS' if actual == prediction else 'MISMATCH'}")

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODEL_PATH)
    print(f"Saved PackSense-tuned numeric model: {MODEL_PATH}")
    print(f"Saved Flutter/mobile model: {MOBILE_MODEL_PATH}")
    for path in WEB_MODEL_PATHS:
        print(f"Saved offline scanner model: {path}")


if __name__ == "__main__":
    main()
