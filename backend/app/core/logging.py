from __future__ import annotations

import logging
import sys

_CONFIGURED = False

_FORMAT = "%(asctime)s  %(levelname)-7s %(name)s: %(message)s"
_DATEFMT = "%H:%M:%S"

_NOISY = ("httpx", "httpcore", "urllib3", "asyncio")


def setup_logging(level: int = logging.INFO, stream=None) -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return

    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(logging.Formatter(_FORMAT, datefmt=_DATEFMT))

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers = [handler]

    for name in _NOISY:
        logging.getLogger(name).setLevel(logging.WARNING)

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    setup_logging()
    return logging.getLogger(name)
