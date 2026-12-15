"""Run explicitly tagged onboarding steps from Markdown."""

__version__ = "0.1.0"

from .parser import Step, parse_markdown

__all__ = ["Step", "parse_markdown", "__version__"]


def main(argv=None):
    """Run the command-line interface (also the installed entry point)."""
    from .cli import main as cli_main
    return cli_main(argv)
