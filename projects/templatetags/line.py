"""Template helpers for the "project line" badge (the signature of the UI).

Every project gets one of six colours, derived from its id, so the same project is
always the same colour everywhere it appears. No database field is needed: the
colour is presentation, not data. (If the firm wanted to choose colours, a `colour`
field on Project would replace `line_class`.)
"""

from django import template

register = template.Library()

LINE_COUNT = 6  # must match --line-0 .. --line-5 in static/css/app.css


@register.filter
def line_class(project):
    return f"line-{project.pk % LINE_COUNT}"


@register.filter
def line_abbr(project):
    """The letters before the first dash: AUD-IRONBANK -> AUD."""
    return project.code.split("-")[0][:4]


@register.filter
def total_hours(timesheets):
    """Sum of hours: the ledger total under a column of figures."""
    return sum(t.hours for t in timesheets)


@register.filter
def approved_hours(timesheets):
    """Sum of hours on APPROVED rows only: what has actually been signed off."""
    return sum(t.hours for t in timesheets if t.status == "APPROVED")


@register.filter
def submitted_hours(timesheets):
    """Sum of hours on SUBMITTED rows: what is still waiting for a decision."""
    return sum(t.hours for t in timesheets if t.status == "SUBMITTED")


@register.filter
def rejected_count(timesheets):
    return sum(1 for t in timesheets if t.status == "REJECTED")
