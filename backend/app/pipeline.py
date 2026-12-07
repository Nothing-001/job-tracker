"""Status changes and timeline entries, shared by the API and the background email sync."""

from datetime import date

from .models import Application, ApplicationEvent, RoleType, Status

# Statuses that mean "nothing has happened yet", so adding a round should advance them.
EARLY = {Status.wishlist, Status.applied}
# Reaching any of these means the application was sent.
SENT = {Status.applied, Status.oa, Status.interviewing, Status.offer, Status.rejected, Status.ghosted}
# Forward progress order; closed states sit outside it.
RANK = {Status.wishlist: 0, Status.applied: 1, Status.oa: 2, Status.interviewing: 3, Status.offer: 4}
CLOSED = {Status.rejected, Status.withdrawn, Status.ghosted}


def log_event(app: Application, kind: str, detail: str) -> None:
    app.events.append(ApplicationEvent(kind=kind, detail=detail[:500]))


def set_status(app: Application, new: Status, when: date | None = None, note: str = "") -> bool:
    if app.status == new:
        return False
    log_event(app, "status", f"{app.status.value} → {new.value}{note}")
    app.status = new
    # Moving a card to Applied usually happens the day you apply (or `when` is the confirmation email's date).
    # Jumping past Applied (an OA invite, a rejection) says nothing about when you applied, so it stays blank.
    if new == Status.applied and app.applied_on is None:
        app.applied_on = when or date.today()
    return True


def advance_to(app: Application, new: Status, when: date | None = None, note: str = "") -> bool:
    """Move forward only: never pull an application back to an earlier stage or reopen a closed one."""
    if app.status in CLOSED or RANK.get(app.status, 0) >= RANK.get(new, 0):
        return False
    return set_status(app, new, when, note)


def guess_role_type(title: str | None) -> RoleType:
    t = (title or "").lower()
    if any(k in t for k in ("embedded", "firmware", "hardware", "vlsi", "fpga", "asic")):
        return RoleType.embedded
    if any(k in t for k in ("machine learning", " ml", "ml ", "ai ", " ai", "deep learning", "nlp", "computer vision", "llm")):
        return RoleType.ml
    if any(k in t for k in ("data scien", "data analy", "analytics", "data engineer")):
        return RoleType.ds
    if any(k in t for k in ("software", "developer", "sde", "backend", "frontend", "full stack", "engineer")):
        return RoleType.sde
    return RoleType.other
