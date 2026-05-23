from __future__ import annotations

import io
import logging
import shutil
import subprocess
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image

from .config import settings
from .field_extractor import extract_structured_fields
from .models import PageExtraction, ProcessedDocument
from .utils import clean_text, guess_mime, safe_filename, sha256_file

logger = logging.getLogger(__name__)


class DocumentProcessor:
    SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".txt", ".md", ".docx"}

    def process(self, file_path: Path, matter_id: str, original_name: str | None = None) -> ProcessedDocument:
        if not file_path.exists() or not file_path.is_file():
            raise FileNotFoundError(f"File not found: {file_path}")

        filename = safe_filename(original_name or file_path.name)
        ext = file_path.suffix.lower()
        file_hash = sha256_file(file_path)
        mime_type = guess_mime(file_path)
        warnings: list[str] = []

        if ext not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported file type '{ext}'. Supported: {sorted(self.SUPPORTED_EXTENSIONS)}")

        try:
            if ext == ".pdf":
                pages = self._process_pdf(file_path)
            elif ext in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
                pages = [self._ocr_image_page(file_path, page_number=1)]
            elif ext in {".txt", ".md"}:
                text = file_path.read_text(encoding="utf-8", errors="replace")
                pages = [PageExtraction(1, clean_text(text), "plain_text", confidence=None, warnings=[])]
            elif ext == ".docx":
                pages = [PageExtraction(1, clean_text(self._extract_docx(file_path)), "docx_text", confidence=None)]
            else:
                pages = []
        except Exception as exc:
            pages = [PageExtraction(1, "", "failed", confidence=0.0, warnings=[f"Extraction failed: {exc}"])]
            warnings.append(f"Extraction failed: {exc}")

        if not pages:
            pages = [PageExtraction(1, "", "failed", confidence=0.0, warnings=["No pages extracted."])]

        all_text = "\n\n".join(p.text for p in pages)
        if not all_text.strip():
            warnings.append("No usable text extracted. Document may be handwritten, blank, encrypted, or too noisy.")

        structured_fields = extract_structured_fields(all_text)

        low_conf_pages = [
            p.page_number for p in pages
            if p.confidence is not None and p.confidence < settings.min_ocr_confidence
        ]
        if low_conf_pages:
            warnings.append(f"Low OCR confidence on pages: {low_conf_pages}. Treat extracted text cautiously.")

        return ProcessedDocument(
            matter_id=matter_id,
            filename=filename,
            file_hash=file_hash,
            mime_type=mime_type,
            pages=pages,
            structured_fields=structured_fields,
            warnings=warnings,
        )

    def _process_pdf(self, path: Path) -> list[PageExtraction]:
        pages: list[PageExtraction] = []
        doc = fitz.open(path)
        if doc.is_encrypted:
            try:
                doc.authenticate("")
            except Exception:
                return [PageExtraction(1, "", "failed", 0.0, ["Encrypted PDF could not be opened."])]

        for idx, page in enumerate(doc, start=1):
            warnings: list[str] = []
            digital_text = clean_text(page.get_text("text") or "")

            if len(digital_text) >= 40:
                pages.append(PageExtraction(idx, digital_text, "digital_text", confidence=None, warnings=warnings))
                continue

            if not self._tesseract_available():
                warning = "Page appears scanned or text is sparse, but Tesseract OCR is unavailable."
                text = digital_text
                pages.append(PageExtraction(idx, text, "digital_text_sparse", confidence=None, warnings=[warning]))
                continue

            try:
                image = self._render_pdf_page(page)
                ocr_text, conf = self._ocr_pil_image(image)
                combined = clean_text("\n".join([digital_text, ocr_text]).strip())
                method = "ocr" if not digital_text else "digital_text_plus_ocr"
                if conf < settings.min_ocr_confidence:
                    warnings.append(
                        f"Low OCR confidence ({conf:.1f}). Some words may be unclear; do not rely without review."
                    )
                if "[UNCLEAR]" in combined:
                    warnings.append("OCR output contains unclear segments.")
                pages.append(PageExtraction(idx, combined, method, confidence=conf, warnings=warnings))
            except Exception as exc:
                warnings.append(f"OCR failed: {exc}")
                pages.append(PageExtraction(idx, digital_text, "digital_text_sparse", confidence=0.0, warnings=warnings))

        doc.close()
        return pages

    def _render_pdf_page(self, page: fitz.Page, dpi: int = 220) -> Image.Image:
        zoom = dpi / 72
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return Image.open(io.BytesIO(pix.tobytes("png")))

    def _ocr_image_page(self, path: Path, page_number: int) -> PageExtraction:
        if not self._tesseract_available():
            return PageExtraction(
                page_number=page_number,
                text="",
                method="failed",
                confidence=0.0,
                warnings=["Tesseract OCR is unavailable; image could not be read."],
            )
        image = Image.open(path)
        text, conf = self._ocr_pil_image(image)
        warnings = []
        if conf < settings.min_ocr_confidence:
            warnings.append(f"Low OCR confidence ({conf:.1f}).")
        return PageExtraction(page_number, text, "ocr", conf, warnings)

    def _ocr_pil_image(self, image: Image.Image) -> tuple[str, float]:
        import pytesseract
        import numpy as np
        import cv2

        if image.mode != "RGB":
            image = image.convert("RGB")
        arr = np.array(image)

        # Advanced preprocessing for noisy/low-res scans and photo documents
        gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
        h, w = gray.shape
        
        # 1. Upscale low-resolution images for better OCR accuracy
        if max(h, w) < 1600:
            scale = max(2.0, 1600 / max(h, w))
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        
        # 2. Aggressive contrast enhancement (CLAHE with higher clip limit for extreme cases)
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(6, 6))
        gray = clahe.apply(gray)
        
        # 3. Histogram equalization for additional contrast boost
        gray = cv2.equalizeHist(gray)
        
        # 4. Perspective correction attempt (helps with photo documents taken at angles)
        try:
            edges = cv2.Canny(gray, 50, 150)
            lines = cv2.HoughLinesP(edges, 1, np.pi/180, 50, minLineLength=50, maxLineGap=10)
            if lines is not None and len(lines) > 0:
                angles = []
                for line in lines[:10]:
                    x1, y1, x2, y2 = line[0]
                    angle = np.arctan2(y2 - y1, x2 - x1) * 180 / np.pi
                    angles.append(angle)
                if angles:
                    median_angle = np.median(angles)
                    if abs(median_angle) > 5:
                        h_temp, w_temp = gray.shape
                        gray = cv2.warpAffine(
                            gray, 
                            cv2.getRotationMatrix2D((w_temp/2, h_temp/2), median_angle, 1.0),
                            (w_temp, h_temp)
                        )
        except:
            pass
        
        # 5. Noise reduction with bilateral filtering (preserves edges better than blur)
        gray = cv2.bilateralFilter(gray, 11, 85, 85)
        
        # 6. Additional aggressive denoising for very noisy images
        gray = cv2.fastNlMeansDenoising(gray, None, h=20, templateWindowSize=7, searchWindowSize=21)
        
        # 7. Median filter to remove salt-and-pepper noise
        gray = cv2.medianBlur(gray, 3)
        
        # 8. Aggressive adaptive threshold for better text separation (tighter neighborhood)
        thresh = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 15, 5
        )
        
        # 9. Morphological operations with more iterations to clean up text
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=2)
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel, iterations=1)
        
        # 10. Erosion and dilation to strengthen text strokes
        kernel_strong = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 1))
        thresh = cv2.dilate(thresh, kernel_strong, iterations=1)

        pil = Image.fromarray(thresh)

        # Orientation detection with fallback strategy
        orientation_corrected = False
        try:
            osd = pytesseract.image_to_osd(pil)
            if "Rotate: 90" in osd:
                pil = pil.rotate(270, expand=True)
                orientation_corrected = True
            elif "Rotate: 180" in osd:
                pil = pil.rotate(180, expand=True)
                orientation_corrected = True
            elif "Rotate: 270" in osd:
                pil = pil.rotate(90, expand=True)
                orientation_corrected = True
        except Exception:
            pass

        # Try multiple PSM modes and pick the best result (higher confidence)
        best_text = ""
        best_conf = 0.0
        
        # PSM modes for different document types:
        # PSM 6: Assume single block of text (default, good for documents)
        # PSM 3: Fully automatic segmentation (good for mixed layouts)
        # PSM 11: Sparse text (good for documents with lots of whitespace)
        # PSM 1: Auto-orientation detection + page segmentation
        psm_modes = ["--psm 6", "--psm 3", "--psm 11", "--psm 1"]
        
        for psm_config in psm_modes:
            try:
                data = pytesseract.image_to_data(
                    pil, 
                    output_type=pytesseract.Output.DICT, 
                    config=f"{psm_config} --oem 3"  # OEM 3: use both legacy and neural engine
                )
                
                words: list[str] = []
                confidences: list[float] = []
                
                for raw_word, raw_conf in zip(data.get("text", []), data.get("conf", [])):
                    word = str(raw_word).strip()
                    if not word:
                        continue
                    try:
                        conf = float(raw_conf)
                    except Exception:
                        conf = -1.0
                    
                    if conf >= 0:
                        confidences.append(conf)
                    
                    # Mark low-confidence words (lowered threshold to 20 for extreme cases)
                    if 0 <= conf < 20:
                        words.append("[UNCLEAR]")
                    else:
                        words.append(word)
                
                text = clean_text(" ".join(words))
                avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
                
                # Prefer result with higher confidence and non-empty text
                if avg_conf > best_conf and text.strip():
                    best_text = text
                    best_conf = avg_conf
                    
            except Exception as e:
                logger.debug("PSM mode %s failed: %s", psm_config, e)
                continue
        
        # If no PSM mode produced good results, try with different thresholds
        if not best_text.strip():
            logger.warning("No text found with standard preprocessing. Trying aggressive alternative...")
            try:
                # Try with inverted colors (for white text on dark background)
                thresh_inv = cv2.bitwise_not(thresh)
                pil_inv = Image.fromarray(thresh_inv)
                
                data = pytesseract.image_to_data(
                    pil_inv,
                    output_type=pytesseract.Output.DICT,
                    config="--psm 6 --oem 3"
                )
                
                words = []
                confidences = []
                for raw_word, raw_conf in zip(data.get("text", []), data.get("conf", [])):
                    word = str(raw_word).strip()
                    if word:
                        words.append(word)
                        try:
                            confidences.append(float(raw_conf))
                        except:
                            pass
                
                if words:
                    best_text = clean_text(" ".join(words))
                    best_conf = sum(confidences) / len(confidences) if confidences else 0.0
                    logger.info("Successfully extracted text using inverted threshold")
            except Exception as e:
                logger.debug("Inverted threshold attempt failed: %s", e)
        
        # Last resort fallback: use PSM 6 with raw OCR on original image
        if not best_text.strip():
            logger.warning("Still no text found. Attempting direct OCR on original image...")
            try:
                original_pil = Image.fromarray(gray)
                data = pytesseract.image_to_data(
                    original_pil,
                    output_type=pytesseract.Output.DICT,
                    config="--psm 6 --oem 3"
                )
                
                words = []
                confidences = []
                for raw_word, raw_conf in zip(data.get("text", []), data.get("conf", [])):
                    word = str(raw_word).strip()
                    if word:
                        words.append(word)
                        try:
                            confidences.append(float(raw_conf))
                        except:
                            pass
                
                if words:
                    best_text = clean_text(" ".join(words))
                    best_conf = sum(confidences) / len(confidences) if confidences else 0.0
                    logger.info("Successfully extracted text from grayscale image")
            except Exception as e:
                logger.warning("Direct OCR fallback failed: %s", e)
        
        return best_text, best_conf


    def _extract_docx(self, path: Path) -> str:
        from docx import Document

        doc = Document(path)
        parts: list[str] = []
        for paragraph in doc.paragraphs:
            if paragraph.text.strip():
                parts.append(paragraph.text)
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
        return "\n".join(parts)

    def _tesseract_available(self) -> bool:
        return shutil.which("tesseract") is not None
