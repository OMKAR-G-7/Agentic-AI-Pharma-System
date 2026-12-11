"""Optional pharmacist-only OCR preparation. Recognition output is always unverified."""

import csv
from io import StringIO
from pathlib import Path
import re
import subprocess
from threading import BoundedSemaphore


from PIL import Image, UnidentifiedImageError

from app.config import PRESCRIPTION_OCR_BINARY, PRESCRIPTION_OCR_TIMEOUT

_slot = BoundedSemaphore(1)
LABELLED_FIELD = re.compile(
    r"^(patient(?: name)?|doctor(?: name)?|prescription date|medicine|strength|"
    r"dosage instructions|duration|registration(?: number)?)\s*:\s*(.+)$",
    re.IGNORECASE,
)


def parse_recognition(tsv):
    lines = {}
    for row in csv.DictReader(StringIO(tsv), delimiter="\t"):
        if row.get("level") != "5" or not row.get("text", "").strip():
            continue
        try:
            score = float(row["conf"])
        except (ValueError, TypeError, KeyError):
            score = -1.0
        group = tuple(row.get(key) for key in ("page_num", "block_num", "par_num", "line_num"))
        lines.setdefault(group, []).append((row["text"].strip(), score if 0 <= score <= 100 else None))

    result = []
    for words in lines.values():
        text = " ".join(word for word, _ in words)
        confidence = min(score for _, score in words) if all(score is not None for _, score in words) else None
        match = LABELLED_FIELD.match(text)
        result.append({
            "text": text,
            "confidence": confidence,
            "uncertain": confidence is None or confidence < 75,
            "label": match[1].casefold() if match else None,
            "value": match[2] if match else None,
        })
    return {"status": "UNVERIFIED", "lines": result[:500], "truncated": len(result) > 500}


def extract_prescription_text(file_path, media_type):
    if not PRESCRIPTION_OCR_BINARY:
        raise RuntimeError("Local prescription OCR is disabled.")
    executable = Path(PRESCRIPTION_OCR_BINARY)
    if not executable.is_absolute() or not executable.is_file() or executable.stem.casefold() != "tesseract":
        raise RuntimeError("Local OCR executable is unavailable.")
    if media_type not in {"image/png", "image/jpeg"}:
        raise ValueError("Local OCR supports PNG and JPEG documents. Review PDFs manually.")
    if file_path.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("The image exceeds the OCR size limit.")
    try:
        with Image.open(file_path) as image:
            if image.format not in {"PNG", "JPEG"} or image.width * image.height > 12_000_000:
                raise ValueError("Unsupported OCR image format or dimensions.")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as error:
        raise ValueError("The prescription image could not be read safely.") from error
    if not _slot.acquire(blocking=False):
        raise RuntimeError("Another OCR extraction is running. Try again shortly.")
    try:
        completed = subprocess.run(
            [str(executable), str(file_path.resolve()), "stdout", "-l", "eng", "tsv"],
            capture_output=True, timeout=PRESCRIPTION_OCR_TIMEOUT, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("Local OCR did not finish successfully.") from None
    finally:
        _slot.release()
    if len(completed.stdout) > 256 * 1024:
        raise RuntimeError("The OCR result exceeds the supported size.")
    return parse_recognition(completed.stdout.decode("utf-8", errors="replace"))
