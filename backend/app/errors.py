"""Reasons a request can't be carried out, each with the message to show. The services raise these without knowing
anything about HTTP; main.py answers with the status and the message."""


class Problem(Exception):
    """The app couldn't do it, for a reason worth showing. The kinds below say whose move it is."""

    status = 500


class NotAllowed(Problem):
    status = 403


class NotFound(Problem):
    status = 404


class Conflict(Problem):
    """It clashes with how things are now: an email that was already sent, an address that's taken."""

    status = 409


class Invalid(Problem):
    """Something in the request, or in your settings, has to change first."""

    status = 422


class LimitReached(Problem):
    status = 429


class NoAnswer(Problem):
    """Something the app asked (the AI, Gmail, a careers site) failed or sent an answer it can't use."""

    status = 502
