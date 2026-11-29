"""Image/OCR input handling and conservative nutrition-label parsing."""

from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .domain import NutritionFacts
from .errors import LabelInputError, OCRExtractionError, ProductValidationError


@dataclass(frozen=True, slots=True)
class OCRParseResult:
    nutrition: NutritionFacts
    ingredients: str
    raw_text: str
    warnings: tuple[str, ...] = ()
    confidence: float | None = None


class OCRLabelParser:
    """Parse OCR text while exposing label-basis ambiguity instead of guessing."""

    _BOUNDARY = re.compile(
        r"\b(?:energy|calories?|added\s+sugars?|total\s+sugars?|sugars?|"
        r"total\s+fat|fat\s+total|saturated\s+fat|sat\.?\s*fat|trans\s+fat|"
        r"salt|sodium|fibre|fiber|protein|carbohydrate|cholesterol)\b", re.I
    )
    _FIELDS = (
        ("energy_kcal", re.compile(r"(?:energy|calories?|kcal|kj|energie|brennwert)", re.I)),
        ("fat_g", re.compile(r"(?:total\s+fat|fat\s+total|total\s+lipids?)", re.I)),
        ("sugars_g", re.compile(r"(?:total\s+sugars?|sugars?|sucres|zucker|az[uú]cares?)", re.I)),
        ("saturated_fat_g", re.compile(r"(?:saturated\s+fat|sat\.?\s*fat|satur[eé]es|ges[aä]ttigt|saturadas)", re.I)),
        ("salt_g", re.compile(r"(?:salt|sel|salz|sal|sodium)", re.I)),
        ("fiber_g", re.compile(r"(?:dietary\s+fibre|dietary\s+fiber|fibre|fiber|ballaststoffe|fibres|fibra)", re.I)),
        ("protein_g", re.compile(r"(?:protein|prot[eé]ines?|eiwei[sß]|prote[ií]nas?)", re.I)),
    )
    _NUMBER = re.compile(r"(?<![\w/])(\d+(?:[.,]\d+)?)\s*(kcal|kj|mg|g)?", re.I)

    def parse(
        self,
        text: str,
        *,
        basis: str = "auto",
        serving_size_g: float | None = None,
        confidence: float | None = None,
    ) -> OCRParseResult:
        raw_text = str(text or "").strip()
        if not raw_text:
            raise OCRExtractionError("OCR returned no text. Retake the photo or enter the label manually.")

        requested_basis = str(basis or "auto").strip().lower().replace(" ", "_")
        if requested_basis not in {"auto", "per_100g", "per_100ml", "per_serving"}:
            raise ProductValidationError("Choose per_100g, per_100ml, or per_serving for the label values.")

        has_100g = bool(re.search(r"per\s*100\s*(?:g|grams?)\b", raw_text, re.I))
        has_100ml = bool(re.search(r"per\s*100\s*ml\b", raw_text, re.I))
        has_serving = bool(re.search(r"per\s*(?:serve|serving)\b", raw_text, re.I))
        basis_markers = sum((has_100g, has_100ml, has_serving))
        if requested_basis == "auto":
            if has_100g:
                chosen_basis = "per_100g"
            elif has_100ml:
                chosen_basis = "per_100ml"
            elif has_serving:
                chosen_basis = "per_serving"
            else:
                chosen_basis = "per_100g"
        else:
            chosen_basis = requested_basis

        warnings: list[str] = []
        if basis_markers == 0:
            warnings.append("No per-100 or per-serving heading was recognized; confirm the displayed values manually.")
        if (has_100g and has_serving) or (has_100ml and has_serving):
            warnings.append("The label shows both per-100 and per-serving columns. Confirm the selected basis before grading.")
        if chosen_basis == "per_100ml":
            warnings.append("Values are per 100 ml. The current trained model expects per 100 g; no mass conversion was guessed.")

        lines = [line.strip() for line in re.split(r"\r?\n", raw_text) if line.strip()]
        values: dict[str, float | None] = {key: None for key, _ in self._FIELDS}
        found = 0
        for key, label_pattern in self._FIELDS:
            parsed = self._find_value(lines, label_pattern, key, chosen_basis, basis_markers)
            if parsed is None:
                continue
            value, unit, label_text = parsed
            if key == "energy_kcal":
                energy_kcal = self._energy_kcal(value, unit, label_text)
                values[key] = energy_kcal
            elif key == "salt_g":
                if re.search(r"sodium", label_text, re.I):
                    value = value * (0.0025 if unit == "mg" or re.search(r"\bmg\b", label_text, re.I) else 2.5)
                elif unit == "mg":
                    value /= 1000.0
                values[key] = round(value + 1e-12, 2)
            else:
                values[key] = value
            found += 1

        ingredients = self._ingredients(raw_text)
        if found == 0 and not ingredients:
            raise OCRExtractionError("OCR found no usable nutrition values or ingredients. Retake the label or type the values manually.")

        nutrition = NutritionFacts(
            energy_kcal=values["energy_kcal"],
            fat_g=values["fat_g"],
            sugars_g=values["sugars_g"],
            saturated_fat_g=values["saturated_fat_g"],
            salt_g=values["salt_g"],
            fiber_g=values["fiber_g"],
            protein_g=values["protein_g"],
            basis=chosen_basis,
            serving_size_g=serving_size_g,
        )
        return OCRParseResult(nutrition, ingredients, raw_text, tuple(warnings), confidence)

    def _find_value(
        self,
        lines: list[str],
        pattern: re.Pattern[str],
        key: str,
        basis: str,
        basis_marker_count: int,
    ) -> tuple[float, str, str] | None:
        for line_index, line in enumerate(lines):
            matches = list(pattern.finditer(line))
            for label in matches:
                prefix = line[max(0, label.start() - 14):label.start()]
                if key == "sugars_g" and re.search(r"added\s*$", prefix, re.I):
                    continue
                segment = line[label.end():]
                boundary = self._BOUNDARY.search(segment)
                if boundary:
                    segment = segment[:boundary.start()]
                candidates = self._numbers(segment)
                # Prefer the explicit kcal reading when OCR captures both parts
                # of a common "2025 kJ / 483 kcal" energy row.
                if key == "energy_kcal" and candidates:
                    kcal_matches = list(re.finditer(r"(\d+(?:[.,]\d+)?)\s*kcal\b", segment, re.I))
                    if kcal_matches:
                        chosen_kcal = kcal_matches[-1] if basis == "per_serving" else kcal_matches[0]
                        candidates = [(float(chosen_kcal.group(1).replace(",", ".")), "kcal")]
                if not candidates:
                    for offset in (1, 2):
                        if line_index + offset >= len(lines):
                            break
                        continuation = lines[line_index + offset]
                        if self._BOUNDARY.search(continuation):
                            break
                        candidates = self._numbers(continuation)
                        if candidates:
                            segment = continuation
                            break
                if not candidates:
                    continue

                # Per-100 labels are normally printed first. If both columns exist,
                # use their order only when a basis is explicit; otherwise refuse
                # to silently select one of multiple numeric values.
                if len(candidates) > 1:
                    if basis_marker_count == 0:
                        continue
                    index = 1 if basis == "per_serving" else 0
                    if index >= len(candidates):
                        continue
                    chosen = candidates[index]
                else:
                    chosen = candidates[0]
                value, unit = chosen
                return value, unit, f"{line} {segment}"
        return None

    def _numbers(self, segment: str) -> list[tuple[float, str]]:
        result: list[tuple[float, str]] = []
        for match in self._NUMBER.finditer(segment):
            before = segment[max(0, match.start() - 10):match.start()]
            after = segment[match.end():]
            if re.search(r"per\s*$|/\s*$", before, re.I) or re.match(r"\s*%", after):
                continue
            try:
                number = float(match.group(1).replace(",", "."))
            except ValueError:
                continue
            if math.isfinite(number):
                result.append((number, (match.group(2) or "").lower()))
        return result

    @staticmethod
    def _energy_kcal(value: float, unit: str, label_text: str) -> float:
        if unit == "kcal":
            return value
        if unit == "kj" or re.search(r"\bkj\b", label_text, re.I):
            return round(value / 4.184, 1)
        kcal = re.search(r"(\d+(?:[.,]\d+)?)\s*kcal\b", label_text, re.I)
        if kcal:
            return float(kcal.group(1).replace(",", "."))
        return value

    @staticmethod
    def _ingredients(text: str) -> str:
        match = re.search(
            r"\bingredients?\s*[:\-]?\s*([\s\S]*?)(?=\b(?:allergen(?:s|\s+information)?|"
            r"contains|may\s+contain|nutrition\s+information|storage|best\s+before)\b|$)",
            text,
            re.I,
        )
        source = match.group(1) if match else ""
        return re.sub(r"\s+", " ", source).strip(" \t\r\n:;,-")


