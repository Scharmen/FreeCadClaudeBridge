# Reading a reference picture

For a replica or any model from a photo: read the picture with `study_picture` before building. A first look misses what lies in shadow, and shading alone fools the eye about what is raised and what is recessed.

## Steps

1. **Overview:** `study_picture(path)`. It answers with lettered tiles, what each tile suffers from (`dark`, `blurred`, `overexposed`, `…% shows nothing`) and `look_closer`, the tiles with the most detail.
2. **Close-ups:** `study_picture(path, tile="B2")`, or `crop=[x0, y0, x1, y1]` in fractions of the picture. Open every tile that shows a part of the object which matters, dark ones too; skip background. A small part (lamp, badge, vent) gets its own tighter crop.
   - *picture*: the original pixels, for colours and materials.
   - *brightened*: what lies in the shadow.
   - *detail*: edges, grooves and textures, equally strong everywhere. Count bars, slots and screws here.
   - **Hatched places show nothing.** Read no shapes there.
3. **Get the light from something you are sure of,** never from the unknown shapes themselves: with the wrong light every answer flips, and the eye likes to assume light from the top. Take a badge, bolt head or handle (raised) or a seam, keyhole or vent (recessed) near the details and call `study_picture(path, tile="B2", known={"crop": [...], "shape": "raised", "what": "badge"})`, with the crop close around it. The answer names the `light` and adds a *height guess*: bright = raised, dark = recessed. `what` is the part you recognise: a shape you only judge by its shading proves nothing. Without such a part, read the light from a shadow cast on another surface and pass `light="top-left"` (or `top`, `right`, …). With neither, the shapes stay `unclear`. Several lamps: do this for each area.
4. **Save the list:** all details in one call.

```
study_picture(path, features=[
  {"name": "hood vent", "crop": [0.33, 0.1, 0.5, 0.25], "shape": "recessed", "depth_mm": 1.5,
   "evidence": ["cast shadow", "occlusion"], "note": "wire mesh, bright frame around it"},
  {"name": "badge", "crop": [0.44, 0.5, 0.48, 0.53], "shape": "raised", "depth_mm": 0.4,
   "evidence": ["highlight edge", "known object"]}])
```

`depth_mm` is the depth or height at the model's scale; from one photo it is an estimate, so say so in `design_notes`. At print scale, make a detail at least 0.4 mm deep or high, or it disappears.

## Raised or recessed

One sign is never enough; the list wants two different kinds (`known object` = you know this part, not that it looks like one):

| Evidence | Raised | Recessed |
|---|---|---|
| `shading`, `height guess` (count as one) | edge towards the light is bright, the far one dark | the other way round |
| `cast shadow` | falls outside the shape, away from the light | falls inside, along the edge next to the light |
| `highlight edge` | thin glint on the outer rim | glint on the far inner wall |
| `occlusion` | covers what is behind it | its own rim covers part of its floor |
| `outline` | sticks out where the object ends against the background | a notch there |
| `second picture` | another angle or light shows it | same |
| `known object` | such a part is always raised (badge, handle, bolt head) | such a part is always recessed (seam, vent, keyhole) |

- **What misleads:** painted lines, stickers, reflections in gloss paint, wet or chrome parts, several lamps. The height guess takes all of them for shapes. A reflection bends with the body and has no shadow of its own.
- **Unsure means `unclear`,** also when nothing in the picture tells the light. `check_again` names what is not safe yet. First look for a second picture of the same thing (press photos, another angle). If there is none, ask the user, once and for all open details together: "Could you take a photo of the vent and the lower grille, close up, with a lamp from the side?" Light from the side makes even flat relief visible.
- **Do not hold up the work** for a detail nobody will see at the model's size: say what you assume and go on.

## Check the model against the list

`compare_to_picture(path, crop=…, look_at=[…])` shows picture and model with the detail view of both below, and the `features` in that crop. For each: is it there, on the right side (raised or recessed), at the right place, in the right number? When it matches, mark it with `study_picture(path, features=[{"name": "hood vent", "built": true}])`; `open` lists the rest. The model is done when `open` is empty or you have told the user what is missing.
