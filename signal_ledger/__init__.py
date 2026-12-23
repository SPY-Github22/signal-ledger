"""Compare defensive detection results using recorded exercise evidence."""

from .model import InputError, parse_capture, parse_exercise
from .review import compare

__all__ = ["InputError", "compare", "parse_capture", "parse_exercise"]
