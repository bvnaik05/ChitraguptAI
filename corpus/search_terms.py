import re
from unicodedata import normalize


POLICY_GLOSSARY = (
    (r"शिकायत|परिवाद", "grievance redress mechanism"),
    (r"विशेष\s+(?:शैक्षिक\s+)?आवश्यकत", "learners with special needs"),
    (r"(?:डिजिटल|वेब)\s+पहु[ँं]?च|सुगम्यता|अभिगम्यता", "accessibility standards"),
    (r"(?:शैक्षणिक|शैक्षिक|अकादमिक)\s+(?:लेखा[ -]?परीक्षा|ऑडिट)", "academic audit"),
    (r"शिक्षार्थी सहायता|अधिगम सहायता", "learner support services"),
    (r"स्व[ -]?अध्ययन|स्वाध्याय", "self-learning"),
)
EXTERNAL_PARTY = re.compile(r"बाहरी|तृतीय पक्ष|तीसरे पक्ष")


def policy_terms(query):
    text = normalize("NFC", query)
    terms = [english for hindi, english in POLICY_GLOSSARY if re.search(hindi, text)]
    if "academic audit" in terms and EXTERNAL_PARTY.search(text):
        terms.append("third party academic audit")
    return terms


def expand_query(query):
    return " ".join((query, *policy_terms(query)))
