"""Scan a barcode or food label and grade it with polymorphsim.py.

Put this file and polymorphsim.py in the project root.

    python scan_simple.py 3017620422003     barcode number (or USB scanner)
    python scan_simple.py photo.jpg         photo of a barcode or a label
    python scan_simple.py camera            webcam: SPACE = scan, Q = quit
"""
import json
import sys
from urllib.error import URLError
from urllib.request import Request, urlopen

from foodgrade import FoodProduct, GradePipeline, NutritionFacts, RapidOCRLabelScanner
from foodgrade.errors import FoodGradeError
from polymorphsim import SimpleHybrid, SimpleIngredient, SimpleNutrition

API = ("https://world.openfoodfacts.org/api/v2/product/{}.json"
       "?fields=product_name,brands,nutriments,ingredients_text,ingredients_text_en")


def read_barcode(image):
    """Return the barcode digits found in an image, or None."""
    import cv2
    detector = cv2.barcode.BarcodeDetector()
    for scale in (1.0, 0.6, 0.4):          # detection depends on image size
        small = cv2.resize(image, None, fx=scale, fy=scale)
        padded = cv2.copyMakeBorder(small, 80, 80, 80, 80, cv2.BORDER_CONSTANT,
                                    value=(255, 255, 255))
        code = detector.detectAndDecode(padded)[0]
        if code and code.isdigit():
            return code
    return None


def lookup(code):
    """Get product details from Open Food Facts (needs internet)."""
    request = Request(API.format(code), headers={"User-Agent": "oop-project-student-scanner"})
    with urlopen(request, timeout=15) as response:
        data = json.load(response)
    if data.get("status") != 1:
        raise LookupError(f"Barcode {code} was not found in Open Food Facts.")
    item = data["product"]
    return FoodProduct(
        name=item.get("product_name"), brand=item.get("brands"), barcode=code,
        ingredients=item.get("ingredients_text_en") or item.get("ingredients_text") or "",
        nutrition=NutritionFacts.from_mapping(item.get("nutriments")))


def from_label(parsed):
    """Turn the label scanner's result into a product."""
    for warning in parsed.warnings:
        print("Warning:", warning)
    return FoodProduct(ingredients=parsed.ingredients, nutrition=parsed.nutrition,
                       raw_ocr_text=parsed.raw_text)


def show(product):
    facts = product.nutrition.for_model()          # convert to per 100 g
    print("\nProduct    :", product.name)
    print("Brand      :", product.brand or "-")
    print("Sugar/100g :", facts.sugars_g)
    print("Ingredients:", product.ingredients[:200] or "-")

    if facts.sugars_g is None and facts.available_feature_count >= 4:
        print("Grade      : not given (sugar value is missing)")
        return
    pipeline = GradePipeline(numeric=SimpleNutrition(), text=SimpleIngredient(),
                             hybrid=SimpleHybrid())
    per_100g = FoodProduct(ingredients=product.ingredients, nutrition=facts)
    try:
        result = pipeline.predict(per_100g)
        print(f"Grade      : {result.grade}  ({result.method})")
    except FoodGradeError as error:
        print("Grade      : not given.", error)


def scan_photo(path):
    import cv2
    image = cv2.imread(path)
    if image is None:
        raise LookupError(f"Could not open image: {path}")
    code = read_barcode(image)
    if code:
        print("Barcode found:", code)
        return lookup(code)
    print("No barcode found, reading it as a label...")
    return from_label(RapidOCRLabelScanner().scan_image(path))


def scan_camera():
    import cv2
    camera = cv2.VideoCapture(0)
    try:
        while True:
            ok, frame = camera.read()
            if not ok:
                raise LookupError("Camera is not available.")
            code = read_barcode(frame)
            if code:
                print("Barcode found:", code)
                return lookup(code)
            cv2.imshow("SPACE = scan label, Q = quit", frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord(" "):
                return from_label(RapidOCRLabelScanner().scan_frame(frame))
            if key == ord("q"):
                return None
    finally:
        camera.release()
        cv2.destroyAllWindows()


def main():
    source = sys.argv[1] if len(sys.argv) > 1 else input("Scan or type a barcode: ")
    source = source.strip()
    try:
        if source.lower() == "camera":
            product = scan_camera()
        elif source.isdigit():
            product = lookup(source)
        else:
            product = scan_photo(source)
        if product:
            show(product)
    except (FoodGradeError, LookupError, URLError, TimeoutError) as error:
        print("Scan failed:", error)


if __name__ == "__main__":
    main()
