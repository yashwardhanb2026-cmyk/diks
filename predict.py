"""Compatibility API and command-line entry point for food grade inference."""
from __future__ import annotations

import argparse
import json
from typing import Any

from foodgrade import FoodProduct, GradePipeline, NutritionFacts


def predict_grade(nutrition: dict | None = None, ingredients: str | None = None, **options: Any) -> dict:
    """Grade a product with available trained models; raises a clear error if absent."""
    pipeline_options = {key: options.pop(key) for key in tuple(options) if key in {"basis", "serving_size_g", "name", "barcode", "brand"}}
    prediction = GradePipeline().predict(nutrition=nutrition or {}, ingredients=ingredients or "", **pipeline_options, **options)
    return prediction.as_dict()


def handler(request=None, response=None):
    return {"status": "ok", "app": "NutriScore ML Web"}


app = handler
application = handler


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Predict A–E food grade from nutrition and/or ingredients.")
    parser.add_argument("--nutrition", help="JSON mapping of per-100 g nutrient fields")
    parser.add_argument("--ingredients", default="", help="Ingredient list text")
    args = parser.parse_args()
    nutrition = json.loads(args.nutrition) if args.nutrition else {}
    print(json.dumps(predict_grade(nutrition=nutrition, ingredients=args.ingredients), indent=2))
