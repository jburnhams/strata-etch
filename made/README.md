# Our own pictures

One SVG per word of strata-taxonomy's `key-concepts` list that had no picture, each drawn by one reply from the author
model (`acp-sonnet-low`, in the `child-vivid` style).

- `words.json`: the words, their groups and the meaning each was drawn for (`words.py` writes it).
- `draw.py`: draws every word that has no SVG yet, in strata-agent's environment:
  `cd <strata-agent> && uv run python <etch>/made/draw.py`. Delete a file to draw it again.
- `pictures/`: the drawings.
- `manifest.py` writes `pictures.json`, which `etch import icons made/pictures.json --look LOOK --for-review` loads as
  candidates for a person to approve.
- `other-names.json`: words that already have a fair picture under another name. They need the name added to the concept,
  which is strata-taxonomy's, not a second drawing.
