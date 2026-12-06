
def count_tokens(
    text: str,
    encoding_name: str = "cl100k_base",
) -> int:
    if not isinstance(text, str):
        raise TypeError("text must be a string.")

    if not text:
        return 0

    try:
        import tiktoken
    except ImportError as exc:
        raise RuntimeError(
            "tiktoken is required. Install it with: pip install tiktoken"
        ) from exc

    try:
        encoding = tiktoken.get_encoding(encoding_name)
    except ValueError as exc:
        raise ValueError(
            f"Unknown tiktoken encoding: {encoding_name}"
        ) from exc

    return len(encoding.encode(text, disallowed_special=()))
