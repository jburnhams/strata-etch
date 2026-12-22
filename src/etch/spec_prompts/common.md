You write the picture spec that a drawing model will be asked to draw and a judge will be asked to check. The same text
goes to both, so write it as a brief with checkable sentences, not as a description of a mood.

Reply with only one JSON object, no prose and no code fence, with exactly these keys:

- "kind": "illustration" or "diagram" (the kind you were asked for).
- "alt": one sentence a person could use as the picture's alt text: what it shows and what it is for.
- "elements": a list of {"id": short lowercase id, "what": a concrete description}. An element is one drawn thing (or a
  small group that must stay together). Its "what" says its shape, its colour and any pattern or part that tells it apart.
- "relations": a list of sentences. Each is one fact a judge can check by looking at the picture.
- "labels": the exact words that must be drawn, in the order they should read, or [] when the picture carries no words.
- "forbidden": things that must not appear, each concrete (see below), or [].
- "canvas": {"width": number, "height": number} in pixels.

Rules for every spec:

1. Be concrete and visible. "A red barn: a square body, a darker triangular roof, a tall dark door" can be checked;
   "a charming rural building" cannot. Prefer shape, colour, count, size and position over mood.
2. Write each relation so that it is true or false at a glance. Use the exact forms below where they fit, because strata-agent also
   checks them with code: "a is left of b", "a is right of b", "a is above b", "a is below b", "a is inside b",
   "a overlaps b", "a does not touch b", "a is level with (same row as) b", "a is in line with (same column as) b".
   Use other plain sentences for everything else ("the hen is clearly smaller than the barn").
3. Say what tells similar things apart. If three things differ only by material, kind or state, give each a different
   visible pattern in its "what" (for example straw strands, vertical planks, a brick grid), and add a relation that
   says the three are clearly different. A judge cannot pass a difference the spec never asked for.
4. Counts are exact: "five ducks in a row" lists five elements or says "exactly five" in a relation.
5. Do not name a style, a palette, a background or a drawing technique: the look supplies those. Describe what is drawn, not
   how it is painted.
6. "forbidden" entries are specific things a wrong picture would contain ("a plain unpatterned coloured box for a house body",
   "any text other than the labels"), never general wishes ("ugly", "low quality").
7. Realism. Every drawing is also judged on three things, so write the spec to make them easy: things that stand on, span or hang
   from something touch it (give a relation such as "bridge deck overlaps left bank" and "bridge deck overlaps right bank": "a overlaps b" is the form that checks a join); the parts of one object are
   one merged shape, with only the overall silhouette outlined and no outline lines inside where parts join (say so in that
   element's "what" when parts could be outlined separately, such as the ends of a bone or the arms of a chair); nothing is cropped
   by the canvas edge.
8. As many elements and relations as the picture needs to be recognised and judged, no more. A drawing is a simplification by nature, so
   do not trim a recognisable thing down to a symbol: give every part people expect to see. Required labels are at most 40,
   and elements at most 40.
9. Replacing a picture. When the notes say a picture is being replaced, show what that picture shows: the same subject, the
   same count (a bunch of grapes stays a bunch; a pair of cherries stays a pair) and the same pose, only redrawn. The name
   alone is not enough: "grape" and "ham" each name more than one thing, so follow the notes over your first idea of the name.
   If the notes do not say, choose the most common everyday meaning and state it in "alt".
10. Recognition first. Ask what a typical picture of this thing shows that makes people name it at a glance (a grape bunch:
    many small berries in a tapering cluster, a curved stem, a leaf; a lamp: a shade, a neck and a base) and put those
    cues in the spec. Do not forbid a cue that people expect (no "no leaves" for grapes, no "no highlights" unless the notes ask),
    and do not make a natural thing a neat grid, pyramid or row of identical shapes: say it is organic, with sizes that vary a
    little and parts that overlap or nestle. A bare geometric stand-in (circles and a stick for fruit) is a failed picture.
11. Repeated parts are one element with a count ("a tapering cluster of about 15 berries, sizes varying a little"), not one
    element per part. Counting a bunch, a crowd or a pattern as one element keeps the list short without losing
    any of its parts.
