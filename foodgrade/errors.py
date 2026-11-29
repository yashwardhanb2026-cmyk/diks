"""Domain-specific failures surfaced by the food grading pipeline."""


class FoodGradeError(Exception):
    """Base exception for recoverable food-label and grading errors."""


class ProductValidationError(FoodGradeError, ValueError):
    """A product or nutrient value violates its domain constraints."""


class MissingProductDataError(FoodGradeError, ValueError):
    """There is not enough usable nutrition or ingredient data to grade."""


class ModelNotReadyError(FoodGradeError, RuntimeError):
    """A selected predictor's trained artifact is missing or cannot load."""


class LabelInputError(FoodGradeError, ValueError):
    """An image, frame, or OCR input is missing, unreadable, or malformed."""


class OCRExtractionError(FoodGradeError, ValueError):
    """OCR returned no useful text or no usable nutrition values."""


class AmbiguousLabelUnitsError(FoodGradeError, ValueError):
    """Label values cannot safely be interpreted at the requested serving basis."""
