from pathlib import Path


def fakes_path() -> Path:
    return Path(__file__).with_name("fakes.py")
