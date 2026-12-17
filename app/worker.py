
"""Separate worker process: delivers stored events and runs due retry jobs.

    python -m app.worker          run forever (docker compose service `worker`)
    python -m app.worker --once   one pass, used by tests and scripts
"""

import argparse
import logging
import time

from app.bootstrap import bootstrap
from app.db import new_session
from app.modules.events import service as events
from app.modules.retry import service as retry

log = logging.getLogger("paylink.worker")


def run_once() -> tuple[int, int]:
    session = new_session()
    errors = []
    delivered = 0
    ran = 0

    try:
        try:
            delivered = events.dispatch_pending(session)
        except Exception as exc:
            errors.append(exc)
            log.exception("event delivery failed")

        try:
            ran = retry.run_due(session)
        except Exception as exc:
            errors.append(exc)
            log.exception("retry job execution failed")

        if errors:
            raise ExceptionGroup("worker pass encountered errors", errors)

        return delivered, ran
    finally:
        session.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO)

    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="Seconds to wait between worker passes (default: 1)",
    )
    args = parser.parse_args()

    if args.interval <= 0:
        parser.error("--interval must be greater than zero")

    bootstrap()

    if args.once:
        print(run_once())
        return

    log.info("worker started; polling every %s seconds", args.interval)

    while True:
        try:
            delivered, ran = run_once()

            if delivered or ran:
                log.info(
                    "delivered %s events, ran %s retry jobs",
                    delivered,
                    ran,
                )
        except Exception:
            log.exception("worker pass failed")

        time.sleep(args.interval)


if __name__ == "__main__":
    main()
