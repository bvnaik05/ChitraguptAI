import re
from unicodedata import normalize

from corpus.investigation_tools import IdentifierLookup, ProvisionLookup
from corpus.lineage_catalog import PROVISIONS
from corpus.review import NUMBER_PATTERN


class ChangeLookup(ProvisionLookup):
    """Find what changed at the start of this academic year."""


PROVISION_NAMES = {key.casefold(): key for key in PROVISIONS}
PROVISION_NAMES.update({label.casefold(): key for key, label in PROVISIONS.items()})
PROVISION_NAMES["odl eligibility threshold"] = next(
    key for key, label in PROVISIONS.items() if label.endswith("ODL eligibility threshold")
)
IDENTIFIER = re.compile(rf"(?:notification(?: number)? )?({NUMBER_PATTERN})", re.IGNORECASE)
PERIOD = r"(?:the )?(?:academic year )?(?P<year>\d{4})(?:-(?P<end>\d{2}|\d{4}))?"
DIRECT = re.compile(
    rf"(?:(?:show|find) (?:the )?|what wording applied to (?:the )?)?"
    rf"(?P<provision>.+?) (?:in|for) {PERIOD}"
)
CHANGE = re.compile(
    rf"(?:how did (?:the )?(?P<subject>.+?) change|"
    rf"what changed (?:in|for) (?:the )?(?P<target>.+?)) in {PERIOD}"
)


def route_intent(question: str) -> IdentifierLookup | ProvisionLookup | None:
    text = " ".join(normalize("NFKC", question).casefold().split())
    text = text.translate(str.maketrans("–—०१२३४५६७८९", "--0123456789")).rstrip("?.! ")
    identifier = IDENTIFIER.fullmatch(text)
    if identifier:
        return IdentifierLookup(number=identifier[1])

    change = CHANGE.fullmatch(text)
    match = change or DIRECT.fullmatch(text)
    if not match:
        return None
    parts = match.groupdict()
    provision_id = PROVISION_NAMES.get(parts.get("provision") or parts.get("subject") or parts.get("target"))
    year, end = int(parts["year"]), parts["end"]
    if not provision_id or not 2020 <= year <= 2100:
        return None
    if end and end not in (str(year + 1), str(year + 1)[-2:]):
        return None
    lookup = ChangeLookup if change else ProvisionLookup
    return lookup(provision_id=provision_id, academic_year=year)
