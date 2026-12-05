"""Local food search on PostgreSQL with pg_trgm. No external calls."""

from dataclasses import dataclass

from sqlalchemy import (
    ColumnElement,
    Float,
    Integer,
    and_,
    case,
    func,
    or_,
    select,
    text,
)
from sqlalchemy.orm import Session

from app.models import Food
from app.search_text import search_key

# A word matches when it is a substring of the name or, for typos, when its
# trigram word similarity reaches this value (pg_trgm's default is 0.6).
WORD_SIMILARITY_THRESHOLD = 0.45
MAX_QUERY_WORDS = 8


def _escape_like(word: str) -> str:
    return word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True)
class SearchPage:
    items: list[Food]
    next_offset: int | None


def search_foods(db: Session, query: str, *, limit: int, offset: int) -> SearchPage:
    """Every word of the query must match. Best matches first.

    Order: names that start with the first query word as a whole word ("Milch
    fettarm" before "Milchreis"), then names that start with it at all, then
    the summed word similarity (typos), then the similarity of the whole name
    (so "Reis gekocht" comes before "Reis poliert, gekocht"), then shorter
    names, then name and id for a stable order across pages.
    """
    words = search_key(query).split()[:MAX_QUERY_WORDS]
    if not words:
        return SearchPage(items=[], next_offset=None)

    # Transaction-local, like SET LOCAL.
    db.execute(
        text("SELECT set_config('pg_trgm.word_similarity_threshold', :t, true)"),
        {"t": str(WORD_SIMILARITY_THRESHOLD)},
    )
    conditions: list[ColumnElement[bool]] = []
    scores: list[ColumnElement[float]] = []
    for word in words:
        conditions.append(
            or_(
                Food.search_name.like(f"%{_escape_like(word)}%", escape="\\"),
                Food.search_name.op("%>")(word),
            )
        )
        scores.append(func.word_similarity(word, Food.search_name, type_=Float))
    score = sum(scores[1:], scores[0])
    first = _escape_like(words[0])
    starts_with_first_word = case(
        (
            or_(
                Food.search_name == words[0],
                Food.search_name.like(f"{first} %", escape="\\"),
            ),
            1,
        ),
        else_=0,
    )
    starts_with_first = case(
        (Food.search_name.like(f"{first}%", escape="\\"), 1), else_=0
    )
    whole = func.similarity(" ".join(words), Food.search_name, type_=Float)
    rows = db.scalars(
        select(Food)
        .where(and_(*conditions))
        .order_by(
            starts_with_first_word.desc(),
            starts_with_first.desc(),
            score.desc(),
            whole.desc(),
            func.length(Food.name, type_=Integer),
            Food.name,
            Food.id,
        )
        .limit(limit + 1)
        .offset(offset)
    ).all()
    has_more = len(rows) > limit
    return SearchPage(
        items=list(rows[:limit]), next_offset=offset + limit if has_more else None
    )
