"""Creates the JSON documents in `data/documents/`, shaped like the client's extraction output."""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zlib import crc32

from claims.data.scenarios import DATA_DIR, YEAR, ZONE, ClaimSpec, DocumentSpec, NewEmail
from claims.knowledge.checklist import load_requirements, required_documents
from claims.knowledge.verify import check_document
from claims.models import Claim, Document, ExtractedField, Verification
from claims.rules import load_config


def create_documents(claims: list[ClaimSpec], new_emails: list[NewEmail]) -> list[Document]:
    documents = []
    for claim in claims:
        received: list[Document] = []
        for step in claim.steps:
            for spec in _expand(step.documents, claim, received):
                received.append(_create(spec, claim, step.at, len(received) + 1, processed=True))
        for email in new_emails:
            if email.claim == claim.id:
                for spec in _expand(email.documents, claim, received):
                    received.append(_create(spec, claim, email.at, len(received) + 1, processed=False))
        documents += received
    return documents


def demo_document(claim: Claim, kind: str, at: datetime, number: int) -> Document:
    """A complete document for the demo mailbox, for when the claimant attaches one. The agent still has to check it."""
    found = int(claim.claim_id.split("-")[2])
    spec = ClaimSpec(
        id=found, handler=claim.handler_id, name=claim.policyholder_name, vehicle="", plate=f"SYN-{100 + found}",
        circumstances=tuple(claim.circumstances), loss_date=claim.loss_date or at.astimezone(ZONE).date(),
        place="Garden Street, Northfield", report="See my email.", brief="", expect="on_track",
        intake={"opened": at}, driver=claim.driver_name, injured=claim.injured_name, estimate=1800 + found * 137 % 4000,
    )
    facts = {name: value for name in ("claim_id", "policy_number", "vin") if (value := getattr(claim, name))}
    facts = {name: value for name, value in facts.items() if name in _values(kind, spec, at)}
    return _create(DocumentSpec(type=kind, fields=facts), spec, at, number, processed=False)


