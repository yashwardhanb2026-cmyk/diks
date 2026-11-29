"""
Food Grade GUI: photo of a label -> OCR -> editable values -> ML grade (A-E).
Everything runs on the device (no internet needed after install).

Put this file next to train.py, predict.py and the models/ folder.
    pip install rapidocr-onnxruntime pillow opencv-python
    python app.py
"""
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk
from foodgrade import (FoodProduct, GradePipeline, NutritionFacts, OCRLabelParser,
                       RapidOCRLabelScanner)

COLORS = {"A": "#038141", "B": "#85bb2f", "C": "#fecb02", "D": "#ee8100", "E": "#e63e11"}
LABELS = {"energy-kcal_100g": "Energy (kcal)", "sugars_100g": "Sugar (g)",
          "saturated-fat_100g": "Saturated fat (g)", "salt_100g": "Salt (g)",
          "fiber_100g": "Fibre (g)", "proteins_100g": "Protein (g)"}


NUM = ("energy-kcal_100g", "sugars_100g", "saturated-fat_100g", "salt_100g", "fiber_100g", "proteins_100g")
SCANNER = RapidOCRLabelScanner()
PARSER = OCRLabelParser()


def ocr_lines(path):
    """Compatibility helper returning parsed scanner rows as a single text block."""
    return SCANNER.scan_image(path).raw_text.splitlines()


def parse_label(lines):
    parsed = PARSER.parse("\n".join(lines))
    return parsed.nutrition.to_mapping(), parsed.ingredients, parsed.raw_text


