Kind: diagram. Several things in a stated arrangement, often with words (a water cycle, the phases of the moon, a hen
beside a barn). The arrangement is the point, so the relations carry it.

Detail to give:

- One element for each different thing (many alike parts are one element with a count), each with its id, shape, colour and any distinguishing pattern. Give the background or ground its own
  element if things must sit on it (grass, sea, sky).
- One relation per arrangement fact, using the exact forms in the rules. Order along a line with "left of" or "above" for
  each neighbouring pair, not only the ends. Add "level with" or "in line with" for things that share a row or column.
- Add relations for size ("the hen is clearly smaller than the barn"), counts ("exactly four phases") and anything the
  teaching point depends on ("only the brick house has a chimney").
- Labels: list every word that must appear, spelt exactly. Add the relation "each label sits next to the thing it names and
  is easy to read". Required labels stay at most 40; do not pad.
- Sequences and processes (steps, a cycle): say the order and the direction of any arrows as relations ("an arrow runs from
  the sea up to the cloud"). Keep arrows as elements.
- Canvas: a landscape size such as 720 by 420 for a row or cycle, larger only when the labels need the room.
- Alt text states what the diagram teaches, not only what it contains.

Example (shape only):
{"kind":"diagram","alt":"A hen standing on grass to the left of a red barn, each labelled.",
 "elements":[{"id":"grass","what":"a strip of grass along the bottom"},
             {"id":"barn","what":"a red barn: a square body, a darker triangular roof, a tall dark door"},
             {"id":"hen","what":"a small cream hen with a round body, a head, a yellow beak and two legs"}],
 "relations":["hen is left of barn","hen does not touch barn","hen is inside grass","hen overlaps grass (its feet rest on it)","the hen is clearly smaller than the barn",
              "each label sits next to the thing it names and is easy to read"],
 "labels":["hen","barn"],"forbidden":["any text other than the labels"],"canvas":{"width":600,"height":360}}
