"""Sending and approvals. Import from here: `from claims.approvals import ClaimDesk`."""

from claims.approvals.desk import ClaimBusy, ClaimDesk, NotAllowed, open_checkpointer
from claims.approvals.queues import DocumentToCheck, DraftToApprove, MoveToConfirm, Queue, read_queue
from claims.approvals.send import Mailer, SimulatedMailer
from claims.approvals.workflow import DeskContext

__all__ = [
    "ClaimBusy", "ClaimDesk", "DeskContext", "DocumentToCheck", "DraftToApprove", "Mailer", "MoveToConfirm", "NotAllowed", "Queue",
    "SimulatedMailer", "open_checkpointer", "read_queue",
]
