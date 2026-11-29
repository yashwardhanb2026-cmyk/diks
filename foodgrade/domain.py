"""Validated product and prediction entities used by every application surface."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from .errors import AmbiguousLabelUnitsError, ProductValidationError

NUTRITION_FEATURES = (
    "energy-kcal_100g",
    "sugars_100g",
    "saturated-fat_100g",
    "salt_100g",
    "fiber_100g",
    "proteins_100g",
)
GRADE_LABELS = tuple("ABCDE")


def _amount(value: Any, name: str, maximum: float = 100.0) -> float | None:
    """Shared validation gate used by the encapsulated nutrient properties."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ProductValidationError(f"{name} must be a number, not a boolean.")
    try:
        parsed = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError) as exc:
        raise ProductValidationError(f"{name} must be numeric; received {value!r}.") from exc
    if not math.isfinite(parsed):
        raise ProductValidationError(f"{name} must be a finite number.")
    if parsed < 0:
        raise ProductValidationError(f"{name} cannot be negative.")
    if parsed > maximum:
        raise ProductValidationError(f"{name}={parsed:g} is impossible per 100 g/ml (maximum {maximum:g}).")
    return parsed


# PILLAR: ENCAPSULATION
# Private slots keep raw state inside the object; properties validate every write.
class NutritionFacts:
    """Encapsulated nutrient measurements with an explicit label basis.

    Model features are per 100 g. Per-serving labels require serving_size_g
    before they can be converted; per-100-ml values stay marked as such.
    """

    __slots__ = (
        "__energy_kcal", "__fat_g", "__sugars_g", "__saturated_fat_g",
        "__salt_g", "__fiber_g", "__protein_g", "__basis", "__serving_size_g",
    )

    def __init__(
        self,
        *,
        energy_kcal: Any = None,
        fat_g: Any = None,
        sugars_g: Any = None,
        saturated_fat_g: Any = None,
        salt_g: Any = None,
        fiber_g: Any = None,
        protein_g: Any = None,
        basis: str = "per_100g",
        serving_size_g: Any = None,
    ) -> None:
        self.basis = basis
        self.serving_size_g = serving_size_g
        self.energy_kcal = energy_kcal
        self.fat_g = fat_g
        self.sugars_g = sugars_g
        self.saturated_fat_g = saturated_fat_g
        self.salt_g = salt_g
        self.fiber_g = fiber_g
        self.protein_g = protein_g

    @property
    def energy_kcal(self) -> float | None:
        return self.__energy_kcal

    @energy_kcal.setter
    def energy_kcal(self, value: Any) -> None:
        self.__energy_kcal = _amount(value, "energy_kcal", maximum=900.0)

    @property
    def fat_g(self) -> float | None:
        return self.__fat_g

    @fat_g.setter
    def fat_g(self, value: Any) -> None:
        self.__fat_g = _amount(value, "fat_g")

    @property
    def sugars_g(self) -> float | None:
        return self.__sugars_g

    @sugars_g.setter
    def sugars_g(self, value: Any) -> None:
        self.__sugars_g = _amount(value, "sugars_g")

    @property
    def saturated_fat_g(self) -> float | None:
        return self.__saturated_fat_g

    @saturated_fat_g.setter
    def saturated_fat_g(self, value: Any) -> None:
        self.__saturated_fat_g = _amount(value, "saturated_fat_g")

    @property
    def salt_g(self) -> float | None:
        return self.__salt_g

    @salt_g.setter
    def salt_g(self, value: Any) -> None:
        self.__salt_g = _amount(value, "salt_g")

    @property
    def fiber_g(self) -> float | None:
        return self.__fiber_g

    @fiber_g.setter
    def fiber_g(self, value: Any) -> None:
        self.__fiber_g = _amount(value, "fiber_g")

    @property
    def protein_g(self) -> float | None:
        return self.__protein_g

    @protein_g.setter
    def protein_g(self, value: Any) -> None:
        self.__protein_g = _amount(value, "protein_g")

    @property
    def basis(self) -> str:
        return self.__basis

    @basis.setter
    def basis(self, value: str) -> None:
        normalized = str(value or "").strip().lower().replace(" ", "_")
        aliases = {"100g": "per_100g", "per100g": "per_100g", "serving": "per_serving",
                   "per_serving": "per_serving", "100ml": "per_100ml", "per100ml": "per_100ml"}
        normalized = aliases.get(normalized, normalized)
        if normalized not in {"per_100g", "per_100ml", "per_serving"}:
            raise ProductValidationError("basis must be per_100g, per_100ml, or per_serving.")
        self.__basis = normalized

    @property
    def serving_size_g(self) -> float | None:
        return self.__serving_size_g

    @serving_size_g.setter
    def serving_size_g(self, value: Any) -> None:
        if value is None or (isinstance(value, str) and not value.strip()):
            self.__serving_size_g = None
            return
        parsed = _amount(value, "serving_size_g", maximum=10000.0)
        if parsed == 0:
            raise ProductValidationError("serving_size_g must be greater than zero.")
        self.__serving_size_g = parsed

    @classmethod
    def from_mapping(
        cls,
        values: Mapping[str, Any] | None,
        *,
        basis: str = "per_100g",
        serving_size_g: Any = None,
    ) -> "NutritionFacts":
        values = values or {}
        aliases = {
            "energy_kcal": "energy-kcal_100g", "energy-kcal_100g": "energy-kcal_100g",
            "fat_g": "fat_100g", "fat_100g": "fat_100g",
            "sugars_g": "sugars_100g", "sugars_100g": "sugars_100g",
            "saturated_fat_g": "saturated-fat_100g", "saturated-fat_100g": "saturated-fat_100g",
            "salt_g": "salt_100g", "salt_100g": "salt_100g",
            "fiber_g": "fiber_100g", "fiber_100g": "fiber_100g",
            "protein_g": "proteins_100g", "proteins_100g": "proteins_100g",
        }
        normalized: dict[str, Any] = {}
        for key, value in values.items():
            if key in aliases:
                normalized[aliases[key]] = value
        return cls(
            energy_kcal=normalized.get("energy-kcal_100g"),
            fat_g=normalized.get("fat_100g"),
            sugars_g=normalized.get("sugars_100g"),
            saturated_fat_g=normalized.get("saturated-fat_100g"),
            salt_g=normalized.get("salt_100g"),
            fiber_g=normalized.get("fiber_100g"),
            protein_g=normalized.get("proteins_100g"),
            basis=basis,
            serving_size_g=serving_size_g,
        )

    def for_model(self) -> "NutritionFacts":
        if self.basis == "per_100g":
            return self
        if self.basis == "per_100ml":
            raise AmbiguousLabelUnitsError(
                "This model expects values per 100 g; per 100 ml requires a beverage-specific model or density conversion."
            )
        if not self.serving_size_g:
            raise AmbiguousLabelUnitsError(
                "The selected values are per serving. Enter the serving size to normalize them to per 100 g."
            )
        factor = 100.0 / self.serving_size_g
        return NutritionFacts(
            energy_kcal=self.energy_kcal * factor if self.energy_kcal is not None else None,
            fat_g=self.fat_g * factor if self.fat_g is not None else None,
            sugars_g=self.sugars_g * factor if self.sugars_g is not None else None,
            saturated_fat_g=self.saturated_fat_g * factor if self.saturated_fat_g is not None else None,
            salt_g=self.salt_g * factor if self.salt_g is not None else None,
            fiber_g=self.fiber_g * factor if self.fiber_g is not None else None,
            protein_g=self.protein_g * factor if self.protein_g is not None else None,
        )

    def to_mapping(self) -> dict[str, float | None]:
        facts = self.for_model()
        return {
            "energy-kcal_100g": facts.energy_kcal,
            "sugars_100g": facts.sugars_g,
            "saturated-fat_100g": facts.saturated_fat_g,
            "salt_100g": facts.salt_g,
            "fiber_100g": facts.fiber_g,
            "proteins_100g": facts.protein_g,
        }

    def as_display_mapping(self) -> dict[str, float | None]:
        return {
            "energy-kcal": self.energy_kcal,
            "fat_g": self.fat_g,
            "sugars_g": self.sugars_g,
            "saturated_fat_g": self.saturated_fat_g,
            "salt_g": self.salt_g,
            "fiber_g": self.fiber_g,
            "protein_g": self.protein_g,
        }

    @property
    def available_feature_count(self) -> int:
        return sum(value is not None for value in (
            self.energy_kcal, self.sugars_g, self.saturated_fat_g,
            self.salt_g, self.fiber_g, self.protein_g,
        ))