# PILLAR: ABSTRACTION
# Image and camera implementations promise the same scanner interface.
class BaseLabelScanner(ABC):
    """Interface implemented by image and camera label scanners."""

    @abstractmethod
    def scan_image(self, image_path: str | Path, **options: Any) -> OCRParseResult:
        raise NotImplementedError

    @abstractmethod
    def scan_frame(self, frame: Any, **options: Any) -> OCRParseResult:
        raise NotImplementedError


class RapidOCRLabelScanner(BaseLabelScanner):
    """RapidOCR adapter for files or live camera frames, with injectable engine for tests."""

    def __init__(self, engine: Callable[[Any], Any] | None = None, parser: OCRLabelParser | None = None) -> None:
        self.__engine = engine
        self.__parser = parser or OCRLabelParser()

    def _get_engine(self) -> Callable[[Any], Any]:
        if self.__engine is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
            except ImportError as exc:
                raise LabelInputError("RapidOCR is not installed. Install requirements.txt to scan labels.") from exc
            self.__engine = RapidOCR()
        return self.__engine

    def scan_image(self, image_path: str | Path, **options: Any) -> OCRParseResult:
        path = Path(image_path).expanduser()
        if not path.is_file():
            raise LabelInputError(f"Image file does not exist or is unreadable: {path}")
        return self._scan(str(path), **options)

    def scan_frame(self, frame: Any, **options: Any) -> OCRParseResult:
        if frame is None or (hasattr(frame, "size") and frame.size == 0):
            raise LabelInputError("Camera frame is empty. Check camera permission and capture again.")
        return self._scan(frame, **options)

    def _scan(self, source: Any, **options: Any) -> OCRParseResult:
        try:
            result = self._get_engine()(source)
        except Exception as exc:
            raise OCRExtractionError(f"OCR could not read this image: {exc}") from exc
        detections = result[0] if isinstance(result, tuple) else result
        if not detections:
            raise OCRExtractionError("OCR found no text. Improve focus and lighting, then scan again.")

        words: list[tuple[float, float, float, str, float]] = []
        for detection in detections:
            try:
                box, text, score = detection
                points = list(box)
                xs = [float(point[0]) for point in points]
                ys = [float(point[1]) for point in points]
                word = str(text).strip()
                confidence = float(score)
            except (TypeError, ValueError, IndexError):
                continue
            if word:
                words.append((min(xs), sum(ys) / len(ys), max(ys) - min(ys), word, confidence))
        if not words:
            raise OCRExtractionError("OCR returned garbled or malformed results. Retake the label photo.")
        words.sort(key=lambda item: item[1])
        rows: list[list[tuple[float, float, float, str, float]]] = []
        current = [words[0]]
        for item in words[1:]:
            previous = current[-1]
            if abs(item[1] - previous[1]) < 0.6 * max(item[2], previous[2], 1.0):
                current.append(item)
            else:
                rows.append(current)
                current = [item]
        rows.append(current)
        lines = [" ".join(word[3] for word in sorted(row, key=lambda item: item[0])) for row in rows]
        mean_confidence = sum(word[4] for word in words) / len(words)
        return self.__parser.parse("\n".join(lines), confidence=mean_confidence, **options)
