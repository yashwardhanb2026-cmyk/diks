"""Open Food Facts lookup and profile assessment for FoodGrade Care."""

from __future__ import annotations

import html
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

API_URL = "https://world.openfoodfacts.org/api/v2/product/"
FIELDS = ",".join(
    (
        "code", "product_name", "brands", "image_front_url", "ingredients_text",
        "ingredients_text_en", "ingredients_text_with_allergens", "allergens",
        "allergens_tags", "allergens_from_ingredients", "traces", "traces_tags",
        "nutrient_levels", "nutriments", "last_modified_t", "completeness",
    )
)

PROFILE_NAMES = {
    "allergy:milk": "Milk allergy",
    "allergy:egg": "Egg allergy",
    "allergy:peanuts": "Peanut allergy",
    "allergy:tree-nuts": "Tree nut allergy",
    "allergy:fish": "Fish allergy",
    "allergy:crustaceans": "Crustacean shellfish allergy",
    "allergy:wheat": "Wheat / gluten allergy",
    "allergy:soy": "Soy allergy",
    "allergy:sesame": "Sesame allergy",
    "allergy:mustard": "Mustard allergy",
    "allergy:celery": "Celery allergy",
    "allergy:molluscs": "Mollusc allergy",
    "condition:celiac": "Coeliac disease",
    "condition:lactose": "Lactose intolerance",
    "condition:diabetes": "Diabetes",
    "condition:prediabetes": "Prediabetes",
    "condition:triglycerides": "High triglycerides",
    "condition:hypertension": "High blood pressure",
    "condition:heart": "Heart condition",
    "condition:cholesterol": "High cholesterol",
    "condition:kidney": "Kidney condition",
    "condition:other": "Other condition",
}

ALLERGEN_RULES = {
    "milk": (("milk",), ("milk", "dairy", "whey", "casein", "lactose", "buttermilk", "butter", "cream", "cheese", "yogurt", "yoghurt", "ghee")),
    "egg": (("egg", "eggs"), ("egg", "eggs", "albumin", "ovalbumin")),
    "peanuts": (("peanuts", "peanut"), ("peanut", "peanuts", "groundnut", "arachis")),
    "tree-nuts": (("nuts", "tree-nuts", "tree-nut"), ("almond", "cashew", "hazelnut", "pecan", "pistachio", "walnut", "macadamia", "brazil nut", "tree nut")),
    "fish": (("fish",), ("fish", "anchovy", "cod", "salmon", "tuna")),
    "crustaceans": (("crustaceans", "crustacean"), ("crustacean", "shrimp", "prawn", "crab", "lobster")),
    "wheat": (("wheat", "gluten"), ("wheat", "gluten", "barley", "rye", "malt", "semolina", "durum", "spelt", "einkorn", "farro")),
    "soy": (("soybeans", "soybean", "soya", "soy"), ("soy", "soya", "soybean")),
    "sesame": (("sesame-seeds", "sesame"), ("sesame", "tahini")),
    "mustard": (("mustard",), ("mustard",)),
    "celery": (("celery",), ("celery", "celeriac")),
    "molluscs": (("molluscs", "mollusc"), ("mollusc", "mussel", "clam", "oyster", "squid", "octopus")),
}

CORE_NUTRIENTS = (
    ("Energy", "energy-kcal"),
    ("Protein", "proteins"),
    ("Carbohydrates", "carbohydrates"),
    ("Sugars", "sugars"),
    ("Fat", "fat"),
    ("Saturated fat", "saturated-fat"),
    ("Fibre", "fiber"),
    ("Salt", "salt"),
)


class ScanError(ValueError):
    """An input or upstream product lookup error suitable for the browser."""


