"""Option strings supported by Studio MCQ blocks."""

LETTER_OPTIONS = "ABCDEF"
NUMERIC_OPTIONS = "1234"
DEFAULT_OPTIONS = "ABCD"

MarkedChoices = str | frozenset[str]


def option_is_marked(option: str, marked: MarkedChoices | None) -> bool:
    return option in marked if isinstance(marked, frozenset) else option == marked


def valid_studio_options(value: object) -> bool:
    return isinstance(value, str) and (
        value == NUMERIC_OPTIONS
        or bool(value) and all(ch in LETTER_OPTIONS for ch in value) and len(set(value)) == len(value)
    )


def studio_block_options(config: dict, block: dict) -> str:
    """Resolve an omitted block header the same way for print, validation, and scan."""
    options = block.get("options")
    if options is not None and options != "":
        return options
    studio = config.get("studio_config") or {}
    return studio.get("optionSet") or config.get("options") or DEFAULT_OPTIONS
