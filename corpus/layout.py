import argparse
import subprocess
from importlib.metadata import version

from docling.datamodel.base_models import ConversionStatus, InputFormat
from docling.datamodel.object_detection_engine_options import TransformersObjectDetectionEngineOptions
from docling.datamodel.pipeline_options import (
    AcceleratorOptions,
    LayoutObjectDetectionOptions,
    PdfPipelineOptions,
    TesseractCliOcrOptions,
)
from docling.document_converter import DocumentConverter, PdfFormatOption

from corpus.catalog import connect
from corpus.extract import MAX_PAGES, run_extraction
from corpus.import_source import MAX_BYTES, ROOT


def extract_layout(path):
    options = PdfPipelineOptions(
        ocr_options=TesseractCliOcrOptions(lang=["eng", "hin"]),
        accelerator_options=AcceleratorOptions(device="cpu", num_threads=2),
        layout_options=LayoutObjectDetectionOptions(
            engine_options=TransformersObjectDetectionEngineOptions(compile_model=False),
        ),
        layout_batch_size=1,
        document_timeout=300,
    )
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )
    result = converter.convert(
        path, raises_on_error=False, max_num_pages=MAX_PAGES, max_file_size=MAX_BYTES
    )
    if result.status not in {ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS}:
        raise ValueError(f"Layout conversion ended with {result.status.value}.")

    document = result.document
    readable = {
        span.page_no
        for item in document.texts
        if item.text.strip()
        for span in item.prov
    }
    if not readable:
        raise ValueError("OCR and layout found no readable text.")
    missing = result.input.page_count - len(readable)
    data = document.export_to_dict()
    if missing:
        return "partial", f"{missing} page(s) have no text blocks.", data
    if result.status == ConversionStatus.PARTIAL_SUCCESS:
        return "partial", "Layout conversion did not finish. Review the extracted pages.", data
    return "ready", None, data


def extract_with_ocr(path):
    # The processing boundary records library and OCR failures as visible outcomes.
    try:
        return extract_layout(path)
    except Exception as error:
        raise ValueError(f"Layout extraction failed ({type(error).__name__}): {error}") from error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract PDF layout and use OCR on scans.")
    parser.add_argument("checksum")
    args = parser.parse_args()
    try:
        engine = subprocess.check_output(
            ["tesseract", "--version"], encoding="utf-8", timeout=10
        ).splitlines()[0]
    except (OSError, subprocess.SubprocessError):
        engine = "tesseract unavailable"

    with connect() as connection:
        connection.execute((ROOT / "corpus" / "extraction.sql").read_text(encoding="utf-8"))
        run_id, status, detail = run_extraction(
            connection, args.checksum, "layout",
            f"docling {version('docling')}; {engine}; eng+hin", extract_with_ocr,
        )
    print(run_id, status, detail or "")
    raise SystemExit(status == "failed")
