"""The approved templates. Code fills them in, so an automatic email never contains text written by an LLM."""

from typing import Any

from claims.models import Contact, EmailType, WaitingOn


def receipt(contact: Contact) -> tuple[str, str]:
    return "We received your email", _letter(
        contact, "We have received your email and added it to your claim. This is not a decision about your claim."
    )


def acknowledgement(contact: Contact, claim_id: str, handler: str) -> tuple[str, str]:
    """Not automatic: the handler approves it, because it introduces them."""
    return "We received your claim", _letter(
        contact,
        f"We have received your claim. Its number is {claim_id}. Please include it in every message.",
        "I am your claims handler. I will check your coverage next and then tell you which documents we need.",
        signed=handler,
    )


def document_reminder(contact: Contact, facts: dict[str, Any], *, is_reply: bool = True) -> tuple[str, str]:
    """`facts` comes from `gather_facts`. The reason a document was rejected is internal, so it is left out."""
    parts = ["Thank you for your email." if is_reply else "We are ready to collect the documents for your claim."]
    if facts["send"]:
        parts += ["We still need these documents:", *map(_item, facts["send"])]
    if facts["resend"]:
        parts += ["We could not accept the copy we received of these documents. Please send them again:"]
        parts += map(_item, facts["resend"])
    if facts["being_checked"]:
        parts.append(f"We have these and are checking them, so please don't send them again: {_names(facts['being_checked'])}.")
    if facts["accepted"]:
        parts.append(f"We have accepted: {_names(facts['accepted'])}.")
    if facts["send"] or facts["resend"]:
        parts.append("You can reply to this email with the documents attached.")
    else:
        parts.append("You don't need to send any other documents right now.")
    return "Documents for your claim", _letter(contact, *parts)


def follow_up(contact: Contact) -> tuple[str, str]:
    return "Following up on your claim", _letter(
        contact,
        "We have not heard back from you. Please reply with the items we asked for, or tell us if you have already "
        "sent them.",
    )


TEMPLATE_IDS = {
    EmailType.RECEIPT: "receipt",
    EmailType.DOCUMENT_REMINDER: "document_reminder",
    EmailType.FOLLOW_UP: "follow_up",
}


def _letter(contact: Contact, *parts: str, signed: str = "Claims team") -> str:
    # A third party may be a company, so its whole name is used.
    name = contact.name if contact.party is WaitingOn.THIRD_PARTY else contact.name.split()[0]
    return "\n\n".join([f"Dear {name},", *parts, signed])


def _item(document: dict[str, Any]) -> str:
    """Leaves out the title line and "Needed ...", because code already knows this claim needs it."""
    lines = [line.strip() for line in document["instructions"].splitlines()[1:]]
    return "\n".join([document["name"].upper(), *(line for line in lines if line and not line.startswith("Needed "))])


def _names(names: list[str]) -> str:
    return ", ".join(name[0].lower() + name[1:] for name in names)
