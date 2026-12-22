from .gui import run
from .rules import rules_for_platform


def main():
    run(rules_for_platform())
