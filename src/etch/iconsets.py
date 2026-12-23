"""The imported icon sets. Their looks credit the set's authors, so nothing else may be filed in them."""

SETS: dict[str, tuple[str, str, str]] = {
    # set -> (title, licence, attribution)
    "noto": ("Noto colour emoji", "Apache-2.0", "Noto Color Emoji, Google, via @iconify-json/noto"),
    "lucide": ("Lucide line icons", "ISC", "Lucide contributors, via @iconify-json/lucide"),
}


def refuse_icon_set(look_name: str) -> None:
    """A look named after an imported set carries that set's licence and attribution, so only its import may file
    pictures there. ValueError for anything Etch or a person made."""
    if look_name in SETS:
        title, licence, _ = SETS[look_name]
        raise ValueError(
            f"{look_name!r} holds only imported pictures ({title}, {licence}); name a look of Etch's own "
            "(etch look add, then --look)."
        )