# PILLAR: ENCAPSULATION
# Product metadata is private and assigned through validation properties.
class FoodProduct:
    """Validated packaged-food entity; raw OCR data remains private."""

    __slots__ = ("__name", "__barcode", "__ingredients", "__nutrition", "__raw_ocr_text", "__brand")

    def __init__(
        self,
        *,
        name: str = "Unknown product",
        barcode: str | None = None,
        brand: str = "",
        ingredients: str = "",
        nutrition: NutritionFacts | Mapping[str, Any] | None = None,
        raw_ocr_text: str = "",
    ) -> None:
        self.name = name
        self.barcode = barcode
        self.brand = brand
        self.ingredients = ingredients
        self.nutrition = nutrition
        self.__raw_ocr_text = str(raw_ocr_text or "")

    @property
    def name(self) -> str:
        return self.__name

    @name.setter
    def name(self, value: Any) -> None:
        self.__name = str(value or "Unknown product").strip() or "Unknown product"

    @property
    def barcode(self) -> str | None:
        return self.__barcode

    @barcode.setter
    def barcode(self, value: Any) -> None:
        if value is None or str(value).strip() == "":
            self.__barcode = None
            return
        code = str(value).strip()
        if not re.fullmatch(r"\d{8,14}", code):
            raise ProductValidationError("Barcode must be 8 to 14 digits; keep it as text to preserve leading zeroes.")
        self.__barcode = code

    @property
    def brand(self) -> str:
        return self.__brand

    @brand.setter
    def brand(self, value: Any) -> None:
        self.__brand = str(value or "").strip()

    @property
    def ingredients(self) -> str:
        return self.__ingredients

    @ingredients.setter
    def ingredients(self, value: Any) -> None:
        if value is not None and not isinstance(value, str):
            raise ProductValidationError("ingredients must be text.")
        self.__ingredients = (value or "").strip()

    @property
    def nutrition(self) -> NutritionFacts:
        return self.__nutrition

    @nutrition.setter
    def nutrition(self, value: NutritionFacts | Mapping[str, Any] | None) -> None:
        if value is None:
            self.__nutrition = NutritionFacts()
        elif isinstance(value, NutritionFacts):
            self.__nutrition = value
        elif isinstance(value, Mapping):
            self.__nutrition = NutritionFacts.from_mapping(value)
        else:
            raise ProductValidationError("nutrition must be NutritionFacts or a nutrient mapping.")

    @property
    def raw_ocr_text(self) -> str:
        return self.__raw_ocr_text


