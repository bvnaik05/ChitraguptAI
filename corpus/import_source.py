import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import HTTPRedirectHandler, build_opener


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_ROOT = Path(os.environ.get("CHITRAGUPT_ARTIFACT_ROOT", ROOT / "artifacts"))
EDITION_ID = "ugc-odl-online-2020"
MAX_BYTES = 20 * 1024 * 1024


class RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("The source redirected away from the manifest URL.")


def import_source():
    manifest = json.loads((ROOT / "corpus" / "sources.json").read_text(encoding="utf-8"))
    edition = next(edition for edition in manifest["editions"] if edition["id"] == EDITION_ID)
    source_url = edition["source_url"]
    return save_pdf(fetch_source(source_url), source_url, ARTIFACT_ROOT / EDITION_ID)


def fetch_source(source_url):
    with build_opener(RejectRedirects()).open(source_url, timeout=30) as response:
        return response.read(MAX_BYTES + 1)


def save_pdf(pdf: bytes, source_url: str, directory: Path, *, edition_id=EDITION_ID) -> Path:
    if len(pdf) > MAX_BYTES:
        raise ValueError("The source PDF exceeds 20 MiB.")
    # Envelope check only. The extraction step will validate the PDF structure.
    if not pdf.startswith(b"%PDF-") or not pdf.rstrip().endswith(b"%%EOF"):
        raise ValueError("The source is missing a PDF header or end marker.")
    return save_artifact(pdf, source_url, directory, edition_id, "pdf")


def save_artifact(data, source_url, directory, edition_id, extension):
    checksum = hashlib.sha256(data).hexdigest()
    version = directory / checksum
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as temporary:
        staged = Path(temporary) / "version"
        staged.mkdir()
        (staged / f"source.{extension}").write_bytes(data)
        metadata = {
            "edition_id": edition_id,
            "source_url": source_url,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "sha256": checksum,
            "file_version": checksum,
        }
        (staged / "metadata.json").write_text(
            json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
        )
        try:
            staged.rename(version)
        except OSError:
            if not version.is_dir():
                raise

    return version


if __name__ == "__main__":
    print(import_source())
