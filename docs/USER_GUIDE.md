# FreeShape user guide

How everything works, in detail. Back to the [README](../README.md).

## Home page

FreeShape opens on a home page: start a new Part Studio or Assembly, open a file, import a STEP or STL, or click one of
your **recent** projects — each card shows a picture of the model, where it's saved, when you last had it open and
its size. Search the list, right-click a card to show it in its folder or remove it, or drag files onto the window.
The **⌂ Home** button at the top goes back to it (and back to your work again).

## How it works (if you know Onshape, you already know this)

**Navigation** — right-drag to rotate (around the point under the cursor, or the centre of the model when you
start over empty space — a small blue marker shows the centre of rotation; View → *Rotate around* can make it
always the model centre or always the origin, and View → *Keep Z up when rotating (turntable)* turns about the
vertical Z axis so the model never tips over or rolls), Shift+right-drag to roll the view (it turns about the middle
of the screen, following the mouse round it; Shift+middle-drag in the CAD and OpenSCAD mouse styles), middle-drag or Ctrl+right-drag to pan, wheel to zoom at the cursor.
The arrow keys turn the view 15° at a time (`Shift+arrow` 90°, `Ctrl+arrow` 5°, `Ctrl+Shift+arrow` pans). The view
cube works like Onshape's: click a face, edge or corner for that view, the arrows turn the view 90°, the curved
arrows roll it, and ▾ opens the view options (see *View options* below). `F` (or double-clicking the middle
button) zooms to fit, `Z` zooms out, `W` or `Shift+Z` zooms to a box you drag. `Shift+1…7` = Front, Back, Left,
Right, Top, Bottom, Isometric; `Alt+Left` = previous view.

**Selecting** — hover pre-highlights vertices, faces, edges, sketch regions and planes; click to add to the
selection, click empty space (or press `Space`) to clear. Drag a box on empty space to box-select (left-to-right:
only what is fully inside; right-to-left: also what it touches), and use the **Select** menu in the top bar to
choose what can be picked (vertices and sketch points, edges, faces, solids, sketches, planes — all but solids are
on by default). `Alt+C` or `Ctrl+Space` opens **Search tools**. With one or two things selected, the bottom-right shows the
main measurement (area, length, diameter or the minimum distance between them) and **(x)** to make it a variable.

