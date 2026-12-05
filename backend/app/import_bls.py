"""Operator command: python -m app.import_bls PATH_TO_BLS_ZIP (see app.bls_import)."""

import sys

from sqlalchemy.orm import Session

from app.bls_import import run


def main() -> None:
    from app.database import get_engine

    with Session(get_engine()) as db:
        sys.exit(run(sys.argv[1:], db))


if __name__ == "__main__":
    main()
