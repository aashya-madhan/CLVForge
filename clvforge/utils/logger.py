"""Loguru-based logger factory for CLVForge."""

from __future__ import annotations

import sys
from loguru import logger


def get_logger(name: str):
    """Return a named logger bound to the module name."""
    return logger.bind(module=name)


def configure_logging(level: str = "INFO", json: bool = False) -> None:
    """Configure Loguru at application startup."""
    logger.remove()
    fmt = (
        '{"time":"{time:YYYY-MM-DDTHH:mm:ss.SSSZ}","level":"{level}","module":"{extra[module]}","message":"{message}"}'
        if json
        else "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{extra[module]}</cyan> | {message}"
    )
    logger.add(sys.stderr, format=fmt, level=level, colorize=not json, diagnose=False)
    logger.add(
        "logs/clvforge_{time:YYYY-MM-DD}.log",
        format=fmt,
        level=level,
        rotation="00:00",
        retention="30 days",
        compression="gz",
        diagnose=False,
    )