# ----------------------------------------------------------------------------
# GUI
# ----------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Food Grade Scanner")
        self.geometry("980x640")
        self.status = tk.StringVar(value="Open a photo of the nutrition label to start.")
        self.entries = {}
        self.pipeline = GradePipeline()
        self._build()

    def _build(self):
        left = ttk.Frame(self, padding=10)
        left.pack(side="left", fill="y")
        self.preview = ttk.Label(left, text="No image", width=48, anchor="center")
        self.preview.pack(pady=(0, 8))
        ttk.Button(left, text="Open photo", command=self.open_photo).pack(fill="x", pady=2)
        ttk.Button(left, text="Capture from webcam", command=self.webcam).pack(fill="x", pady=2)
        ttk.Label(left, text="OCR text (to check)").pack(anchor="w", pady=(10, 0))
        self.raw = tk.Text(left, width=44, height=14, font=("Consolas", 9))
        self.raw.pack()

        right = ttk.Frame(self, padding=10)
        right.pack(side="left", fill="both", expand=True)
        ttk.Label(right, text="Label values (edit OCR results; confirm the basis)",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.basis = tk.StringVar(value="per_100g")
        ttk.Combobox(right, textvariable=self.basis, values=("per_100g", "per_serving", "per_100ml"),
                     state="readonly", width=16).pack(anchor="w")
        ttk.Label(right, text="Serving size in g (required for per-serving values)").pack(anchor="w")
        self.serving_size = ttk.Entry(right, width=10)
        self.serving_size.pack(anchor="w")
        grid = ttk.Frame(right)
        grid.pack(anchor="w", pady=6)
        for r, key in enumerate(NUM):
            ttk.Label(grid, text=LABELS[key], width=18).grid(row=r, column=0, sticky="w", pady=2)
            e = ttk.Entry(grid, width=10)
            e.grid(row=r, column=1)
            self.entries[key] = e

        ttk.Label(right, text="Ingredients").pack(anchor="w", pady=(8, 0))
        self.ingredients = tk.Text(right, height=5, wrap="word")
        self.ingredients.pack(fill="x")
        ttk.Button(right, text="Get grade", command=self.predict).pack(anchor="w", pady=10)

        strip = ttk.Frame(right)
        strip.pack(anchor="w")
        self.badges = {}
        for g in "ABCDE":
            l = tk.Label(strip, text=g, width=3, height=1, fg="white", bg="#cfd8dc",
                         font=("Segoe UI", 20, "bold"))
            l.pack(side="left", padx=3)
            self.badges[g] = l
        self.result = ttk.Label(right, text="", wraplength=480, justify="left")
        self.result.pack(anchor="w", pady=8)
        ttk.Label(right, textvariable=self.status, foreground="#5d6e77").pack(side="bottom", anchor="w")

    # ---- image input ----------------------------------------------------------
    def open_photo(self):
        path = filedialog.askopenfilename(filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp")])
        if path:
            self.load_image(path)

    def webcam(self):
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            messagebox.showerror("Camera", "Could not open the webcam.")
            return
        frame = None
        while True:
            ok, img = cap.read()
            if not ok:
                break
            cv2.imshow("SPACE = capture, ESC = cancel", img)
            k = cv2.waitKey(1) & 0xFF
            if k == 32:
                frame = img
                break
            if k == 27:
                break
        cap.release()
        cv2.destroyAllWindows()
        if frame is not None:
            self.status.set("Reading camera frame...")
            try:
                basis, serving_size = self.basis.get(), self._serving_size()
            except ValueError as e:
                messagebox.showerror("Serving size", str(e))
                return
            threading.Thread(target=self._frame_worker, args=(frame.copy(), basis, serving_size), daemon=True).start()

    def _frame_worker(self, frame, basis, serving_size):
        try:
            data = SCANNER.scan_frame(frame, basis=basis, serving_size_g=serving_size)
            self.after(0, self.fill_result, data)
        except Exception as e:
            self.after(0, lambda error=e: self.status.set(f"OCR failed: {error}"))

    def load_image(self, path):
        try:
            img = Image.open(path)
            img.thumbnail((360, 360))
            self._photo = ImageTk.PhotoImage(img)
            self.preview.configure(image=self._photo, text="")
        except Exception as e:
            messagebox.showerror("Image", f"Could not open this image: {e}")
            return
        self.status.set("Reading label (first run is slower)...")
        try:
            basis, serving_size = self.basis.get(), self._serving_size()
        except ValueError as e:
            messagebox.showerror("Serving size", str(e))
            return
        threading.Thread(target=self._ocr_worker, args=(path, basis, serving_size), daemon=True).start()

    def _ocr_worker(self, path, basis, serving_size):
        try:
            data = SCANNER.scan_image(path, basis=basis, serving_size_g=serving_size)
            self.after(0, self.fill_result, data)
        except Exception as e:
            self.after(0, lambda error=e: self.status.set(f"OCR failed: {error}"))

    def _serving_size(self):
        value = self.serving_size.get().strip()
        return float(value.replace(",", ".")) if value else None

    def fill_result(self, parsed):
        values = parsed.nutrition.as_display_mapping()
        normalized = parsed.nutrition.to_mapping() if parsed.nutrition.basis == "per_100g" else {}
        if normalized:
            values.update(normalized)
        else:
            values.update({"energy-kcal_100g": parsed.nutrition.energy_kcal,
                           "sugars_100g": parsed.nutrition.sugars_g,
                           "saturated-fat_100g": parsed.nutrition.saturated_fat_g,
                           "salt_100g": parsed.nutrition.salt_g, "fiber_100g": parsed.nutrition.fiber_g,
                           "proteins_100g": parsed.nutrition.protein_g})
        self.fill(values, parsed.ingredients, parsed.raw_text)
        if parsed.warnings:
            self.status.set(" ".join(parsed.warnings))

    def fill(self, values, ingredients, raw):
        for key, e in self.entries.items():
            e.delete(0, "end")
            if key in values:
                e.insert(0, str(values[key]))
        self.ingredients.delete("1.0", "end")
        self.ingredients.insert("1.0", ingredients)
        self.raw.delete("1.0", "end")
        self.raw.insert("1.0", raw)
        self.status.set(f"Found {len(values)}/6 nutrition values. Check them, then press Get grade.")

    # ---- prediction -----------------------------------------------------------
    def predict(self):
        nutrition = {}
        for key, e in self.entries.items():
            t = e.get().strip().replace(",", ".")
            if t:
                try:
                    nutrition[key] = float(t)
                except ValueError:
                    messagebox.showerror("Invalid value", f"{LABELS[key]} must be a number.")
                    return
        try:
            basis = self.basis.get()
            facts = NutritionFacts.from_mapping(nutrition, basis=basis, serving_size_g=self._serving_size())
            product = FoodProduct(nutrition=facts, ingredients=self.ingredients.get("1.0", "end"))
            res = self.pipeline.predict(product).as_dict()
        except Exception as e:
            messagebox.showinfo("Unable to grade", str(e))
            return
        for g, lab in self.badges.items():
            on = g == res["grade"]
            lab.configure(bg=COLORS[g] if on else "#cfd8dc",
                          font=("Segoe UI", 34 if on else 20, "bold"))
        why = "\n".join("• " + r for r in res["reasons"])
        self.result.configure(text=f"Grade {res['grade']}  (confidence {res['confidence']:.0%})\n"
                                   f"Model: {res['method']}\n{why}")


if __name__ == "__main__":
    App().mainloop()


# Top-level exports for Vercel Python runtime compatibility
def handler(request=None, response=None):
    return {"status": "ok", "app": "NutriScore ML Web"}


app = handler
application = handler
