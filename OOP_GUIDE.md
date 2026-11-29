# Understanding the OOP design

This guide points to the existing code that implements the four OOP pillars. It is a
reading map; it does not add or change application behavior.

## Start with the runtime flow

```text
RapidOCRLabelScanner
        │ implements BaseLabelScanner
        ▼
ScannerController ── builds ──> FoodProduct + NutritionFacts
        │                          │
        └──────────────────────────┴──> GradePipeline
                                           │ calls the common predictor contract
                       ┌───────────────────┼───────────────────┐
                       ▼                   ▼                   ▼
             NutritionXGBPredictor  IngredientNLPPredictor  HybridGradePredictor
                       └───────────────────┴───────────────────┘
                                           ▼
                                  GradePrediction
```

Useful entry points:

| What to read | File and symbol | Responsibility |
|---|---|---|
| Product and nutrient state | [`foodgrade/domain.py`](foodgrade/domain.py) — `FoodProduct`, `NutritionFacts` | Holds barcode, ingredients, nutrients, and label basis |
| Image and OCR input | [`foodgrade/scanning.py`](foodgrade/scanning.py) — `BaseLabelScanner`, `RapidOCRLabelScanner`, `OCRLabelParser` | Defines scanner contract and turns recognized text into values |
| Predictor contract and implementations | [`foodgrade/predictors.py`](foodgrade/predictors.py) | Defines shared interface, feature mixins, and three model strategies |
| Workflow and model choice | [`foodgrade/pipeline.py`](foodgrade/pipeline.py) — `GradePipeline`, `ScannerController` | Chooses a predictor and connects scanning to grading |
| Result and errors | [`foodgrade/domain.py`](foodgrade/domain.py) — `GradePrediction`; [`foodgrade/errors.py`](foodgrade/errors.py) | Validates output and names recoverable failures |

## Encapsulation

**Look at:** `NutritionFacts`, `FoodProduct`, and `GradePrediction` in
`foodgrade/domain.py`.

- `NutritionFacts` stores values in private slots such as `__sugars_g` and exposes
  properties such as `sugars_g`.
- Property setters call `_amount`, so writes are checked for numeric type, finite value,
  and allowed range.
- `FoodProduct` similarly protects barcode and ingredients. Barcode remains text so a
  leading zero is preserved.
- `GradePrediction` is frozen and wraps probabilities in a read-only mapping.

This keeps invalid state from quietly moving deeper into the grading pipeline.

## Abstraction

**Look at:** `BaseGradePredictor` in `foodgrade/predictors.py` and
`BaseLabelScanner` in `foodgrade/scanning.py`.

Both inherit from Python's `ABC`. Their `@abstractmethod` declarations name operations
an implementation must provide. For example, the predictor contract requires
`predict(product)` and `explain(product, prediction)`. A class missing either operation
cannot be instantiated as a concrete predictor.

The GUI and controller can work with the contract without knowing the internals of each
OCR engine or ML model.

## Inheritance

**Look at:** `BaseComponent`, `NumericFeatureMixin`, `TextFeatureMixin`, and
`ExplainableMixin` in `foodgrade/predictors.py`.

The base component owns common model loading and readiness checks. The feature mixins
reuse numeric validation/preparation, ingredient normalization, and explanation
behavior. Concrete predictors inherit the capabilities they need instead of copying
that shared code.

## Polymorphism

**Look at:** the `predict` and `explain` overrides in each concrete predictor, then
`GradePipeline.predict` in `foodgrade/pipeline.py`.

Each predictor responds to the same `predict(product)` call but applies a different
strategy: nutrition features, ingredient text, or both. The pipeline selects one and
invokes its shared operations. It checks model readiness through a capability and does
not need a long `isinstance` chain. `ScannerController` uses the same idea for reporters:
any object that supplies `render(prediction)` can format the result.

For a compact, runnable demonstration of this contract, see [`polymorphsim.py`](polymorphsim.py).
`SimpleNutrition`, `SimpleIngredient`, and `SimpleHybrid` override the same `grade`
method with different example rules, and `SimplePredictor.predict` wraps each result in
the project's `GradePrediction` type. These simple rules are teaching examples; they do
not replace or modify the trained predictors used by the app. [`scan_simple.py`](scan_simple.py)
shows how those examples can be called from a separate barcode/photo/webcam script.

The same module also demonstrates default-argument and `*args` methods (overloading-style
use in Python) and operator methods such as `__add__` and `__gt__` on `SugarSalt`.

Run the rule demonstration with `python polymorphsim.py`. Run the scanner example with
`python scan_simple.py camera`, a barcode number, or an image path. Barcode lookup in
that example uses the online Open Food Facts API.

## Hybrid multiple inheritance and MRO

**Look at:** `HybridGradePredictor` in `foodgrade/predictors.py`.

Its declaration combines numeric, text, explanation, and abstract predictor behavior:

```python
class HybridGradePredictor(
    NumericFeatureMixin,
    TextFeatureMixin,
    ExplainableMixin,
    BaseGradePredictor,
):
    ...
```

All four paths share `BaseComponent`. Python's C3 method resolution order linearizes
the diamond and visits `BaseComponent` once. Each initializer uses cooperative
`super()`, which follows that same order. To inspect the actual order in Python:

```python
from foodgrade.predictors import HybridGradePredictor

print(HybridGradePredictor.__mro__)
```

## Safe reading order

1. `domain.py`: learn what a valid product and result look like.
2. `scanning.py`: see how image text becomes domain data.
3. `predictors.py`: compare contracts, shared mixins, and concrete model classes.
4. `pipeline.py`: follow selection and orchestration.
5. `tests/test_foodgrade.py`: see small examples of the rules in action.

No trained model is included in the repository checkout. The class structure describes
how existing artifacts are used; it does not claim to train a beverage-specific model.
