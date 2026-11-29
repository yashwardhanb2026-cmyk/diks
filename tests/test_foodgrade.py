import tempfile
import unittest
from pathlib import Path

from foodgrade import (BaseGradePredictor, FoodProduct, GradePipeline, HybridGradePredictor,
                       NutritionFacts, OCRLabelParser, RapidOCRLabelScanner)
from foodgrade.errors import (AmbiguousLabelUnitsError, LabelInputError, MissingProductDataError,
                              ModelNotReadyError, OCRExtractionError, ProductValidationError)
from foodgrade.predictors import BaseComponent, IngredientNLPPredictor, NutritionXGBPredictor


class FakePredictor:
    is_ready = True

    def __init__(self, grade): self.grade = grade
    def predict(self, product, **kwargs):
        from foodgrade import GradePrediction
        return GradePrediction(self.grade, .8, {self.grade: .8}, "fake")
    def explain(self, product, prediction=None): return ("validated fake reason",)


class FoodGradeTests(unittest.TestCase):
    def test_numeric_validation_and_barcode_text(self):
        with self.assertRaises(ProductValidationError): NutritionFacts(sugars_g=-1)
        with self.assertRaises(ProductValidationError): NutritionFacts(protein_g=101)
        self.assertEqual(FoodProduct(barcode="0030123456789").barcode, "0030123456789")
        with self.assertRaises(ProductValidationError): FoodProduct(barcode="123")

    def test_serving_normalization_requires_weight(self):
        facts = NutritionFacts(sugars_g=10, basis="per_serving")
        with self.assertRaises(AmbiguousLabelUnitsError): facts.to_mapping()
        normalized = NutritionFacts(sugars_g=10, basis="per_serving", serving_size_g=25).to_mapping()
        self.assertEqual(normalized["sugars_100g"], 40)

    def test_ocr_sample_values_ingredients_and_kcal(self):
        text = """Nutrition Information per 100 g
Energy 2025 kJ / 483 kcal
Added Sugars, g 38.5 13%
Total Fat, g 19.5 5%
Saturated Fat, g 9.7 7%
Protein, g 5.2 4%
Total Sugars, g 38.9
Sodium, mg 430
INGREDIENTS: Refined wheat flour, palmolein, invert sugar. Allergen Information: Contains wheat."""
        result = OCRLabelParser().parse(text)
        self.assertEqual(result.nutrition.energy_kcal, 483)
        self.assertEqual(result.nutrition.fat_g, 19.5)
        self.assertEqual(result.nutrition.protein_g, 5.2)
        self.assertEqual(result.nutrition.sugars_g, 38.9)
        self.assertEqual(result.nutrition.salt_g, 1.08)
        self.assertIn("palmolein", result.ingredients)

    def test_ocr_empty_and_garbled_inputs(self):
        parser = OCRLabelParser()
        for text in ("", "nothing readable here"):
            with self.subTest(text=text), self.assertRaises(OCRExtractionError): parser.parse(text)

    def test_ocr_selects_serving_column_and_keeps_basis(self):
        text = """Nutrition Information Per 100 g Per Serving
Energy 2025 kJ 483 kcal 77 kcal
Total Fat, g 19.5 5% 3.1
Total Sugars, g 38.9 13% 6.2
Saturated Fat, g 9.7 7% 1.6
Protein, g 5.2 4% 0.8
Sodium, mg 430 4% 69"""
        result = OCRLabelParser().parse(text, basis="per_serving")
        self.assertEqual(result.nutrition.basis, "per_serving")
        self.assertEqual(result.nutrition.energy_kcal, 77)
        self.assertEqual(result.nutrition.fat_g, 3.1)
        self.assertIn("both per-100 and per-serving", " ".join(result.warnings))

    def test_scanner_input_errors_and_fake_engine(self):
        scanner = RapidOCRLabelScanner(engine=lambda source: ([], None))
        with self.assertRaises(LabelInputError): scanner.scan_image("missing-image.jpg")
        with self.assertRaises(LabelInputError): scanner.scan_frame(None)
        with tempfile.NamedTemporaryFile(suffix=".jpg") as image:
            with self.assertRaises(OCRExtractionError): scanner.scan_image(image.name)

    def test_predictor_abc_and_diamond_mro(self):
        with self.assertRaises(TypeError): BaseGradePredictor()
        self.assertEqual(HybridGradePredictor.__mro__.count(BaseComponent), 1)
        predictor = HybridGradePredictor(model_path="definitely-missing.joblib")
        self.assertFalse(predictor.is_ready)
        with self.assertRaises(ModelNotReadyError): predictor._require_model()

    def test_pipeline_duck_typed_selection_and_explanation(self):
        pipeline = GradePipeline(numeric=FakePredictor("B"), text=FakePredictor("C"), hybrid=FakePredictor("A"))
        numeric = NutritionFacts(energy_kcal=50, sugars_g=2, saturated_fat_g=1, salt_g=.1)
        prediction = pipeline.predict(FoodProduct(nutrition=numeric, ingredients="sugar, milk, cocoa powder"))
        self.assertEqual(prediction.grade, "A")
        self.assertEqual(prediction.reasons, ("validated fake reason",))
        self.assertEqual(pipeline.predict(nutrition={"energy-kcal_100g": 50, "sugars_100g": 2,
                          "saturated-fat_100g": 1, "salt_100g": .1}).grade, "B")
        self.assertEqual(pipeline.predict(ingredients="sugar, milk, cocoa powder").grade, "C")

    def test_pipeline_missing_data_and_model_errors(self):
        pipeline = GradePipeline(numeric=FakePredictor("B"), text=FakePredictor("C"), hybrid=FakePredictor("A"))
        with self.assertRaises(MissingProductDataError): pipeline.predict()
        missing = GradePipeline(
            numeric=NutritionXGBPredictor(model_path="missing-numeric-model.joblib"),
            text=IngredientNLPPredictor(model_path="missing-text-model.joblib"),
            hybrid=HybridGradePredictor(model_path="missing-hybrid-model.joblib"),
        )
        with self.assertRaises(ModelNotReadyError):
            missing.predict(nutrition={"energy-kcal_100g": 50, "sugars_100g": 2,
                                       "saturated-fat_100g": 1, "salt_100g": .1})


if __name__ == "__main__": unittest.main()