@dataclass(frozen=True, slots=True)
# PILLAR: ENCAPSULATION
# Frozen result plus a read-only probability mapping protects prediction state.
class GradePrediction:
    grade: str
    confidence: float
    probabilities: Mapping[str, float]
    method: str
    reasons: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        grade = str(self.grade).upper()
        if grade not in GRADE_LABELS:
            raise ProductValidationError("grade must be one of A, B, C, D, or E.")
        confidence = float(self.confidence)
        if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
            raise ProductValidationError("confidence must be between 0 and 1.")
        clean_probs: dict[str, float] = {}
        for label in GRADE_LABELS:
            value = float(self.probabilities.get(label, 0.0))
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ProductValidationError(f"probability for {label} must be between 0 and 1.")
            clean_probs[label] = value
        if sum(clean_probs.values()) <= 0:
            raise ProductValidationError("at least one grade probability must be positive.")
        object.__setattr__(self, "grade", grade)
        object.__setattr__(self, "confidence", confidence)
        object.__setattr__(self, "probabilities", MappingProxyType(clean_probs))
        object.__setattr__(self, "method", str(self.method or "").strip() or "predictor")
        object.__setattr__(self, "reasons", tuple(str(reason) for reason in self.reasons))

    def as_dict(self) -> dict[str, Any]:
        return {
            "grade": self.grade,
            "confidence": self.confidence,
            "probabilities": dict(self.probabilities),
            "method": self.method,
            "reasons": list(self.reasons),
        }