def normalize_words(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def contains_term(text: str, term: str) -> bool:
    normalized_text = f" {normalize_words(text)} "
    normalized_term = f" {normalize_words(term)} "
    return normalized_term in normalized_text


def clean_text(value: object) -> str:
    text = html.unescape(str(value or ""))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", text)).strip().lower()


def has_ingredient_data(product: dict) -> bool:
    return bool(
        product.get("ingredients_text")
        or product.get("ingredients_text_en")
        or product.get("ingredients_text_with_allergens")
        or product.get("allergens")
        or product.get("allergens_from_ingredients")
        or product.get("allergens_tags")
        or product.get("traces")
        or product.get("traces_tags")
    )


def nutrient_value(product: dict, name: str) -> str:
    value = (product.get("nutriments") or {}).get(f"{name}_100g")
    if value is None or value == "":
        return "Not listed"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "Not listed"
    unit = "kcal" if name == "energy-kcal" else "mg" if name == "cholesterol" else "g"
    amount = f"{number:,.2f}".rstrip("0").rstrip(".")
    return f"{amount} {unit} / 100 g"


def nutrient_level(product: dict, name: str) -> str:
    levels = product.get("nutrient_levels") or {}
    return str(levels.get(name) or "Not listed by Open Food Facts").lower()


def check_ingredient_profile(product: dict, key: str) -> dict:
    if key == "condition:celiac":
        tags, terms = ("wheat", "gluten", "barley", "rye"), ("wheat", "gluten", "barley", "rye", "malt")
    else:
        allergen = key.split(":", 1)[1]
        tags, terms = ALLERGEN_RULES.get(allergen, ((), ()))

    allergen_text = " ".join(
        [str(product.get("allergens") or ""), str(product.get("allergens_from_ingredients") or "")]
        + [str(item) for item in (product.get("allergens_tags") or [])]
    ).lower()
    trace_text = " ".join(
        [str(product.get("traces") or "")] + [str(item) for item in (product.get("traces_tags") or [])]
    ).lower()
    ingredients = clean_text(" ".join(str(product.get(field) or "") for field in (
        "ingredients_text", "ingredients_text_en", "ingredients_text_with_allergens"
    )))

    tag_hit = any(contains_term(allergen_text, tag) for tag in tags)
    ingredient_hit = any(contains_term(ingredients, term) for term in terms)
    trace_hit = any(contains_term(trace_text, tag) for tag in tags) or any(contains_term(trace_text, term) for term in terms)

    if key == "condition:lactose":
        lactose = (product.get("nutriments") or {}).get("lactose_100g")
        amount_listed = lactose is not None and lactose != ""
        if trace_hit:
            return {"type": "trace", "message": "Possible milk traces are listed; check the package."}
        try:
            if amount_listed and float(lactose) == 0:
                return {"type": "clear", "message": "No milk trigger was found and listed lactose is 0 g per 100 g."}
            if amount_listed and float(lactose) > 0:
                return {"type": "conflict", "message": f"Lactose is listed as {nutrient_value(product, 'lactose')} per 100 g."}
        except (TypeError, ValueError):
            pass
        if tag_hit or ingredient_hit:
            return {"type": "unknown", "message": "Milk is listed, but the lactose amount is not recorded."}
        if not has_ingredient_data(product):
            return {"type": "unknown", "message": "Ingredient and allergen details are missing."}
        return {"type": "unknown", "message": f"Lactose amount is {nutrient_value(product, 'lactose')} per 100 g, so this record cannot verify it."}

    if tag_hit or ingredient_hit:
        return {"type": "conflict", "message": f"{PROFILE_NAMES[key]} trigger appears in the recorded ingredients or allergens."}
    if trace_hit:
        return {"type": "trace", "message": f"Possible {PROFILE_NAMES[key]} trigger is listed under traces."}
    if not has_ingredient_data(product):
        return {"type": "unknown", "message": "Ingredient and allergen details are missing."}
    return {"type": "clear", "message": f"No {PROFILE_NAMES[key]} trigger appears in the listed ingredients or allergens."}


def check_condition(product: dict, key: str) -> dict:
    def low_level(name: str, label: str) -> dict:
        level = nutrient_level(product, name)
        if level == "low":
            return {"type": "clear", "message": f"{label} level is listed as low; {label.lower()} is {nutrient_value(product, name)}."}
        return {"type": "review", "message": f"{label} level is {level}; {label.lower()} is {nutrient_value(product, name)}."}

    if key in {"condition:diabetes", "condition:prediabetes", "condition:triglycerides"}:
        return low_level("sugars", "Sugar")
    if key == "condition:hypertension":
        return low_level("salt", "Salt")
    if key == "condition:cholesterol":
        return low_level("saturated-fat", "Saturated fat")
    if key == "condition:heart":
        salt = nutrient_level(product, "salt")
        saturated_fat = nutrient_level(product, "saturated-fat")
        if salt == "low" and saturated_fat == "low":
            return {"type": "clear", "message": "Salt and saturated-fat levels are both listed as low."}
        return {"type": "review", "message": f"Salt is {salt} and saturated fat is {saturated_fat}."}
    if key == "condition:kidney":
        return {
            "type": "review",
            "message": (
                "Kidney limits vary; per 100 g: potassium "
                f"{nutrient_value(product, 'potassium')}, phosphorus {nutrient_value(product, 'phosphorus')}, "
                f"sodium {nutrient_value(product, 'sodium')}, protein {nutrient_value(product, 'proteins')}."
            ),
        }
    return {"type": "review", "message": "This condition has no matching product check."}


def build_assessment(product: dict, profiles: list[str]) -> dict:
    decisions = []
    for key in profiles:
        if key.startswith("allergy:") or key in {"condition:celiac", "condition:lactose"}:
            result = check_ingredient_profile(product, key)
        else:
            result = check_condition(product, key)
        decisions.append((key, result))

    unsafe = any(result["type"] != "clear" for _, result in decisions)
    reasons = [f"{PROFILE_NAMES[key]}: {result['message']}" for key, result in decisions if result["type"] != "clear"]
    if unsafe:
        explanation = " ".join(reasons[:3])
        if len(reasons) > 3:
            explanation += f" {len(reasons) - 3} more selected checks need review."
    else:
        explanation = "No selected trigger was found in the available Open Food Facts fields."

    nutrients = list(CORE_NUTRIENTS)
    if "condition:heart" in profiles or "condition:kidney" in profiles:
        nutrients.append(("Sodium", "sodium"))
    if "condition:kidney" in profiles:
        nutrients.extend((("Potassium", "potassium"), ("Phosphorus", "phosphorus")))
    if "condition:cholesterol" in profiles:
        nutrients.append(("Cholesterol", "cholesterol"))
    if "condition:lactose" in profiles:
        nutrients.append(("Lactose", "lactose"))

    facts = [
        {"label": "Listed allergens", "value": product.get("allergens") or ", ".join(product.get("allergens_tags") or []) or "Not listed"},
        {"label": "Listed traces", "value": product.get("traces") or ", ".join(product.get("traces_tags") or []) or "Not listed"},
    ]
    facts.extend({"label": f"{label} / 100 g", "value": nutrient_value(product, name)} for label, name in nutrients)

    ingredients = clean_text(
        product.get("ingredients_text_with_allergens")
        or product.get("ingredients_text_en")
        or product.get("ingredients_text")
    )
    return {"status": "UNSAFE" if unsafe else "SAFE", "explanation": explanation, "facts": facts, "ingredients": ingredients}


def process_scan(body: object) -> dict:
    if not isinstance(body, dict):
        raise ScanError("Send a barcode and profile list.")
    code = str(body.get("code") or "").strip()
    if not re.fullmatch(r"\d{8,14}", code):
        raise ScanError("Enter a barcode with 8 to 14 digits.")
    profiles = body.get("profiles")
    if not isinstance(profiles, list) or not profiles or any(not isinstance(profile, str) or profile not in PROFILE_NAMES for profile in profiles):
        raise ScanError("Choose at least one valid allergy or condition.")

    request = Request(
        f"{API_URL}{quote(code)}.json?fields={FIELDS}",
        headers={"Accept": "application/json", "User-Agent": "FoodGradeCare/1.0 (Open Food Facts barcode checker)"},
    )
    try:
        with urlopen(request, timeout=18) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
        raise ScanError("Open Food Facts could not be reached. Check your connection and try again.") from error

    product = payload.get("product") if payload.get("status") == 1 else None
    if not product:
        return {"status": "not_found"}
    product["code"] = code
    return {"status": "ok", "product": product, "assessment": build_assessment(product, profiles)}
