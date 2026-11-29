"""Lazy model adapters and OOP predictor hierarchy.

The numeric, text, and explanation mixins share BaseComponent. Cooperative
super() and Python's C3 MRO initialize that common base once in the hybrid.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from .domain import FoodProduct, GradePrediction, GRADE_LABELS, NUTRITION_FEATURES
from .errors import MissingProductDataError, ModelNotReadyError


# PILLAR: INHERITANCE
# Common model loading/readiness state is reused by the predictor hierarchy.
class BaseComponent:
    def __init__(self, model_path: str | Path | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._model_path = Path(model_path) if model_path else None
        self._model: Any = None
        self._load_error: Exception | None = None
        if self._model_path is not None:
            try:
                import joblib
                self._model = joblib.load(self._model_path)
            except Exception as exc:
                self._load_error = exc

    @property
    def is_ready(self) -> bool:
        return self._model is not None

    def _require_model(self) -> Any:
        if self._model is None:
            path = str(self._model_path or "the configured model")
            detail = f" ({self._load_error})" if self._load_error else ""
            raise ModelNotReadyError(f"Model is unavailable at {path}{detail}. Train/export the model before grading.")
        return self._model


# PILLAR: ABSTRACTION
# Concrete predictors must implement both operations before they can be created.
class BaseGradePredictor(BaseComponent, ABC):
    @abstractmethod
    def predict(self, product: FoodProduct, **options: Any) -> GradePrediction: ...

    @abstractmethod
    def explain(self, product: FoodProduct, prediction: GradePrediction | None = None) -> tuple[str, ...]: ...


# PILLAR: INHERITANCE
# Mixins provide reusable feature preparation, not standalone grade logic.
class NumericFeatureMixin(BaseComponent):
    def numeric_row(self, product: FoodProduct) -> tuple[list[float], int]:
        values = product.nutrition.to_mapping()
        row = [float(values[name]) if values[name] is not None else float("nan") for name in values]
        count = sum(value == value for value in row)
        if count < 4:
            raise MissingProductDataError("Nutrition grading needs at least four usable values per 100 g.")
        return row, count


class TextFeatureMixin(BaseComponent):
    @staticmethod
    def ingredient_text(product: FoodProduct) -> str:
        text = " ".join(product.ingredients.lower().split())
        if len(text) < 10:
            raise MissingProductDataError("Provide a readable ingredient list (at least 10 characters).")
        return text


class ExplainableMixin(BaseComponent):
    def explain(self, product: FoodProduct, prediction: GradePrediction | None = None) -> tuple[str, ...]:
        del product, prediction
        return ("Feature-level explanation is unavailable for this model artifact.",)


def _prediction(model: Any, x: Any, method: str) -> GradePrediction:
    probabilities = model.predict_proba(x)[0]
    if hasattr(probabilities, "tolist"):
        probabilities = probabilities.tolist()
    classes = getattr(model, "classes_", range(len(probabilities)))
    labels = {}
    for cls, prob in zip(classes, probabilities):
        if isinstance(cls, str) and cls.upper() in GRADE_LABELS:
            label = cls.upper()
        else:
            try:
                label = GRADE_LABELS[int(cls)]
            except (ValueError, TypeError, IndexError):
                continue
        labels[label] = float(prob)
    if not labels:
        raise ModelNotReadyError("Model returned no recognizable A–E grade classes; retrain/export it with grade labels.")
    best = max(labels, key=labels.get)
    return GradePrediction(best, labels[best], labels, method)


# PILLAR: POLYMORPHISM
# This class supplies the nutrition-specific implementation of predict/explain.
class NutritionXGBPredictor(NumericFeatureMixin, ExplainableMixin, BaseGradePredictor):
    def __init__(self, model_path: str | Path = "models/xgb_nutrition.joblib", **kwargs: Any) -> None:
        super().__init__(model_path=model_path, **kwargs)

    def predict(self, product: FoodProduct, **options: Any) -> GradePrediction:
        del options
        row, _ = self.numeric_row(product)
        try:
            import pandas as pd
            x = pd.DataFrame([row], columns=NUTRITION_FEATURES, dtype=float)
        except ImportError:
            x = [row]
        return _prediction(self._require_model(), x, "xgboost (nutrition)")

    def explain(self, product: FoodProduct, prediction: GradePrediction | None = None) -> tuple[str, ...]:
        del prediction
        row, _ = self.numeric_row(product)
        try:
            import shap
            import numpy as np
            model = self._require_model()
            values = shap.TreeExplainer(model).shap_values(np.asarray([row], dtype=float))
            index = GRADE_LABELS.index(self.predict(product).grade)
            values = values[index][0] if isinstance(values, list) else values[0, :, index]
            names = ("energy", "sugars", "saturated fat", "salt", "fiber", "protein")
            order = np.argsort(-np.abs(values))[:3]
            return tuple(f"{names[i]} contribution {values[i]:+.3g}" for i in order)
        except Exception as exc:
            return (f"Numeric explanation unavailable: {exc}",)


# PILLAR: POLYMORPHISM
# Same predictor contract, implemented with ingredient text features.
class IngredientNLPPredictor(TextFeatureMixin, BaseGradePredictor):
    def __init__(self, model_path: str | Path = "models/text_model.joblib", **kwargs: Any) -> None:
        super().__init__(model_path=model_path, **kwargs)

    def predict(self, product: FoodProduct, **options: Any) -> GradePrediction:
        del options
        artifact = self._require_model()
        text = self.ingredient_text(product)
        try:
            x = artifact["tfidf"].transform([text])
            model = artifact["logreg"]
        except (KeyError, TypeError) as exc:
            raise ModelNotReadyError("Text artifact must contain 'tfidf' and 'logreg'.") from exc
        return _prediction(model, x, "tf-idf + logistic regression (ingredients)")

    def explain(self, product: FoodProduct, prediction: GradePrediction | None = None) -> tuple[str, ...]:
        del prediction
        artifact = self._require_model()
        try:
            vectorizer = artifact["tfidf"]
            terms = vectorizer.transform([self.ingredient_text(product)])
            names = vectorizer.get_feature_names_out()
            indices = terms.nonzero()[1][:8]
            return tuple(f"Ingredient term: {names[i]}" for i in indices) or ("No recognized ingredient terms.",)
        except Exception as exc:
            return (f"Ingredient explanation unavailable: {exc}",)


# PILLAR: MULTIPLE INHERITANCE (DIAMOND)
# C3 MRO combines the shared mixins and BaseGradePredictor; BaseComponent appears once.
class HybridGradePredictor(NumericFeatureMixin, TextFeatureMixin, ExplainableMixin, BaseGradePredictor):
    def __init__(self, model_path: str | Path = "models/hybrid_model.joblib", **kwargs: Any) -> None:
        super().__init__(model_path=model_path, **kwargs)

    def predict(self, product: FoodProduct, **options: Any) -> GradePrediction:
        del options
        artifact = self._require_model()
        row, _ = self.numeric_row(product)
        text = self.ingredient_text(product)
        try:
            import numpy as np
            vector = artifact["tfidf"].transform([text])
            reduced = artifact["svd"].transform(vector)
            x = np.hstack([np.asarray([row], dtype=float), reduced])
            model = artifact["xgb"]
        except (KeyError, TypeError) as exc:
            raise ModelNotReadyError("Hybrid artifact must contain 'tfidf', 'svd', and 'xgb'.") from exc
        return _prediction(model, x, "hybrid (nutrition + ingredients)")

    def explain(self, product: FoodProduct, prediction: GradePrediction | None = None) -> tuple[str, ...]:
        del prediction
        artifact = self._require_model()
        row, _ = self.numeric_row(product)
        text = self.ingredient_text(product)
        try:
            import numpy as np
            import shap
            reduced = artifact["svd"].transform(artifact["tfidf"].transform([text]))
            matrix = np.hstack([np.asarray([row], dtype=float), reduced])
            model = artifact["xgb"]
            grade = self.predict(product).grade
            values = shap.TreeExplainer(model).shap_values(matrix)
            index = GRADE_LABELS.index(grade)
            values = values[index][0] if isinstance(values, list) else values[0, :, index]
            names = ("energy", "sugars", "saturated fat", "salt", "fiber", "protein")
            names += tuple(f"ingredient-text component {i + 1}" for i in range(matrix.shape[1] - len(names)))
            order = np.argsort(-np.abs(values))[:3]
            return tuple(f"{names[i]} contribution {values[i]:+.3g}" for i in order)
        except Exception as exc:
            return (f"Hybrid explanation unavailable: {exc}",)


def _ready(predictor: Any) -> bool:
    ready = getattr(predictor, "is_ready", True)
    return bool(ready() if callable(ready) else ready)
