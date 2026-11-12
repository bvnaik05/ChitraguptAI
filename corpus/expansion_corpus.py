import json
from hashlib import sha256
from importlib.metadata import version
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from corpus.catalog import artifact_directory
from corpus.extract import extract_native, read_source_pdf
from corpus.import_source import ROOT, fetch_source, save_pdf


MANIFEST = ROOT / "corpus" / "expansion-sources.json"


class ExpansionSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")
    family: Literal["academic-standards", "distance-learning", "institutional-governance"]
    title: str = Field(min_length=1)
    url: str = Field(pattern=r"^https://www\.ugc\.gov\.in/[A-Za-z0-9_/%.,()~-]+\.[pP][dD][fF]$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def load_sources(manifest):
    sources = [ExpansionSource.model_validate(item) for item in json.loads(manifest)]
    if not sources or any(len({getattr(source, key) for source in sources}) != len(sources)
                          for key in ("id", "url", "sha256")):
        raise ValueError("The expansion manifest needs distinct source IDs, URLs, and checksums.")
    return sources


def load_pages(source):
    try:
        data = read_source_pdf(source.sha256, edition_id=source.id)
    except FileNotFoundError:
        data = fetch_source(source.url)
        if sha256(data).hexdigest() != source.sha256:
            raise ValueError(f"{source.id} differs from the reviewed PDF.")
        directory = artifact_directory(source.sha256, edition_id=source.id).parent
        save_pdf(data, source.url, directory, edition_id=source.id)
        data = read_source_pdf(source.sha256, edition_id=source.id)

    _, _, extraction = extract_native(data)
    pages = extraction["pages"]
    if not any(page["text"] for page in pages):
        raise ValueError(f"{source.id} needs OCR before it can be indexed.")
    return pages


def page_coverage(source, pages):
    return {"id": source.id, "family": source.family, "sha256": source.sha256,
            "pages": len(pages), "pages_without_text": [page["page"] for page in pages if not page["text"]]}


if __name__ == "__main__":
    manifest = MANIFEST.read_bytes()
    report = {"manifest_sha256": sha256(manifest).hexdigest(), "parser_version": version("pypdfium2"),
              "sources": [page_coverage(source, load_pages(source)) for source in load_sources(manifest)]}
    print(json.dumps(report, indent=2))
