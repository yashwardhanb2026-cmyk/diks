"""Easy polymorphism and abstraction examples that plug into foodgrade.

Add this file to the project root. It replaces nothing in foodgrade/.
The grading rules are for demonstration only, not the trained ML models.
"""
from foodgrade import (BaseGradePredictor, FoodProduct, GradePipeline,
                       GradePrediction, NutritionFacts)


# ABSTRACTION: reuses the project's abstract class
class SimplePredictor(BaseGradePredictor):
    is_ready = True                      # no model file needed

    def grade(self, product):
        raise NotImplementedError

    def predict(self, product, **options):
        g = self.grade(product)
        return GradePrediction(g, 1.0, {g: 1.0}, type(self).__name__)

    def explain(self, product, prediction=None):
        return ("Simple demo rule",)


# POLYMORPHISM: same method name, different rules (method overriding)
class SimpleNutrition(SimplePredictor):
    def grade(self, product):
        sugar = product.nutrition.sugars_g
        return "A" if sugar is not None and sugar < 5 else "D"


class SimpleIngredient(SimplePredictor):
    def grade(self, product):
        return "E" if "palm oil" in product.ingredients.lower() else "B"


class SimpleHybrid(SimplePredictor):
    def grade(self, product):
        bad = (SimpleNutrition().grade(product) == "D"
               or SimpleIngredient().grade(product) == "E")
        return "D" if bad else "A"


# DUCK TYPING: no parent class, only needs render()
class HtmlReporter:
    def render(self, prediction):
        return f"<b>Grade {prediction.grade}</b>"


if __name__ == "__main__":
    product = FoodProduct(
        ingredients="sugar, palm oil, flour",
        nutrition=NutritionFacts(energy_kcal=500, sugars_g=12,
                                 saturated_fat_g=5, salt_g=1))
    for p in (SimpleNutrition(), SimpleIngredient(), SimpleHybrid()):
        print(type(p).__name__, "->", p.predict(product).grade)

    pipeline = GradePipeline(numeric=SimpleNutrition(),
                             text=SimpleIngredient(), hybrid=SimpleHybrid())
    print(HtmlReporter().render(pipeline.predict(product)))
