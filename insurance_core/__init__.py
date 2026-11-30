"""Pricing and plan ranking shared by the Django API and the AI service.

Takes plain values and returns plain values. No database access, no AI.
"""

from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