def write_documents(documents: list[Document], folder: Path = DATA_DIR) -> None:
    target = folder / "documents"
    target.mkdir(exist_ok=True)
    for old in target.glob("DOC-*.json"):
        old.unlink()
    for document in documents:
        path = target / f"{document.document_id}.json"
        path.write_text(document.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")


def read_documents(folder: Path = DATA_DIR) -> list[Document]:
    paths = sorted((folder / "documents").glob("DOC-*.json"))
    return [Document.model_validate_json(path.read_text(encoding="utf-8")) for path in paths]


def _expand(specs: tuple[DocumentSpec, ...], claim: ClaimSpec, received: list[Document]) -> list[DocumentSpec]:
    """Replace "required" with every required document that has no usable copy yet."""
    named = [spec for spec in specs if spec.type != "required"]
    if len(named) == len(specs):
        return named
    have = {spec.type for spec in named} | {d.type for d in received if d.verification is not Verification.REJECTED}
    rules = load_requirements()["documents"]
    return named + [
        DocumentSpec(type=kind, by_handler=rules[kind].get("handler_only", False))
        for kind in required_documents(claim.circumstances)
        if kind not in have
    ]


def _create(spec: DocumentSpec, claim: ClaimSpec, at: datetime, number: int, *, processed: bool) -> Document:
    document_id = f"DOC-{claim.id:05}-{number:02}"
    fields = {}
    for name, value in (_values(spec.type, claim, at) | spec.fields).items():
        if value is None:
            continue
        # Varies between 0.92 and 0.99, but is the same every time.
        extracted = {"value": value, "confidence": (92 + crc32(f"{document_id}{name}".encode()) % 8) / 100}
        if isinstance(value, dict):
            extracted |= value
        fields[name] = ExtractedField(**extracted)

    document = Document(
        document_id=document_id,
        claim_id=claim.claim_id,
        type=spec.type,
        source_file=f"{spec.type}_{claim.id:05}_{number:02}.pdf",
        received_at=at,
        verification=Verification.PENDING,
        fields=fields,
        text=_text(spec.type, fields),
    )
    if not processed:
        return document
    if spec.rejected or spec.by_handler:
        return document.evolve(
            verification=Verification.REJECTED if spec.rejected else Verification.VERIFIED,
            verification_set_by=claim.handler,
            verification_reason=spec.rejected,
        )
    return check_document(claim.new_claim(), document, load_config().minimum_extraction_confidence)


def _text(kind: str, fields: dict[str, ExtractedField]) -> str:
    title = load_requirements()["documents"].get(kind, {"name": kind.replace("_", " ").capitalize()})["name"]
    lines = [title.upper()]
    for name, field in fields.items():
        value = ", ".join(field.value) if isinstance(field.value, list) else field.value
        if isinstance(value, bool):
            value = "Yes" if value else "No"
        lines.append(f"{name.replace('_', ' ').capitalize()}: {value}")
    return "\n".join(lines)


def _values(kind: str, claim: ClaimSpec, at: datetime) -> dict[str, Any]:
    """Complete, correct values for one type of document."""
    number = claim.id
    received = at.astimezone(ZONE).date()
    prepared = max(received - timedelta(days=1), claim.loss_date).isoformat()
    loss = claim.loss_date.isoformat()
    driver = claim.driver or claim.name
    injured = claim.injured or claim.name
    parts, labor, paint = (round(claim.estimate * share, 2) for share in (0.52, 0.3, 0.11))
    shop = "Harbor Street Auto Body"
    ids = {"claim_id": claim.claim_id, "vin": claim.vin}

    match kind:
        case "claim_form":
            return {
                "claim_id": claim.claim_id, "policy_number": claim.policy_number, "loss_date": loss,
                "loss_time": "17:40", "loss_location": claim.place, "description": claim.report.split("\n")[0],
                "vehicle_use": "Personal", "people_involved": sorted({claim.name, driver, injured}),
                "signature": True, "signed_date": prepared,
            }
        case "drivers_license":
            return {"driver_name": driver, "license_number": f"S{4100000 + number * 613}", "expiry_date": "2029-05-31"}
        case "damage_photos":
            return {"photo_count": 6, "license_plate": claim.plate, "odometer": 21000 + number * 1370}
        case "police_report":
            return {
                "report_number": f"26-{50000 + number * 91}", "police_department": f"{claim.place.split(', ')[-1]} Police",
                "loss_date": loss, "vin": claim.vin,
            }
        case "repair_estimate":
            return {
                "vin": claim.vin, "shop_name": shop, "shop_contact": "555-0142", "estimate_date": prepared,
                "parts": parts, "labor": labor, "paint": paint,
                "tax": round(claim.estimate - parts - labor - paint, 2), "total": claim.estimate,
            }
        case "appraisal":
            return {"vin": claim.vin, "appraiser_name": "Northfield Appraisals", "vehicle_value": claim.estimate}
        case "other_driver_details":
            return {
                "other_driver_name": "Alan Pierce", "other_driver_phone": "555-0177",
                "other_license_plate": f"SYN-{300 + number}", "other_insurer": "Example Mutual",
                "other_policy_number": f"EM-{88000 + number}",
            }
        case "theft_affidavit":
            return ids | {
                "loss_date": loss, "last_seen_location": claim.place, "key_holders": [claim.name],
                "vehicle_condition": "Good, no earlier damage", "signature": True, "notarized": True,
            }
        case "vehicle_title":
            return {
                "vin": claim.vin, "title_number": f"T-{610000 + number}", "owner_names": [claim.name], "signature": True,
            }
        case "vehicle_keys":
            return {"key_count": 2}
        case "loan_details":
            return {
                "policyholder_name": claim.name, "lender_name": "Example Credit Union", "lender_phone": "555-0120",
                "account_number": f"LN-{9000 + number}",
            }
        case "odometer_statement":
            return {"vin": claim.vin, "mileage": 21000 + number * 1370, "signature": True}
        case "power_of_attorney":
            return ids | {"owner_names": [claim.name], "signature": True}
        case "injury_application":
            return {
                "claim_id": claim.claim_id, "injured_name": injured, "loss_date": loss,
                "injury_description": "Neck and shoulder strain", "treatment": "Physical therapy twice a week",
                "medical_providers": ["Lakeside Clinic"], "other_insurance": "None", "signature": True,
            }
        case "medical_authorization":
            return {
                "claim_id": claim.claim_id, "injured_name": injured, "signature": True, "signed_date": prepared,
                "expiry_date": f"{YEAR + 1}-12-31",
            }
        case "medical_bills":
            return {
                "injured_name": injured, "provider_name": "Lakeside Clinic", "service_date": prepared,
                "treatment": "Examination and X-ray", "charge": 640.0,
            }
        case "wage_verification":
            return {
                "claim_id": claim.claim_id, "injured_name": injured, "employer_name": "Example Logistics",
                "pay_rate": "$28.50 per hour", "usual_hours": "40 hours a week", "absence_start": prepared,
            }
        case "towing_receipts":
            return {"vin": claim.vin, "company_name": "Metro Towing", "service_date": loss, "amount": 185.0}
    raise ValueError(f"No example values for {kind}")
