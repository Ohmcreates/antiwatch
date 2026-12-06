"""Configuration package for Project Watch."""

from project_watch.config.logging import configure_logging, get_logger
from project_watch.config.settings import Settings, get_settings
from project_watch.config.thresholds import ThresholdsConfig, get_thresholds

__all__ = [
    "Settings",
    "get_settings",
    "configure_logging",
    "get_logger",
    "ThresholdsConfig",
    "get_thresholds",
]