**Select other / Tab** — press `Tab` with the mouse over the model to step through everything under it (the face
you see, the one behind it, edges, sketch geometry, planes …): each lights up in turn, drawn through the model if
it's hidden, and a click selects the one shown; `Shift+Tab` goes back, moving the mouse starts over (in the 3D view;
not while editing a sketch). Press `` ` ``
(back quote) or right-click → **Select other…** for the same as a list: hover an entry to see it, click to add it to
the selection. Right-click a face for **tangent-connected faces**, **adjacent faces**, **faces of the same size**
(every hole of one size, say) and **edges of this face**; right-click an edge for **tangent-connected edges**, its
**loop** and **edges of the same size**. They add to what's selected.

**Keys** — as Onshape's: `P` planes on / off — the default ones and yours (the same as their eyes in the feature list), `Shift+P` hide (or show) all planes and sketches, `Shift+H` sketches,
`Y` hide the selected part (or the one under the mouse), `Shift+Y` show hidden parts, `Shift+I` isolate, `Shift+X`
section view, `Shift+V` named views, `Shift+R` high quality, `Shift+N` rename, `Shift+Enter` accept and start another
of the same. In a sketch the letters pick sketch tools (as in Onshape: `M` trim, `X` extend, `B` parallel, `Shift+L`
perpendicular … — see the table below; `Shift+X` is the polygon, a hexagon to start). **Help → Keyboard shortcuts** (or `?`)
lists every key in a table you can search.

**Planes** come last when you click, as in Onshape: you get a plane only where nothing else is under the mouse, so a
face, sketch or edge in front of (or with a plane running through it) is what gets picked. Click a plane where it
sticks out past the parts, or in the feature list. What's hidden behind a face (sketch lines, edges) can't be picked
through it either, except the sketches an open feature uses: they're drawn faintly through the parts in front of
them and can be clicked there, so a cut's circle on a plane inside the block it cuts can be unpicked and picked again.

**Resize a plane** — select it (or several: each selected plane gets its dots, as in Onshape) and drag one of the
four dots at its corners; the opposite corner stays put (hold Shift for unsnapped sizes). The size is kept in the
file, undoes with `Ctrl+Z`, and right-click → *Reset plane size* puts it back.

**The S menu** — press `S` over the model for a grid of your favourite tools at the mouse; click one, or press its
number (`1`–`9`). There's a separate menu for sketches, Part Studios, assemblies and drawings, and each is yours to
choose: *Customize…* at its top right (or View → *Customize the S menu…*) lists every tool on that toolbar, its ▾
menus and plugins included; add, remove and drag them into order. *Reset to default* goes back to the starting
set. (In a sketch, `S` used to pick Select; `Esc` does that.)

**Customize toolbar**: right-click a toolbar (or View → *Customize toolbar…*) to lay its tools out the way you want,
as in Onshape. While that window is open, hold a tool and drag it along the toolbar: a line shows where it will go,
and it goes there when you let go (before the first tool or after the last too). Let go of it over the middle of
another tool (it's outlined) and they share a ▾ button; let go of it over the window and it comes off the toolbar.
Open a ▾ with its arrow and drag its tools up or down in it, a line showing where (the first is the one the button
shows). A row dragged from the window's list onto the toolbar goes where the line shows. Dividers are dragged as
tools are (they're drawn wider, in blue, while the window is open); new ones are dragged from the window onto the
toolbar, or added after the row picked with *Add divider* (`Alt+D`), and one you've added goes when you drop it on
the window. Clicking a tool then picks
it in the list rather than starting it. The list runs from the toolbar's left end (top) to its right end, with a ▾ button's tools under it: drag
rows to move them, a tool onto another to share a ▾ or out of its ▾ to give it a button of its own, and untick what
you don't want on the toolbar. The buttons under the list do the same from the keyboard (`Alt+Up` / `Alt+Down`,
`Alt+Right` into the ▾ above, `Alt+Left` out of a ▾). A ▾ holds sketch tools or commands, not both, and a few
buttons stay on their own (Select, Construction, Undo / Redo, the on / off ones). The Part Studio, Sketch, Assembly
and Drawing toolbars each keep their own layout between sessions, and *Reset to default* (in the window or the
right-click menu) puts one back as it came. The window's icons are in View → Icons like the rest.

**Sketching** — select a plane or flat face (or not — the dialog will ask) and press **Sketch** (`Shift+S`). On a
face, the sketch's origin is where the world origin lies on it.
The view turns to face the sketch plane — for a new sketch and when you open one to edit it — unless *Orient normal
to sketch on edit* is off in the view options (under the view cube). Switching that option off while sketching goes
back to the view you had; switching it on faces the sketch straight away. It's remembered between sessions.

The table follows the sketch toolbar from left to right; tools that share a ▾ button are listed together.

| Tool | Key | Notes |
|---|---|---|
| Select | `Esc` | click to select, drag points or curves to move them, drag a box to select several |
| Line | `L` | click-click; lines chain until `Esc` or you click an existing point. Hover a point or midpoint then move level / plumb for a yellow guide; start from an arc's end or hover a circle to snap tangent |
| Midpoint line | | click the middle, then one end — the other end mirrors it (a line centred on the origin, say) |
| Corner / centre rectangle | `R` (corner) | adds horizontal / vertical constraints automatically |
| Aligned rectangle | | two corners for one side at any angle, then click to set the width; the corners stay square |
| Inscribed / circumscribed polygon | `Shift+X` | 6 sides (a hexagon) to start; centre, then a corner (inscribed) or the middle of a side (circumscribed); type the number of sides. Inscribed: the corners sit on a construction circle. Circumscribed: the sides touch it, so its diameter is the size across flats — handy for nut pockets |
| Circle / ellipse | `C` | circle: centre, then radius; ellipse: centre, end of the long axis, then the width |
| 3-point arc / centre-point arc | `A` | |
| Tangent arc | `Shift+A` | click the end of a line or arc, then where it should finish — it carries on smoothly and stays tangent |
| Elliptical arc | | centre, end of the long axis, width, then where the arc starts and ends (anticlockwise) |
| Conic | | start, end, then the shoulder point the curve heads towards; type its rho (below 0.5 an ellipse, 0.5 a parabola, above a hyperbola). Double-click it later to change rho |
| Spline | | click the points the curve passes through; double-click or Enter to finish, or click the first point to close it |
| Control-point spline | | the same, but the points are control points (Bézier style): the curve starts and ends on the end ones and is pulled towards the others; its control polygon shows dashed |
| Point | `P`, `Shift+S` | used for hole centres |
| Text | | click where it starts and type; choose font, size, bold / italic and angle. Letters are real outlines you can extrude, cut or engrave |
| Construction toggle | `Q` | toggles selected geometry, or the mode for new geometry |
| Dimension | `D` | click a line (length), circle (Ø), arc (R), two points (distance — horizontal/vertical depending on where you place it), point + line, or two lines (distance or angle). You can also click a **part's edge or corner** to dimension to it, like Onshape. Type the value; expressions and units work: `25/2`, `1 in`, `10 cm` |
| Constraints | `I` `H` `V` `E` `T` `B` … | coincident (`I`), horizontal (`H`), vertical (`V`), equal (`E`), tangent (`T`), parallel (`B`), perpendicular (`Shift+L`; a line and a circle, arc or ellipse → **normal**: the line meets the curve at right angles), midpoint (`Shift+M`), concentric (`Shift+O`), symmetric (`Shift+Q`), fix (`Shift+J`; it holds only what isn't held already, so a circle with a diameter gets no radius, and something fully defined gets nothing). Select geometry then click the constraint, or click the constraint then the geometry |
| Sketch fillet / chamfer | `Shift+F` (fillet) | click a corner where two lines meet, type the radius (or, for a chamfer, the distance back along each line) — the shape keeps its dimensions |
| Offset / slot | `O` (offset) | offset: click a line, arc or circle to offset its whole connected outline; type the distance (negative = inside). Slot: click the two end centres, type the width |
| Mirror | | select geometry, then click the line to mirror about — the copy stays linked to the original |
| Transform / Copy | | select geometry, then click the point to turn about; type the move along X, along Y and the angle. Copy leaves the original where it was |
| Linear / circular pattern | | click or box-select what to repeat, then click empty space or press `Enter` (not needed if it was selected first). The copies show as a dashed preview while you place them. Circular: click the centre, type the count and angle. Linear: click a line for the direction (copies go towards where you click), or two points — from where, to where; type the count and spacing. Then do the same for a second direction, or press `Enter` for none. A label beside the mouse says what the next click does. The centre and points snap to the sketch; `Esc` goes back a step. A linear pattern stays **live**: a dimensioned construction line from the first item gives its direction and spacing, and every copy follows it — turn the line, constrain it (horizontal, parallel …) or change its length; or delete that length and dimension between two copies instead. The count shows as **×N** at the end of the line: click it to change it (1 drops that direction's copies). A circular pattern is live too: two construction lines run from the centre — to the first item, and to where its first copy goes — with the angle between them dimensioned; change that angle and the copies turn (click a sketch point, such as a circle's centre, for the centre and the pattern follows it). Its **×N** sits past the second line: a new count keeps the angle it spans (all the way round stays all the way round). Changing the original changes every copy; changing the spacing, angle or count moves the copies, never the original |
| Use (project) / Intersect | `U` (use) | use: project part edges into the sketch (edges seen side-on, like a cylinder's rim, become straight lines). Intersect: click part faces that cut through the sketch plane; where they cross it comes in as fixed construction geometry |
| Trim / split / extend | `M` (trim), `X` (extend) | trim: removes the piece of a line, circle or arc you click, up to where other curves cross it (a circle becomes an arc; an arc's other pieces stay joined to what they met, and keep its radius dimension). A circle or arc nothing crosses is deleted. Split: click a line or arc where it should be cut in two; the halves stay in line and keep its constraints. Extend: click near the end of a line or arc to lengthen it to the next curve; the new end stays on that curve |
| Delete | `Del` | deletes what's selected |
| Insert DXF / image | | DXF: lines, arcs, circles, polylines, ellipses, splines and points come into the sketch in the file's units, ends joined so outlines make areas; blocks are exploded, text and dimensions skipped. Image: a picture to trace over, 100 mm wide at first — dimension between its bottom corners to set its real size |
| Extrude ▾ (Revolve, Sweep) | `Shift+E`, `Shift+W` | finish the sketch and start that feature with the sketch's areas picked |

**Typing sizes as you draw:** right after you finish a line, rectangle, polygon, circle or arc, a dimension box
pops up — type a value (e.g. `25`, `1/2 in`) and press Enter and the shape snaps to it. For a rectangle you get width,
then height; for a hexagon, the size across flats; for a polygon, its circle's diameter. Just keep drawing (or press
Esc) to skip it. Polygons, conics, fillets, chamfers, offsets, slots, patterns and Transform ask for their numbers
the same way, and the shape follows as you type.

Drawing snaps to existing points and curves (adding coincident constraints) and infers horizontal/vertical.
Geometry is **blue while under-defined and black when fully defined**; conflicting constraints turn red. A red
constraint doesn't hold up the rest of the sketch: you can still drag other geometry and add or change dimensions
(a change that would break something else is refused), and the red constraint's own geometry stays where it is
until you fix it. Drag points or curves with the select tool and everything constrained follows. Double-click a dimension to
edit it. `Del` deletes, `Ctrl+Z` undoes inside the sketch. Closed areas become shaded **regions** — overlapping
shapes give separate regions, exactly like Onshape.

**Units** — **Units ▾** at the bottom right sets this document's length unit: millimetre, centimetre, metre, inch
or foot (and the default for new documents). Lengths are shown in it, and a bare number you type is in it; `25 mm`
or `1 in` always mean what they say. The part itself is the same whatever the unit.

**Variables** — the **(x)** button defines a named value, e.g. `#wall = 3`. Pick its type (Length, Angle, Number,
Any expression, or one of the measured types) and, for a length or angle, its unit: `1` with unit *m* is 1000 mm.
Type `#wall` (or `#wall * 2 + 1`) in any dimension or feature field; edit the variable later and everything that
uses it updates. **Units are checked**: an angle in a length box (`#angle` or `90 deg` as a depth) or a measured
area as a length is an error saying so, never a silent wrong number, and a box you can't use keeps your text and
says why (and ✓ waits until it's fixed). Variables appear in the feature list, so you can define them part-way
through and use them in later features.

**Variables on the fly** — type `#` in any value box and the variables you can use drop down, with their values;
pick one with the mouse or the arrow keys and Enter. You can leave the `#` off: type `w` and `#wall`, `#width` …
are offered, and picking one puts the `#` in (a letter straight after a number, as in `25 m`, is a unit, so it
isn't offered variables). Type a name that doesn't exist yet — `#depth` in an Extrude's
depth, say — and FreeShape offers **Create #depth = 25 mm** (what the box had): click it or press Enter and a
Variable is added **just before the feature you're editing** (so it's defined in time, even for a feature far up the
list), and the box uses it. A depth makes a Length (in the document's unit), an angle an Angle, a count a Number.
It works in sketch dimension boxes too (it asks first; the variable goes before the sketch). Change the value later
in the feature list.

**Variables table** — Variable ▾ → *Variables table* lists every variable of the Part Studio: its value, kind, what
it's set to and which features use it. Change a value in *Set to*, or a name, right in the table — a new name follows
the variable into every feature, sketch dimension and configuration that uses it. *+ New variable* adds one; the
window stays open while you work and follows the model. Renaming a variable anywhere else — in its own dialog,
or its name in the feature list — does the same: everything using it follows, in one undo step.

**Text variables** — choose *Any expression* and type text in quotes (`"Rev B"`), or build it with `+`
(`"PN-" + #part + "-" + #size`). Sketch text can use them: tick *From variables* in the Text dialog and type
`#rev` or an expression, and the letters follow the variable (and the configuration).

**Your own icons** — View ▸ Icons ▸ *Open my icons folder…*: an `.svg` or `.png` there named like a tool
(`extrude.svg`, `fillet.png`; a plugin feature is `plugin_<id>`) replaces the built-in icon. *Save the built-in
icons there* writes them all as PNGs with the right names to start from; *Reload icons* applies changes. [ICONS.md](ICONS.md) lists every icon name.

**Part features** — each opens a floating dialog with a live preview; ✓ (Enter) accepts, ✕ (Esc) cancels, and
`Shift+Enter` accepts and starts another of the same. Things selected before opening a feature are pre-filled.
Each pick in a selection box has its own row; click the **×** at its end (or press `Delete`) to take just that
one out, or click it again in the view. The × at the box's top clears it. An empty box shows just what it's for; a
click anywhere in a box makes it the one being picked for, and `Space` empties it. A click into a **number box**
selects its whole value, as in Onshape, so you just type the new one; click again (or press `←` / `→`) to put the
cursor in it and change part of it. The **mouse wheel** over a number box turns its value up or down (1 a notch,
`Shift` 10, `Ctrl` 0.1). Take the plane out of a sketch's *Sketch plane*
box and the next plane or flat face you click is the new one — what's drawn comes with it.

**Preview slider**: at the foot of each feature's dialog, as in Onshape. It starts in the middle: the feature's
result drawn see-through over the parts as they were before it (which are what your clicks land on). Slide it left
to see the model before the feature; slide it right and the parts the feature changes or removes fade out until you
see the model after it. Double-click it to put it back in the middle.

**Direction** — Extrude and Plane show a **blue arrow you can drag** to set the depth / offset (drag back past the
start to flip the direction; hold Shift for finer, unsnapped values). **Click the arrow** to flip the direction;
Revolve shows one too, pointing the way it turns. In the dialogs the direction is an **arrow button** at the right of
the end type or distance: it points down when flipped; click it to flip. **Up to next / face / part / vertex** turn
the direction towards what they go up to by themselves, as Onshape does: pick a face below the sketch and the
extrude turns down to it. This works for the second end too (the first end turns away so the second, which always
runs opposite, can reach its target). Click the arrow to turn it back if you want. A Blind **second end** has an
arrow of its own, pointing the other way: drag it to set the Second depth.

- **Solid, Surface or Thin** — Extrude, Revolve, Sweep and Loft can make a solid from regions and faces, a
  **surface** from sketch curves, edges or region outlines, or a **thin** wall by thickening them (both sides
  equally, one side, or two different thicknesses).
- **Merge scope** — for Add / Remove / Intersect, pick the parts it should act on (none picked: all of them).
  FreeShape fills it in with the parts the feature touches (not hidden ones). The parts in it light up only while you click into the
  box, so a big part (a STEP import, say) doesn't hide the preview.
- **Extrude** — New / Add / Remove / Intersect; Blind, Symmetric, Through all, Up to next / face / part /
  vertex (*Stop short by* an offset); a **second end** with its own end type and its own arrow; **draft** (taper)
  on either end; a **Direction** — along an edge, sketch line or axis, or square to a flat face or plane, instead of
  square to the sketch; and a **Starting offset** (along that direction). Cuts automatically go into the material. **Separate** (Extrude, Revolve and Sweep, with New): areas that touch in the sketch — a square
  cut into four by a cross — become one part each instead of one fused part; tick **Colour each part
  differently** to tell them apart.
- **Revolve** — around a sketch line, a part edge, or the X/Y/Z axis; full, one direction, symmetric, **two
  directions** (a different angle each way), or up to a face, part or vertex.
- **Fillet** — pick edges, or a face to do all its edges; smooth (tangent) chains are followed — untick *Tangent
  propagation* to round just the edges you picked (the round stops square where an edge runs on into a bend; where
  the bend turns back into the part it can't, as in Onshape); constant or **variable radius**. Drag the **arrow** on the round (at the first edge) to set the radius — in for bigger, as in Onshape. Too big to make? The round is still
  drawn, in **purple**, with its edges in **red**, so you can see where it runs into trouble. An edge that runs into a corner an earlier fillet rounded can take a radius as big as that
  fillet's, or bigger (like Onshape's edge overflow): when the earlier fillet is the last change to that part,
  the two are rounded together so the corner blends, and they stay separate features.
- **Chamfer** — equal distance, **two distances** or **distance and angle**, with *Flip sides*. *Tangent
  propagation* (on by default, as in Onshape) carries the bevel on round smooth corners — an edge that runs up
  into a fillet continues along it; untick it to bevel just the edges you picked, at any size.
- **Shell** — pick faces to remove, inward or outward.
- **Thicken** — turn surfaces or faces into solids: along the normal, the other way, both ways equally or two
  thicknesses. Neighbouring flat faces are joined into one wall with filled corners.
- **Enclose** — pick surfaces, faces and planes (they may cross each other) and get the solid they close off;
  the surfaces are used up unless *Keep tools* is ticked. Pick solid parts and you get the spaces inside them,
  each a part of its own: a hollow part's voids, the space between a case's bottom and its lid, or a pocket closed
  off by a plane across it. Picking a solid part ticks *Keep tools* so the part stays; untick it and the parts are
  used up, leaving just the spaces.
- **Fill** (in the surface ▾) — a surface patch over a closed loop of edges and sketch curves: an open end of a surface body, a
  hole, a sketched outline. *Position* just meets the surfaces around it; *Tangent* meets a surface body's edges
  smoothly. Pick points it must pass through to shape it. *Add* sews it into the surface it closes (fill all the
  open ends of a surface body and Enclose or Thicken turns it into a solid).
- **Constrained surface** — a smooth surface fitted through points (vertices, sketch points) or through every
  vertex of a part — a point cloud or scanned shape brought in as STEP or BREP, say — within a tolerance. It's trimmed to the rectangle the
  points span on the surface, so it can reach a little past the outermost points at its corners.
- **Rib** — sketch a line across a corner and Rib grows a wall of a thickness from it until it meets the part,
  parallel to the sketch plane or along its normal.
- **Helix** — around an axis, a circle edge or a cylinder, sized by turns and pitch, height and turns, or
  height and pitch; start angle and left / right hand. It's a curve part you can sweep a profile along (springs).
- **Delete part** — remove parts from this point in the history on. **Bounding box** — a box part around parts
  (or everything), with clearance, e.g. for stock size or packaging.
- **Compound** — pick solid parts (or none for all of them); they become one part whose solids share the faces
  where they touch, as SALOME's *Glue faces*: faces that only partly touch are split so the touching patch is
  shared, and *Glue tolerance* joins faces that are nearly touching. Untick *Glue faces* for a plain compound.
  *Right-click a part ▸ Shape info…* counts its vertices, edges, wires, faces, shells and solids. BREP export keeps
  the shared faces; FreeShape's STEP export doesn't keep them yet (each solid gets its own).
- **Explode** — a part into its solids (a compound back into separate parts), its faces (as surface parts) or its
  edges (as curve parts); tick *Keep the original part* to leave it as well. Right-click a compound ▸ *Explode
  into solids* starts it with that part picked.
- **Hole** — at the points and circle centres of a sketch (click the sketch, or pick it in the dialog), or at
  sketch points and circle centres picked one by one from any number of sketches; each goes into the material from
  its own side, and *Drill these the other way* flips single holes. *Parts to drill* limits it to some parts (none
  picked: all); with parts hidden, a new hole starts with the ones you can see.
  "Size of the sketch circles" makes each hole the size you drew it, or use ISO clearance (close / normal / loose fit), ISO tapped (M2–M12, sized to the
  tap drill), or a custom size; simple, counterbored or countersunk (your own counterbore / countersink size and
  countersink angle on ISO holes too); through, blind with a drill point, **up to
  next** (just through the material it starts in), or **up to a face, plane or vertex**. As in Onshape a hole starts
  where it goes into the part — a sketch point on a plane beside the part works — and on a curved face its
  counterbore or countersink sits wholly in the material (*Start from the sketch plane* for the old way).
  **Nut pocket** (a FreeShape extra): hex or square, the ISO nut for the hole size or your own, with a clearance,
  measured from the hole's far end (through several parts: the last one) or its start, at an offset; as thick as the
  nut (a whole nut deep even on a curved face), a set depth, or out to the face to slide the nut in; turned to any
  angle.
- **Thread** — real, modelled ISO metric threads (M1.6–M24, coarse pitch) on any round face: pick a hole to tap
  it (internal thread) or a shaft to thread it (external). The size is detected from the diameter (a Ø5 hole →
  M6, a Ø6 shaft → M6), or choose it, or set a custom diameter and pitch. Whole face or a set length, left-hand,
  a 60° (ISO), 55° (BSP/Whitworth) or custom thread angle, and several *starts* (a 2-start thread screws on twice as
  fast — handy for lids). For 3D printing, *Print fit* gives the thread room to turn: Close 0.1 mm, Normal
  0.15 mm, Loose 0.25 mm (on each part) or your own figure, and the note says how fine the layers should be.
  *Lead-in chamfer* (on by default) bevels each open end at 45° — down to the minor diameter on a shaft, a
  countersink out to the major diameter on a hole — so the thread starts cleanly. Tapped holes can also be modelled
  straight from the Hole feature (*Model the thread*). Real threads take a few seconds to build, so plain tapped
  holes (sized for the tap drill) stay the default — like Onshape.
- **Sweep** — a profile along a path (connected sketch curves or part edges), e.g. pipes and handles.
  *Profile control*: keep it normal to the path, keep its orientation, lock it to a direction or to faces, or
  follow a guide curve.
- **Loft** — blend between two or more profiles (regions, faces or sketch curves) on different planes, optionally
  **along a path**; tick *Straight sides* for a ruled loft. The first or last profile can be a **point** (a cone
  from a circle and a point to one side), and *Start / End condition: Normal to profile* leaves a profile square to
  it, with a magnitude.
- **Draft** — tilt faces by an angle from a neutral plane, for moulded or 3D-printed parts.
- **Split** — cut parts or surfaces with planes, flat or curved faces, sketch curves or whole surface parts (click
  one in the parts list — handy for a surface inside the part, or a hidden one) — several tools at once —
  keeping both sides or just the side each arrow points to. *Trim to face boundaries*: a face cuts only as far as it
  goes. *Keep tools* off: a surface whose faces did the cutting is used up. **Face** split divides the picked faces
  where the tools cross them; the part stays one part.
- **Transform** — Onshape's types: *Translate by line* (pick a line to move by its length and direction, or a point — then a second box asks for the point to move to), *by distance*, *by XYZ*,
  *Transform by mate connectors* (one onto the other; the arrow button lands it the other way up), *Rotate*, *Copy
  in place*, *Scale* (about a point or the origin), and *Translate from point to point*. Tick *Keep the original*
  to make copies. A sheet metal part moved, turned or copied stays sheet metal (flanges and the flat pattern
  follow it); a scaled one becomes a plain part.
- **Mate connector** (in Transform's menu) — a frame on a face, edge or vertex, drawn as a small X / Y / Z triad.
  Hover a face, edge or vertex and the places it can go show as crosses (its middle, corners, edge middles,
  round-edge centres; a round face's axis at the middle or either end), the one a click would take drawn as the
  connector; a click puts it there. Hold **Shift** over a face to lock it while you move to a place; with nothing
  under the mouse, Shift steps to the next place. Flip it, turn it about Z, move it along its own axes, and **Align
  Z / Align X** turn its main and secondary axes along an edge, axis, flat face or plane. You don't need one made
  beforehand: wherever a feature asks for a mate connector or an axis (Revolve, Circular pattern, Transform),
  choose **New mate connector…** and pick a face, edge or vertex right there — it goes at the place nearest the
  click, **Next point** (or Shift) moves it on, and the arrow flips its Z. It's kept in that feature, as Onshape's
  implicit mate connectors are, and isn't listed for others.
- **Plane** — offset, plane + point, line + angle, point + edge normal, three points, mid plane, curve + point or
  tangent; *Automatic* picks the type from your selection. Edges can be part edges or sketch curves, vertices part
  vertices or sketch points.
- **Delete face / Move face** — remove fillets, chamfers, bosses and holes from imported parts (heal, cap or
  leave open), or push or pull flat faces.
- **Surfaces** (one ▾ button, grouped as in Onshape) — **Offset surface** makes a surface a set distance from
  faces (0: a copy); **Fill** and **Constrained surface** are below.
- **Mirror**, **Linear / Circular / Curve / Point pattern** — of whole parts, of features (repeat a hole, pocket
  or boss; the copies follow when you edit the original), or of **faces** (pick all the faces of a boss, rib or
  pocket — handy on imported parts with no feature history). Linear patterns can have a **second direction**
  for a grid. A circular pattern's axis is an edge, sketch line, round face, mate connector or world axis (Revolve
  and Transform take the same). **Curve pattern** runs along a path (sketch curves or edges) — spread along it or a set distance
  apart, turning with it or keeping their orientation; *Start from the other end* reverses it. **Point pattern**
  puts a copy at each vertex or sketch point you pick, measured from a reference point (none: the middle of what's
  copied). Copies of parts can be added, or Remove / Intersect other parts.
- **Boolean** — union, subtract, intersect parts (intersect keeps only the targets' material inside the tools —
  Onshape's *subtract complement*). *Keep tools* leaves the tools (for Union: the parts stay and the union is a new
  part). *Offset the tools* grows them (or, with the arrow, shrinks them) before Subtract or Intersect — all their
  faces or the ones you pick — for a clearance round a part.
- **Import STEP / BREP / STL** and **Export STEP / STL / 3MF / OBJ / BREP** (whole studio, or selected parts from the
  Parts list). STL, 3MF and OBJ ask for the resolution: Coarse, Medium, Fine or Custom (the largest distance from the
  true surface, and the largest angle between neighbouring facets). 3MF keeps each part's name and colour, and is what
  current slicers prefer. STL is binary; tick *Text (ASCII) STL* for a program that can't read that.

**Feature list** — the eyes beside the origin, the planes and sketches hide and show them. A feature or sketch you're
making shows in the list (in bold) where it will go, and the parts it makes appear in Parts in italics, before you
confirm it. Double-click to edit any
feature; the model rolls back while you edit and everything
after it regenerates when you accept. Right-click for rename, suppress, roll to here, hide/show, delete, and
**Add to new folder** to group features that sit next to each other (collapse a folder with its arrow; right-click
a folder to rename, suppress all, ungroup or delete it; drag features in and out). **Copy and paste features**: select
them and press `Ctrl+C` (or right-click → *Copy*), then `Ctrl+V` pastes copies at the rollback bar — in this Part
Studio or another, even in another FreeShape window — or right-click → *Paste after this*. A pasted extrude of a
pasted sketch uses the new sketch; references to features you didn't copy are kept, so pasted elsewhere a feature
may need its faces picked again (it turns red). One Undo takes the paste back.
Drag the blue **rollback bar** to see the model at any point in history; new features are inserted at the bar.
Features that fail to regenerate turn red — hover them for the reason. A feature that fails changes nothing
in the model (it never leaves half its result), and one whose edge or face has gone upstream — its pocket
suppressed, say — says *Missing edge reference* rather than quietly using some other edge; re-pick it. A sketch
whose dimensions a variable has pushed out of reach says so too. Hover over a feature to see what it made
tinted on the model (its faces, or a sketch's curves); click it and what it made is shown just as if you'd picked
it there, in the selection colour, like Onshape. The other way round, pick a face or edge in the view and the
feature that made it is marked in the list (a fillet's round face or its edges mark the Fillet; a plane marks
Top, Front, Right or its Plane feature). A click on empty
space, or `Esc`, deselects the features as well.

**Parts list** — solids, compounds, surfaces and curves are listed under headings when there is more than one kind:
click a heading to fold it, and its eye hides or shows all of them (the eye beside *Parts* does every part).
Right-click a part for rename, colour, hide/isolate, mass properties and per-part export. Select several
parts (here or in the 3D view) and right-click to hide, isolate, export or **Auto colour** them all at once.
As in Onshape, each click in the parts list or the feature list **adds** to the selection (click again to drop
one; Shift+click picks a run). The parts list and the 3D view pick the same parts, planes clicked in the list
are picked in the view, and `Esc` or a click on empty space clears it all.

**Check interference** — select two or more parts (in the list or the view), right-click ▸ *Check interference*:
where any of them overlap is shown in red, with each pair and its overlap volume listed. The red goes when the
model next changes. (Assemblies have the same check on their toolbar.)

**Measure** — select anything and its main measurement shows in the bottom-right corner, as in Onshape
(`Min dist: 107.521 mm`, `Area: …`, `Volume: …`); click it for everything else — the X/Y/Z offsets, the angle,
centre to centre, radius, mass and centre of mass. Vertices of parts and sketch points (line ends, centres) can be
picked straight away. The **(x)** button next to the value adds a **Variable** (measured) for exactly that
measurement and those picks: a `#variable` that is re-measured whenever the model changes (sketch edits included),
so dimensions and features using it follow along.

**View options** — the menu under the view cube has Onshape's options: isometric, dimetric and trimetric
views, previous view (Alt+Left), zoom to window (W or Shift+Z), named views (below), perspective view,
orient normal to sketch on edit, and how parts are drawn — shaded with or without edges, unshaded or translucent;
hidden edges removed or dashed; tangent edges shown, hidden or as phantom lines; high quality; highlighted
boundary edges of surfaces; and seam edges. *Graphics preferences…* gathers them in one window. (A seam edge is
the line where a round face such as a cylinder, cone, sphere or torus closes on itself. OpenCascade needs one, but
it isn't a real edge, so FreeShape normally leaves it out. *Show seam edges* draws it, to see where a mesher will
find it; you still can't select it.)

**Named views** are saved in the file. *Use in all files* also keeps a view's direction for every file on this
computer; going to one of those fits the model. Drawings list both in *Insert view* and *View properties*, under
*Looking from*; a drawing keeps the direction it was given if the named view changes later.

**Save image (PNG)…** in the Document menu saves the 3D view of a part studio or assembly as a picture: 1, 2 or 3
times the screen's size, with a transparent background and with just the parts, if you like.

**Section view** — the section button (or `Shift+X` / `Ctrl+Shift+X`) slices the model so you can see inside. Pick the Top / Front /
Right plane, or select a face first to cut exactly there; drag the slider or type an offset, and tick *Flip* for the
other side.

**Big imports** — large STEP files are read in the background with a progress window (and a Cancel button), so
FreeShape doesn't freeze while it works; the 3D view is prepared in the background too, and stays quick even with
hundreds of parts. An imported STEP is kept in the `.fshape` as exact geometry (OpenCascade BREP, with the part
names and colours), so opening the file later doesn't translate the STEP again. Read STEP files and their 3D view
are also cached on your computer (`%LOCALAPPDATA%\FreeShape\step_cache` on Windows, `~/.cache/FreeShape/step_cache`
elsewhere; oldest entries go past 3 GB; safe to delete), so a big model opens quickly the second time.

**STL meshes** — Import (or drag in) an `.stl` and each separate body in it becomes a **solid part** you can model on:
fillet it, cut it, sketch on its faces. Flat areas are merged back into single faces; curved ones stay made of
the mesh's triangles, so they can't be filleted as one round face. A body whose mesh has holes in it comes in as a
surface. Meshes over 200,000 triangles are refused: simplify them first (Decimate in Blender, or MeshLab). An STL
goes into a Part Studio; to use it in an assembly, insert that part.

**Derived parts** — a part brought in from another Part Studio uses the copy saved in your file while the source
file hasn't changed since, so the source isn't loaded and rebuilt each time; edit the source (or open it in a tab)
and the part follows it again.

**Imported colours** — STEP files keep their part names and colours, including models where only some faces are
coloured; the colours stay on those faces after later features like fillets and cuts.

**Autosave and recovery** — open documents are saved in the background every minute. If FreeShape closes
unexpectedly, the next start offers to bring back your unsaved work. (Running two FreeShape windows at once is fine.)

**Dark mode** — View → Theme. **Language** — View → Language (from the next start; anything not translated yet shows in English). **Shiny surfaces** (Onshape-style highlights) — View → Shiny surfaces. **Recent files** — Document → Open recent.

## Assemblies

Click **+** at the bottom left and choose **Create Assembly** (or Document → New Assembly, Ctrl+Shift+N). An assembly
tab puts parts together and lets them move the way the real thing would — like Onshape's Assembly tab.

- **Insert** (`I`) — pick parts from any open Part Studio tab (or a whole Part Studio at once), or from a `.fshape`
  or STEP file. Parts from Part Studios stay **linked**: change the part in its tab and the assembly updates when
  you come back to it. The first part inserted is **fixed** (⚓); everything else can move.
- **Sub-assemblies** — open assemblies are listed in the Insert panel too (*as a sub-assembly*), and *From file…*
  takes a `.fasm`. A sub-assembly moves as one rigid group: drag any of its parts and the rest follow, and it is
  fixed, hidden or deleted as a whole. Mate to any of its parts. Edit it in its own tab (or file) and the assembly
  follows; its parts are listed as *Sub-assembly <1> / Part <1>*.
- **Drag** a part with the left mouse button to move it. Mated parts move only the way their mates allow — drag
  the arm of a hinge and it swings round the pin. If nothing in a mated group is fixed, the whole group slides.
- **Move / rotate triad** — click a part and a triad appears where you clicked, like Onshape's: drag an **arrow**
  to slide along that axis, the **ring** at its end to turn about that axis (hold Shift for 15° steps), a
  **square** to slide in that plane, or the **ball** to move freely. The distance or angle shows while you drag —
  just type a number and press Enter to set it exactly (no need to click the box). Mates still apply (a hinged part turns about its hinge). Esc or a
  click on empty space hides it.
- **Mates** — pick a mate type, then click one thing on each part: a flat face, a round face (the end nearest
  your click), a circular edge (its centre) or a straight edge. The second part jumps into place, with a live
  preview; **Flip** turns it the other way round, **⟳ 90°** turns it a quarter, and there's an offset and angle.

  | Mate | Key | Motion left |
  |---|---|---|
  | Fastened | `M`, `Shift+F` | none |
  | Revolute | `Shift+R` | rotation about the axis |
  | Slider | `Shift+L` | sliding along the axis |
  | Cylindrical | | sliding and rotation along the axis |
  | Planar | | sliding and turning on the plane |
  | Ball | | rotation about a point |

  A mate that can't hold together with the others turns red and is left out, so the rest still works.
  Right-click mates to edit, suppress or delete them; selecting a mate shows its connectors in the view.
- **Instances** — right-click for rename, fix / unfix, hide, isolate, colour, **Move / rotate** by exact amounts,
  duplicate, open its Part Studio, mass properties and the degrees of freedom it has left.
- **Interference check** — shows in red where parts overlap, with the overlap volume.
- **Bill of materials** — each different part with its quantity, volume and mass; copy it or save it as CSV.
- **Export** — STEP keeps the assembly structure, part names and colours; STL is one mesh; 3MF keeps each part's
  name and colour and stores a repeated part once; OBJ has an object for each part; BREP is the exact
  OpenCascade geometry (no names or colours).

Assemblies save as `.fasm`. The file links to the Part Studio files and also keeps a copy of every part, so it
still opens if a Part Studio file goes missing (it says so, and shows the saved copy). Try it with
`examples/hinge.fasm`.

**Tabs** — each tab along the bottom is a Part Studio or an Assembly. **Import STEP** and **Open** put the file in a new tab (or reuse the current tab if it's empty); **+** adds a new Part Studio or Assembly (Ctrl+N for a Part Studio). Drag tabs to reorder, double-click to rename, right-click for rename / duplicate / close, or middle-click / Ctrl+W to close. To bring a STEP into the model you're working on instead, use Document → *Import STEP into this tab*.

Part Studios save as `.fshape`, and older `.fcad` files still open (plain JSON of the feature history — imported parts are embedded as exact geometry; files from 2.0 and earlier that hold the STEP itself are converted when next saved). Since 2.5 parts are numbered within the feature that makes them, so suppressing a feature never renumbers later parts; files from 2.4 and earlier are converted as they open (assemblies, drawings and derived parts that use them still find their parts), and a file saved in 2.5 shouldn't be edited in an older version. Saving writes the new file alongside and swaps it in, so a save that fails part-way never leaves an empty file.

## Sheet metal

1. Sketch the outline of the sheet (e.g. a rectangle), then **Sheet metal**: pick the region and set the
   thickness, inside bend radius and K-factor (0.44 is right for most steel and aluminium).
2. **Flange**: click the edges to bend up, set the length (measured to the outside of the bend) and angle.
   *Outside the edge* makes the part grow by the bend; *inside the edge* keeps the outline size. Tick *Bend the
   other way* to bend down. Flanges can go on the ends of other flanges.
3. Add holes and cut-outs with the normal tools (sketch on a face + extrude cut, or Hole). Move, turn or copy
   the part with **Transform** and it stays sheet metal; Scale turns it into a plain part.
4. **Flat pattern** shows it unfolded; **Export flat pattern (DXF)** gives the laser-cutting file: outline on
   layer CUT, dashed bend lines on layer BEND with "UP 90° R1.5" notes. Right-click the part for the same, or
   for a drawing of the flat pattern.

Where two bends meet at a corner, a **corner relief** (a square notch, 1.5 × thickness by default) is cut
automatically so the corner folds cleanly; turn it off or change its size in the Sheet metal feature.

**Hems**, **jogs** and **tabs** add to the sheet, and **Convert to sheet metal** turns a flat plate of even
thickness (imported or extruded) into sheet metal. **Nesting** lays flat patterns out on stock sheets, with
material use, weight and cost, and exports the layout to DXF.

The flat is exact: each bend uses *angle × (radius + K × thickness)* of sheet. Not yet: rolled / conical sheet,
and cuts that cross a bend (they're left out of the flat).

## Simulation

**Simulation** (the beam-on-a-wall button on the Part Studio toolbar) shows how a part stresses and bends under load —
a linear static analysis, run on your computer.

1. Pick the **Fixed faces** (shown green) — where the part is bolted, glued or clamped.
2. Pick **Force on faces** (red) and type the total force in newtons, then which way it pushes (down, up, along X or Y,
   or square into the faces); and / or pick **Pressure on faces** (purple) and type it in MPa (1 MPa = 1 N/mm² = 10 bar).
3. Choose the **Material** and click **Run**. It runs in the background, so you can keep turning the view; click
   Cancel to stop it.

The part is then drawn coloured by **von Mises stress** (or **Deflection**), with the colour key in the panel and
the bending exaggerated so you can see it (untick *Exaggerate* for true scale). The panel gives the largest stress and
deflection and the **safety factor** — the material's yield strength over the largest stress: under 1 the part
yields, under 1.5 it's marginal. **Mesh** sets how finely the part is divided: Fine is more accurate round small
holes and fillets, and slower.

The setup is saved with the Part Studio and its faces follow the model, so change the design and click Run again.
The largest stress is often right at the edge of a fixed face: a perfectly rigid support is sharper than any real
bolt or clamp, and that peak grows as the mesh gets finer, so judge the part by the stress a little away from it.
A part imported from **STL** is slower to simulate (about three times the elements): each little flat facet of its
curves is a face the mesh has to follow, and a round hole is many faces to pick — pick its large flat faces instead.
It's one part at a time, one material, small deflections and stresses below yield. Materials are taken as the same
in every direction, so a 3D-printed part is weaker across its layers than the results say — leave a good margin.

### Heat

Switch the panel to **Heat** to see how hot a part runs — a heatsink, an enclosure, a motor mount.

1. Pick the faces the heat goes into (**Heat in**, orange) and type the power in watts — a chip's power, a motor's
   losses.
2. If something holds part of it at a fixed temperature (a water-cooled plate), pick those faces under **Held at a
   temperature** (blue). Faces sitting on something that barely conducts (a circuit board) go under **Insulated**
   (grey).
3. Every other face is cooled by the air. Choose the **Cooling** — still air, a slow or strong fan, water — which
   sets the convection coefficient beside it (type your own if you know it), the **Finish**, which sets how much heat
   the surface radiates (anodised or painted radiates well, bare shiny metal hardly at all), and the **Air**
   temperature. Then **Run**.

The part is coloured by temperature, and the panel gives the hottest point, the average temperature of the heated
faces and the **thermal resistance** in °C/W — the temperature rise of the heated faces per watt, as heatsink data
sheets quote it, so you can compare designs directly.

It's the settled temperature (how hot it ends up, not how fast it gets there). The cooling coefficients are typical
values, and real ones depend on the fin spacing, orientation and air speed. Radiation is worked out as though every
surface sees the room: between closely spaced fins the surfaces mostly see each other, so a finned heatsink in still
air will run a little hotter than shown — leave a margin.

## Drawings

Click **+** → **Create Drawing…** (or Document → New Drawing, or right-click a part → *Create drawing…*). Pick
what to draw — one part, every part in a Part Studio, or a whole Assembly — the sheet size (A4–A0), and the
projection: **first angle** (ISO / BS 8888, UK & Europe) or **third angle** (ANSI). FreeShape lays out the front,
plan, side and isometric views at the biggest standard scale that fits, with a border and a title block.

- **Views** are worked out from the 3D model with hidden-line removal: visible edges thick, hidden edges dashed,
  centre marks on holes (hidden edges start off on very busy views like gears — right-click a view to show
  them). Complex parts show a quick version first while the exact views are worked out. **Insert view** adds another (front / top / side / back / bottom / isometric, any scale);
  **Projected view** — pick a view, then click beside it for the view from that side (off a corner gives an
  isometric). Projected views stay lined up with the view they came from; drag views to move them.
- **Dimension** (`D`): click an edge then empty space for its length, two parallel edges for the distance
  between them (a cylinder's two outline edges give its Ø), a hole's edge for its Ø (an arc gives R), or two
  points — corners or hole centres — or a point and an edge; then click where the dimension goes (above/below for
  horizontal, left/right for vertical). Double-click one to add text before/after it (e.g. `4× `, ` THRU`),
  set decimal places, or change its direction.
- **Dimensions follow the model**: change the part in its Part Studio and the drawing updates with the new
  sizes when you come back to it. If an edge disappears, its dimension turns red.
- **Projected view** also has a key: `P`. **Notes** (`N`), and **Sheet** for the size, scale, projection and title block (title, drawing number,
  revision, drawn by, date, company, material, general tolerances).
- **Export DXF** — AutoCAD DXF with real AutoCAD dimensions (grip-edit or restyle them in AutoCAD), Arial
  text and layers (VISIBLE, HIDDEN, CENTER, DIM, NOTE, BORDER, TITLE …), at paper size or with the views at
  true 1:1 size (each view, detail views and views with their own scale included; dimensions read the model's
  sizes either way). **Export PDF** — vector, at the exact sheet size, ready to print.

Drawings save as `.fdwg` and keep a copy of the model, so they still open if the Part Studio is missing.

## Scripting

Everything the UI does goes through a small Python API, so models can be generated from code.
See `examples/make_bracket.py`. Inside the app, **plugins** add features and commands, and **Document ▸ Plugins ▸
Run a Python script…** runs a script against the open Part Studio — both are described in [PLUGINS.md](../PLUGINS.md).

**Export as Python script** (Document menu) writes the tab you're on — and the tabs linked to it: the Part Studios
an assembly uses, the drawings of them — as one Python script that builds it all again. It comes in three parts,
*1. CAD model*, *2. Assembly*, *3. Drawing*, and your typed variables (Variable feature: a length, angle or number
you entered) come first as plain Python values — change `wall = 3` to `wall = 4` and run it again for the thicker
version. Sketches are written one point, curve and dimension per line; other features as their settings. Every face, edge,
corner or sketch area a feature uses has a comment saying what it is (`# face of Bracket — flat, facing +Z, 1200 mm²,
centre (20, 15, 10)`) above the fingerprint FreeShape finds it by.

**Run Python script…** (Document menu) runs such a script and opens what it builds as new tabs (either Run command
works for both kinds of script: an exported project opens as tabs, a plugin-style script runs on the open Part
Studio). From a terminal,
`python my_model.py [folder]` saves the files instead (needs FreeShape's source on the Python path). A script is a
Python program, so only run ones you trust. A script keeps working as long as a saved file would: it goes through
the same loader. Parts an assembly uses from a Part Studio that wasn't exported with it, imported STEP files and
pictures are kept inside the script (in its `DATA` section at the end).


## Updates

When FreeShape starts it asks GitHub for the latest release's version number, in the background. If yours is older, a
notice shows both numbers: **View release** opens the releases page in your browser, **Skip this version** stays quiet
until the next one, and **Later** asks again next time. FreeShape never downloads or installs anything itself, and sends
nothing about you or your designs (GitHub sees your IP address, as with any web page). **Help** checks at any
time, or turns the check at startup off; setting the environment variable `FREESHAPE_NO_UPDATE_CHECK=1` does too.

## Honest limits

This is a capable hobby/prototyping tool, not a replacement for Onshape:

- **No FeatureScript** (Python plugins cover some of the same ground — see [PLUGINS.md](../PLUGINS.md)).
- Some feature options are still missing — conic fillets, loft guide curves and tangency to a face, and
  parting-line draft; sweep takes one guide curve; Rib takes straight lines that already reach the part; Fill
  has no curvature continuity or guide curves; and there's no Extend surface, Replace face or Wrap yet. [FEATURE_PARITY.md](../FEATURE_PARITY.md) has the full list.
- Sub-assemblies are rigid (no flexible sub-assemblies yet), and there are no mate limits.
- Sheet metal has no rolled / conical sheet, and cuts that cross a bend are left out of the flat pattern.
- Drawings have no broken views, angle dimensions, hole tables, GD&T or multiple sheets yet.
- Simulation is linear static on one part: no assemblies, contact, vibration (modal) or large deflections yet;
  heat is steady state only, with no thermal expansion stress yet.
- The installers aren't code-signed yet, so Windows and macOS warn the first time you run them.
- **No real-time collaboration, branching or cloud storage** (it is deliberately local).
- **Face and edge tracking**: faces an Extrude or Revolve makes are named after the sketch curve each came from
  (an Extrude's caps are its start and end), and an edge after the two faces it runs between, like Onshape's
  persistent naming. A fillet, cut or boss that trims a face passes its name on, so later features keep their
  faces and edges however the sketch or the depth changes, and a notch drawn across a filleted edge keeps the
  fillet on both pieces. Faces other features make (fillet rounds, holes, sweeps, lofts, imported parts) have no
  name: references to them are re-found by position, shape and where they sit in the part (an inside or outside
  corner, which way the faces meet), so a drastic change can still make a feature on them lose its reference
  (it turns red rather than moving to another one; you re-pick it). Faces and edges picked in older files are
  found that way too until they're re-picked. Sketch regions are tracked like Onshape's, by the sketch
  curves around their outside: draw holes in a sketch after extruding it and they go through; notch or fillet its
  outline and the feature follows; draw a line right across it and the whole area is still used (pick one piece
  again if you want only that). Regions picked in older files are found by position until picked again.
- Exported Python scripts refer to picked faces and edges by the same geometric fingerprint (labelled in plain
  English), not by readable selectors, so they are best edited through their variables at the top.
- The sketch solver is a numerical least-squares solver: it is fine for typical sketches (tens of entities),
  not for huge ones.
- Drawings are in millimetres whatever the document unit.
