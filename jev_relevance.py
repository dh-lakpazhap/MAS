"""Optional Jev decision API for *article* relevance; never used for clinical advice.

The host retains every candidate regardless of the model's score. API access
requires an explicit search-tab checkbox and a user-provided key.
"""
import json
from urllib.request import Request, urlopen
from final_chat.settings import get_setting

API_URL = "https://api.typesafe.ai/v1/systemone"
DEFAULT_MODEL = "jev-latest"


def _call(payload, api_key):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(API_URL, body, {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    })
    with urlopen(request, timeout=8) as response:
        return json.load(response)


def score_article(item, *, api_key=None, model=None, transport=None):
    """Return a bounded semantic relevance annotation, not a medical score."""
    key = api_key or get_setting("TYPESAFE_API_KEY")
    if not key:
        raise ValueError("TYPESAFE_API_KEY is required for Jev")
    state = f"Title: {item['title']}\nAbstract: {item['abstract']}"[:4500]
    payload = {
        "model": model or get_setting("JEV_MODEL", DEFAULT_MODEL),
        "state": state,
        "questions": {
            "topic": {
                "type": "choice",
                "instructions": "Does this publication study AI or machine learning applied to ECG signals for atrial fibrillation? Evaluate the article topic, not a patient's health.",
                "criteria": {
                    "relevant": "The article directly studies AI/ML and atrial fibrillation using ECG signals.",
                    "unrelated": "It does not study both AI/ML and atrial fibrillation from ECG.",
                    "unclear": "The abstract does not establish whether the article meets both criteria.",
                },
            }
        },
    }
    response = (transport or _call)(payload, key)
    answer = response["answers"]["topic"]
    if answer.get("type") != "choice" or answer.get("choice") not in payload["questions"]["topic"]["criteria"]:
        raise ValueError("Unexpected Jev response")
    return {
        "choice": answer["choice"],
        "confidence": answer.get("confidence"),
        "probabilities": answer.get("probabilities", {}),
        "model": response.get("model", payload["model"]),
    }
