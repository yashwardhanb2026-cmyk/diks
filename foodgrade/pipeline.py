"""Orchestration and presentation adapters for label-to-grade workflows."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .domain import FoodProduct, NutritionFacts
from .errors import MissingProductDataError, ModelNotReadyError
from .predictors import HybridGradePredictor, IngredientNLPPredictor, NutritionXGBPredictor, _ready
from .scanning import BaseLabelScanner


class GradePipeline:
    """Select an available predictor by capabilities, allowing duck-typed plugins.

    PILLAR: POLYMORPHISM — the pipeline calls predict/explain on any compatible
    implementation, without branching on concrete predictor classes.
    """
    def __init__(self, *, numeric: Any = None, text: Any = None, hybrid: Any = None) -> None:
        self.numeric = numeric or NutritionXGBPredictor()
        self.text = text or IngredientNLPPredictor()
        self.hybrid = hybrid or HybridGradePredictor()

    def predict(self, product: FoodProduct | None = None, *, nutrition: Mapping[str, Any] | None = None,
                ingredients: str = "", name: str = "Unknown product", barcode: str | None = None,
                brand: str = "", raw_ocr_text: str = "", basis: str = "per_100g",
                serving_size_g: float | None = None, **options: Any):
        if product is None:
            facts = NutritionFacts.from_mapping(nutrition, basis=basis, serving_size_g=serving_size_g)
            product = FoodProduct(name=name, barcode=barcode, brand=brand, ingredients=ingredients,
                                  nutrition=facts, raw_ocr_text=raw_ocr_text)
        numeric_ok = product.nutrition.available_feature_count >= 4
        text_ok = len(product.ingredients.strip()) >= 10
        if numeric_ok and text_ok and _ready(self.hybrid):
            predictor = self.hybrid
        elif numeric_ok and _ready(self.numeric):
            predictor = self.numeric
        elif text_ok and _ready(self.text):
            predictor = self.text
        elif numeric_ok or text_ok:
            required = "hybrid, numeric, or text" if numeric_ok and text_ok else "numeric" if numeric_ok else "text"
            raise ModelNotReadyError(f"No trained {required} model is available. Run train.py or provide its model artifact.")
        else:
            raise MissingProductDataError("Provide at least four nutrition values per 100 g or a readable ingredient list.")
        prediction = predictor.predict(product, **options)
        explain = getattr(predictor, "explain", None)
        if callable(explain):
            reasons = explain(product, prediction)
            if reasons:
                from dataclasses import replace
                prediction = replace(prediction, reasons=tuple(reasons))
        return prediction


class ConsoleReporter:
    def render(self, prediction: Any) -> str:
        return f"Grade {prediction.grade} ({prediction.confidence:.0%}) — {prediction.method}\n" + "\n".join(prediction.reasons)


class ScannerController:
    def __init__(self, scanner: BaseLabelScanner, pipeline: GradePipeline, reporter: Any = None) -> None:
        self.scanner, self.pipeline, self.reporter = scanner, pipeline, reporter

    def process_image(self, image_path: str, *, name: str = "Unknown product", barcode: str | None = None,
                      brand: str = "", basis: str = "auto", serving_size_g: float | None = None,
                      reporter: Any = None):
        parsed = self.scanner.scan_image(image_path, basis=basis, serving_size_g=serving_size_g)
        product = FoodProduct(name=name, barcode=barcode, brand=brand, ingredients=parsed.ingredients,
                              nutrition=parsed.nutrition, raw_ocr_text=parsed.raw_text)
        result = self.pipeline.predict(product)
        output = reporter or self.reporter
        if output is not None:
            render = getattr(output, "render", None)
            if not callable(render):
                raise TypeError("Reporter must provide render(prediction).")
            return render(result)
        return result

    def grade_product(self, product: FoodProduct, **options: Any):
        return self.pipeline.predict(product, **options)
