"""Save indicators so that each (type, value) exists once, linked to its complaints."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Indicator, IndicatorLink


def link_indicator(
    db: Session,
    complaint_pk: int,
    kind: str,
    value: str,
    method: str,
    raw: str = "",
    context: str = "",
    found_in_text: bool = True,
) -> None:
    indicator = db.scalar(select(Indicator).where(Indicator.type == kind, Indicator.value == value))
    if indicator is None:
        indicator = Indicator(type=kind, value=value)
        db.add(indicator)
        db.flush()
    link = db.scalar(
        select(IndicatorLink).where(
            IndicatorLink.indicator_id == indicator.id,
            IndicatorLink.complaint_pk == complaint_pk,
        )
    )
    if link is None:
        db.add(
            IndicatorLink(
                indicator_id=indicator.id,
                complaint_pk=complaint_pk,
                method=method,
                raw=raw,
                context=context,
                found_in_text=found_in_text,
            )
        )
        db.flush()
    elif link.method != method:
        link.method = "both"
        link.found_in_text = link.found_in_text or found_in_text
