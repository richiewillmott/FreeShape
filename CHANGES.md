# FreeShape revisions


## Unreleased

- **A note's font, size, bold, italic and colour**: the *Note* dialog now has more than the text — pick a font
  (Arial, Times New Roman, Courier New, Verdana, Georgia, Tahoma, Helvetica or Calibri), pick a height from
  1 px to 50 px, and **B**/**I** for bold and italic, plus a colour button. Bold, italic, the font and the colour
  are saved with the note and used when it is drawn.

- **Complex (stepped and broken) sections in drawings, and straight sections at any angle**: draw an open polyline
  on the sheet over a view, close the sketch, select it and click *Section view*, then click where the section
  goes — the side you click from is the side you look from (perpendicular to the path's longest segment). The
  material in front of the folded cutting surface is removed and each segment's cut face is hatched (a stepped
  section's connecting plane, seen edge-on, is not). A sketch that is closed, branching, broken or crosses
  itself is refused with a message. The cutting path is drawn on the parent view with thick marks at its bends
  and the letters/arrows at its ends, can be dragged by either end or as a whole, and survives saving and
  reopening. A straight cutting line can likewise be horizontal, vertical or inclined at any angle (it still
  snaps level/upright when clicked nearly so).

- **Dragging a section's cutting line by its ends, with hover feedback**: the ends of a section's cutting line
  on the parent view can now be grabbed and dragged (the end moves, the rest of the line stays), as can the
  whole line by its middle — moving the line moves the cut. Hovering the letters, arrows, ends or title of a
  section shows the move cursor, so what can be dragged is visible before the grab. The arrow is grabbed by
  its shaft just beyond the end, the end itself by its tip.

- **Dimension side lines stay anchored when the dimension moves**: dragging a linear, angular, radius/Ø or sheet-
  dimension now only moves the dimension line and its label; the extension lines stay anchored on the part and
  grow/shrink to reach the new position. The change commits as a single undo step.

- **Open model from a drawing view's menu**: right-click a model view in a drawing and *Open model* (the first row, above *View properties…*)
  switches to the linked Part Studio or Assembly — the tab showing it, or its file if it isn't open. A drawing with no model behind it
  flashes a message instead of failing.

- **Datum axes and drawing centre lines**: a model can now have datum axes (started from the command palette) —
  a *Middle axis* halfway between two parallel faces, planes, holes or circular edges (along their longer side;
  *Turn 90°* swaps it) or a *Circle axis* through the centre of a round face or circular edge. Like a datum
  plane, an axis is an editable, hideable feature that is saved and rebuilt with the model, drawn as a dash-dot
  centre line, and accepted everywhere an axis is picked (revolve, circular pattern and the rest). The drawing
  toolbar's *Middle axis* / *Circle axis* buttons instead place centre lines directly on the drawing: click a
  round edge or hole centre on a view (or on a sketch drawn on the sheet) for its axis line, or two elements for
  the line between them. Press-and-drag a line — or double-click it — to adjust how far it extends past its
  element (or back to automatic). Centre lines print and export on the CENTER layer, follow their view or
  sketch when it moves, and delete with it.

- **Tolerances on drawing dimensions**: the dimension dialog gained a *Tolerance* field — symmetric ±,
  upper/lower deviations, or an ISO fit class (the full ISO 286 range, e.g. `Ø25 H7`) with a choice of showing
  the class, the deviations stacked beside the value, or both. ISO deviations follow the measured size when the
  model changes; screen, PDF and DXF agree. Radius and angle dimensions take symmetric/deviation tolerances.

- **Sketch layers and a Layer Manager**: sketches in a Part Studio now have layers (name, colour, visibility,
  locking, line type and width in mm), managed from *View ▸ Layer Manager…* — tick *Current* for the layer new
  geometry is drawn on, then *Apply* (one Undo step; *Cancel* discards). Layer `0` is always there and looks
  exactly as sketches always have. In a sketch, right-click a curve and use *Layer ▸* to move it (or the whole
  selection) to another layer. A hidden layer's curves are not drawn or picked but still take part in
  constraints, regions and features; a locked layer's curves stay visible and snappable but can't be selected,
  dragged, trimmed or deleted. Split, trim, extend, fillet, offset, mirror, patterns and copy/paste keep the
  source curve's layer. Layers are saved in the file and old files open unchanged. Sketches drawn straight on a
  drawing sheet have their own layer table in the drawing, managed by the same *Layer Manager* (opened from the
  drawing tab itself), with layers assigned by right-click while the sheet sketch is being edited; the drawing's
  own print layers are unchanged.

- **Broken-out (local) sections in drawings**: draw any closed sketch on the sheet over a view, close it,
  select it and click *Broken-out section*, then pick the depth on a linked view, where the cutting plane
  follows the mouse (snapping to corners, edges and centres, or type the distance from the front face); the
  area to be cut is shaded while you work. Inside the contour the material is removed down to that plane, the
  cut faces are hatched, and the boundary is a thin line shown only where it lies on the part; no separate view
  is created. Double-click the boundary to change it, Delete removes it, and several can live on one view.
  They survive saving, reopening and model edits, and print/export (PDF, DXF) as shown.

- **Sketches straight on the drawing sheet**: the drawing toolbar's **+** menu starts a 2D sketch right on the
  sheet — *Line, Circle, Polyline, Rectangle, 3-point arc, Ellipse, Spline, Polygon, Point* — with *Move, Copy,
  Rotate, Mirror, Scale, Offset, Trim, Extend, Erase, Fillet, Chamfer, Array* and *Dimension* inside it. It edits
  with the same sketcher as Part Studio (snaps, constraints, dimensions, Undo/Redo), on an empty sheet or beside
  views; *Close sketch* leaves it on the sheet as one object that can be selected, dragged anywhere, deleted, and
  double-clicked to edit again. Sheet sketches print and export (PDF, DXF) at paper size; construction geometry
  doesn't. A new *Scale* tool (in sketches everywhere) scales selected geometry about a point by a typed factor.
  A closed sheet sketch can also be dimensioned on the sheet itself — with the *Dimension* tool, or *Dimension*
  in its menu: the dimension prints and exports like any other, stays with the sketch when it is moved or edited,
  and goes with it when the sketch is deleted.

- **Custom sheet sizes and larger formats in drawings**: *Sheet and title block* (and New drawing) now offer a
  **Custom** size — enter the width and height in millimetres yourself (10–5000 mm) — alongside the standard
  sheets. The sheet takes the custom size, portrait works as usual, and the title block shows *Custom*. The
  custom size is remembered in the drawing file and in the settings, so New drawing defaults to it. Large-format
  sizes are also in the list — A0x2, A0x3, A1x3, A1x4, A2x3, A2x4, A2x5, A3x3 through A3x7 and A4x3 through A4x7 —
  where the pair of numbers is the sheet's length and height in millimetres (e.g. A3x4 is 420 × 1189 mm).

- **Angular dimensions, and linear dimensions from a circle's centre**: in a drawing, *Dimension* on two edges that
  aren't parallel now makes the angle between them — click the two edges, then click where the arc should go; the
  arc and its value in degrees are for the side you clicked on (the acute angle, or its supplement to 180°), and
  the dimension follows the model when the part changes, like the others. And a circle picked first no longer
  settles for a diameter or radius at once: click a second point, circle or edge instead, and you get a linear
  dimension from the circle's centre — horizontal, vertical or aligned, as you place it. Clicking empty space
  after a circle still gives its diameter (or radius, for an arc), as before. While placing a linear dimension,
  **H** or **V** forces it horizontal or vertical (press the same key again to let the placement decide); on a
  single circle those keys instead make a linear dimension of its width or height across, in place of Ø. The
  direction can be changed later in the dimension's dialog too. That dialog (double-click a dimension) also has
  **Ø**, **R** and **°** buttons under *After the value*, for symbols that are awkward to type: each puts its
  symbol at the cursor in the field you were last typing in (Ø and R go to *Before the value*, ° to *After the
  value*, until a field is touched). The *Dimension* button on the drawing toolbar is now a ▾ menu — *Dimension*,
  *Horizontal dimension*, *Vertical dimension* and *Angular dimension* — and the button runs the kind picked
  last, as elsewhere; in Angular mode points, circles and parallel edges are refused with a message instead.
- **A dimension's text label can be moved on its own**: in a drawing, the text of a dimension (linear, angular,
  Ø/R) can be grabbed and dragged separately from the dimension itself — click the label and move it; the dimension
  line and arrows stay put. Dragging the dimension itself (its line or arrows) moves the whole thing, with the text
  following and keeping its own offset. The label offset is saved with the drawing.
- **Surface finish symbol on a drawing**: the drawing toolbar has a *Surface finish* tool — click an edge in a view
  to place the symbol, which follows that edge when the model changes, or click an empty spot on the sheet to place
  it free, not tied to any edge. Double-click the symbol (or choose *Surface finish settings…* from its menu) to
  set the value (Ra/Rz presets or a custom value), the symbol type (no treatment specified, material removal required,
  or material removal prohibited), mirroring, rotation angle, and the symbol height on the paper.
- **Blank drawings — an empty sheet, with no model behind it**: in *New drawing*, under **No model**, choose
  **Blank drawing — empty sheet**. Before, a drawing could only be made from an open Part Studio or Assembly, and
  with none open FreeShape stopped with "Make (or open) a part or an assembly first". A blank drawing has the sheet
  size, border and title block you pick, takes notes, and saves, reopens and exports (DXF and PDF) like any other
  drawing. A model can also be attached later: *Insert view* on a blank drawing offers the models already open, or
  opens one from a file (a Part Studio, an Assembly, or a STEP, BREP or STL file), links the drawing to it, and
  carries on to place the view.
- **Sketches with many dimensions are quicker to work in**: in a sketch with about 50 dimensions, zooming and moving
  the view is around three times as fast, and dragging a point or line two to three times as fast, with a much
  shorter hitch when a drag starts. What a sketch is drawn with is kept until it changes, not worked out again for
  every frame; solving takes less than half the time; and the shaded areas that a drag doesn't change are kept, the
  others catching up a few at a time. Sketches solve as before.
- **Stress simulation is about ten times faster**, and takes far less memory: solving a small bracket took over 20
  seconds and now takes about 2. The mesh and the answers are the same. If a part has a separate piece that is pushed
  but not held, it now says so, where it used to show a movement of trillions of millimetres.
- **Clicking in big models is quick again** (#181): in a model of more than about 400 features, every click on a face
  or edge froze the window, from several seconds to over a minute. To mark the feature that made what you picked,
  FreeShape rebuilt the model around every feature. Now it reads what each feature did from the model it already has.
  The feature that gets marked is the same. Thanks to appositeit for the fix.
- **A selection box round a detailed part no longer stalls** (#182): FreeShape worked out a reference for every face,
  edge and corner in the box, only to find that such a mix has no single measurement. Now it checks that first. What
  the corner bar shows is the same. Thanks to appositeit for the fix.


## 3.4.0

**FreeShape 3.4: in your browser, and sketches that behave.** FreeShape Online (beta) runs in a web browser with
nothing to install; drag to roll the view; long feature dialogs scroll; seam edges can be shown; plugin settings fold
away in groups; and many sketch and geometry fixes. Thanks to otaolafranc, Tanops, thomaaz81 and JanYorrick95 for the
reports and ideas.

- **FreeShape Online (beta)** — the program in a web browser, at <https://freeshape.github.io/>: nothing to install, no
  account. It runs completely on your own computer, not on a server: files are opened from and saved to your PC like
  normal, and never uploaded. For Chrome, Edge and Firefox. The desktop program is still the main one: it starts faster, works offline and has simulation, which the online version doesn't have yet.
- **Five geometry cases put right** (#179), all found by Tanops, with thanks:
  - *Up to next* and *Up to part* where the part covers only some of the profile went round it and on for a long
    way. Now it's an error that says so. The same goes for the other *Up to* ends, revolves and surfaces.
  - A pattern or mirror of a pocket together with a boss standing in it left the boss out of the copies. Features are
    now repeated in the order they were made.
  - *Move face* right through a part left an empty part in the list. Now it's an error, and the part stays as it was.
  - A fillet on as many inside corners as outside ones was refused with "The fillet didn't change the part".
  - An extrude with a depth of almost nothing, or a revolve of 0°, gave a raw OpenCascade message. Now they say what's
    wrong.
- **Show seam edges** (#119): a new option under View ▸ Display (and in the view cube's menu and Graphics
  preferences) draws the seam edges, the line where a cylinder, cone, sphere or torus closes on itself. OpenCascade
  needs them, but they aren't real edges, so FreeShape leaves them out. With the option on you can see where
  they are, for example before meshing for a simulation. They still can't be selected, and the option is
  remembered. Thanks to otaolafranc for the suggestion.
- **Roll the view by dragging** (#178): **Shift+right-drag** turns the view about the middle of the screen, and the
  model follows the mouse round it, as dragging outside the circle does in Inventor and Abaqus. A small marker
  shows the centre while it turns. Before, the only way to roll the view was the view cube's curved arrows, 90° at
  a time. It works in every mouse style: Shift+right-drag, or Shift+middle-drag in the CAD and OpenSCAD styles,
  whose Shift+right-drag already did something. Thanks to JanYorrick95 for the idea.
- **Fix adds only what isn't held already** (#175): fixing a circle that had a diameter also gave it a radius,
  and Fix on something already fully defined still added a fix and a radius, with no warning. Now Fix adds a fix
  or a radius only where it holds something more: a circle with a diameter just has its centre fixed. When
  nothing would be added, it says the sketch already holds it in place and adds nothing. Thanks to otaolafranc for
  spotting it.
- **Deleting a projected corner deletes only that one** (#173): parts' corners projected into a sketch are points
  on their own, and deleting one of them, or any curve, also deleted every other such point in the sketch. Now
  only what was deleted goes, with the points of deleted curves that nothing else uses. Thanks to otaolafranc for
  spotting it.
- **No extra region around a sketch on a tilted plane** (#174): a sketch on a plane at an angle, such as a 3-point
  plane, could show a large square region around its curves, which could be selected and used like any other.
  It was the area outside all the curves, which isn't a region. Thanks to otaolafranc for spotting it.
- **A point's badges can be reached** (#168): hovering a sketch point shows its Coincident, Point-on and join badges,
  but moving the mouse from the point to one of them crossed the point's curve on the way, so the badges vanished
  and the curve lit up instead. Now they stay while the mouse is between the point and its badges, and the curve
  doesn't light up there. Thanks to otaolafranc for spotting it.
- **Collapsible groups for plugin settings** (#166): a plugin feature with many settings can put them in groups
  with `api.group(label, fields, collapsed=False)`. Click a group's heading to fold its settings away or bring
  them back, so a long dialog stays short. A group can start folded, and the dialog remembers how each was left.
  A folded group's values still count, and a selection box folded away stops taking clicks. The plugin API is now
  version 3 (see PLUGINS.md). Thanks to thomaaz81 for the idea.
- **Small follow-ups in sketches and selection boxes** (#111, #123, #161, #169):
  - Hovering a constraint's badge now lights up its points as clearly as its curves: a Midpoint's point, for
    example.
  - A curve fixed with the Fix tool has one badge on the curve, not one on each end. Deleting it frees the curve.
  - Hovering a projected or intersected badge says where it comes from, such as "Projected from an edge of
    Part 1 (Extrude 1)", and lights up that edge or face in the model.
  - Right-click a selection box for **Remove lost picks**, which takes out every pick whose reference has gone, in
    one go. A lost pick's row stays red when it's selected.

  Thanks to otaolafranc for these.
- **Tall feature dialogs scroll, and picks fade while previewing** (#166):
  - A feature dialog taller than the view, such as a plugin feature with twenty settings on a laptop screen,
    couldn't be seen to the bottom. Now its settings scroll, and the title, ✓ / ✕, message and Preview slider stay
    in place. It fits itself again when the window is resized, and dialogs that fit don't scroll.
  - A feature's picked faces now fade as its Preview slider goes towards After (solid at Before, half by
    default, little more than an outline at After), so what the feature makes can be seen through them. Their
    edges stay drawn in full.

  Thanks to thomaaz81 for asking.
- **Sketch fixes** (#141, #167, #168, #170):
  - **Tangent** between a line and a circle did nothing when the circle was picked first. It works either way now,
    and sketches saved with one like that are put right when opened.
  - **Equal, Parallel, Perpendicular, Concentric and Tangent** change the second pick to suit the first, as in
    Onshape: two circles of R5 and R10 made equal both become R5, not R7.83.
  - **Delete on a curve's end or centre point** no longer deletes the curve. As in Onshape, it does nothing to the
    point, and says so. Hover the point to see its badges, including Coincident ones and, where curves meet, the
    join itself. Select a badge and press Delete to remove just that constraint; deleting the join pulls the lines
    apart, so lines drawn joined can be separated again. To delete the curve, select the curve.

  Thanks to Tanops and otaolafranc for reporting these.
- **Projected and intersected curves use the Use and Intersect icons** (#160) — their badge in a sketch is now the
  icon of the tool that made them, so there is one icon for each, and your own `use.png` / `use_intersect.png` from
  the icons folder are the badge too. Save the built-in icons no longer writes a separate `projected.png` and
  `intersected.png`. Thanks to otaolafranc for spotting it.

## 3.3.0

**FreeShape 3.3: seven languages, and sketches that keep up with the model.** The interface in German, Spanish,
French, Italian, Japanese, Russian and Simplified Chinese; projected and intersected edges that follow their part;
driven dimensions, angles measured in the corner they're placed in, and copy and paste inside a sketch; better
picking where parts touch; Shift+Enter for another of the same feature; and many fillet, shell, draft and mirror
cases that failed quietly now work or say why. Thanks to Tanops, otaolafranc and asa4321 for the reports and files.

- **Seven more languages** (#148) — View ▸ Language chooses the language FreeShape starts in: German, Spanish, French,
  Italian, Japanese, Russian or Simplified Chinese, as well as English. Translated so far: the menus, home screen,
  side panels, tool search, every toolbar, all the feature dialogs, the S menu and Customize toolbar. Messages and the
  Assembly, Drawing and Simulation panels are still in English. Every language says "(unchecked)" until a native
  speaker has been through it: corrections are very welcome, see [docs/TRANSLATING.md](docs/TRANSLATING.md). Thanks to
  asa4321 for asking and offering to check the Japanese, and to mirivlad, whose PR #58 showed the way.
- **Long labels in dialogs are no longer cut off** — they wrap, and a dialog opens wider when a tick box needs it
  ("Tangent propagation…" in Fillet and Chamfer, "Keep orientation…" in Curve pattern).
- **A sketch point dragged onto a yellow guide stays there** (#151) — let go of a point or a circle's centre on a
  horizontal or vertical guide and the Horizontal / Vertical constraint is added, as it already was for a point being
  drawn; before, the guide showed but nothing was added. Nothing is added where the sketch's constraints already keep
  it level, or don't allow it, and Shift drags without guides. The dot also stays on a point its constraints hold,
  rather than following the mouse and jumping back when let go. Thanks to otaolafranc for reporting it.
- **Clearer constraint badges in sketches** (#160, #161, #162):
  - Hovering a constraint's badge lights up the curves and points it applies to, as in Onshape.
  - A projected or intersected curve has one badge, on the curve, rather than one on each fixed end. Deleting
    that badge removes the whole link.
  - Badges are drawn with the constraint's icon, the same as its tool in the toolbar, instead of a letter. Your
    own icons from the icons folder are used there too.

  Thanks to otaolafranc for asking.
- **A fillet on smooth edges says so, and shells thicker than the corner rounds work** (#150, cases 9 and 11):
  - Smooth joins (where an earlier round meets a flat face) have no corner to round. A Fillet or Chamfer picking
    them did nothing and said it worked. Now they're left out with a warning, or, if only those were picked, it's
    an error saying to edit the earlier fillet instead.
  - A fillet that changes nothing at all is an error too.
  - A Shell thicker than the part's corner rounds (a 2.15 mm wall on R2 corners) failed. Now it's made with sharp
    inside corners there, as Onshape does.

  Thanks to Tanops for the cases and files.
- **No more silently broken drafts and mirror joins** (#150, cases 4–7):
  - A Draft next to a chamfer gave an invalid solid. It's now repaired, and the drafted face is right.
  - A Draft where the face meets mirrored fillets gave a wrong or broken solid with no error. It now says so: "The
    draft made a broken solid here… Try the draft before the fillet / chamfer". The part is left as it was;
    before, the failed draft could even damage it.
  - A part joined to its mirror image had a broken face at the seam. Joins like that are now repaired.

  Thanks to Tanops for the cases and files.
- **Enter and Shift+Enter accept a feature, and fillets remember their size** (#140, #163, #164):
  - Enter accepts the open feature even after a click in the 3D view (it only worked once you'd clicked in the
    dialog).
  - Shift+Enter accepts it and starts another of the same type with the same settings (sizes, options) and
    nothing picked yet.
  - A new Fillet or Chamfer starts with the sizes of the last one you made, as do sketch fillets and chamfers.
    That's handy when the same radius or chamfer is used everywhere, as for CNC.

  Thanks to Tanops and otaolafranc for asking.
- **Tests no longer touch your own FreeShape settings** — they read and write a settings file of their own.
- **A fillet or chamfer whose edges are partly gone still works** (#111) — after an earlier change (a hole moved
  or removed), a fillet with some picked edges that no longer exist failed as a whole ("Missing edge reference").
  Now it rounds the edges it can find, and shows in orange in the feature list, saying how many it left out. Open
  it and the lost picks are the bold red rows, ready to take out or pick again. It only fails when none of its
  edges are left. Thanks to otaolafranc for reporting it.
- **Driven (reference) dimensions** (#131, #139), as in Onshape:
  - Dimensioning a size the sketch already sets no longer locks it. The new dimension goes in **driven**: grey, it
    shows the size and follows it, but holds nothing.
  - Right-click a dimension to **Make driven** or **Make driving**.
  - A driven dimension can't be typed into.
  - A dimension that only repeats others no longer makes the sketch say "fully defined" while a size is still free.
    The solver counted it as fixing one more freedom.

  Thanks to Tanops and otaolafranc for reporting it.
- **Angle dimensions measure the corner they're placed in** (#138) — between two lines there are two angles (say
  37° and 143°), and FreeShape always took the one between the lines' drawn directions, so typing the angle you
  meant was refused. Now it measures the corner where you put the dimension, as Onshape, and draws it as an arc
  there. Drag its label into another corner to dimension that angle instead. Angles in saved files keep their
  meaning. Thanks to Tanops for reporting it.
- **Ctrl+C / Ctrl+V in a sketch** (#145) — select sketch curves or points, Ctrl+C, then Ctrl+V: a copy appears
  under the mouse and follows it until a click puts it down, as in Onshape. Esc takes it away. The copy keeps the
  constraints and dimensions between its own pieces, but not those tying it to the rest of the sketch. It can be
  pasted into another sketch too. Outside a sketch, Ctrl+C / Ctrl+V still copy features. Thanks to Tanops for
  reporting it and otaolafranc for asking.
- **Select other… while a feature is open** (#112) — right-click in the view (or press `) with a feature's dialog
  open to list everything under the mouse that its active box can take, such as the same edge on each of two
  touching parts. Choosing one puts it in the box, and the ones already in the box are ticked. Before, the menu only
  worked with nothing open. Thanks to otaolafranc for asking.
- **Extrude Remove's arrow points where it cuts** (#143) — Remove from a sketch on a part's face cut down into
  the part, as it should, but the arrow kept pointing out and the preview showed nothing cut. Now, when a cut would
  miss everything the way it's set, the dialog turns "Opposite direction" on, so the arrow, the preview and what's
  saved all go into the part. Thanks to Tanops for reporting it.
- **Picking with touching parts, and choosing highlight colours** (#112):
  - Clicking an edge where two parts touch picks that part's edge, rather than taking out the other part's edge from
    the box.
  - A padlock beside a selection box's ✕ (grey and open, or black and shut when locked): locked, clicks in the
    view only add. A click on a picked edge's
    highlight then picks the next part's edge under it. The row's ✕, Delete and Clear still take picks out.
  - Right-click a selection box for **Colour each pick**: every pick gets its own colour, in its row and in the
    view.
  - A pick whose reference has been lost shows in bold red in its box.
  - Graphics preferences (the view cube's menu) has **Selected colour** and **Under the mouse colour**, with a
    button to put the defaults back. A pick whose row in a box is under the mouse lights up in that same colour
    (it was red), so there is one hover colour everywhere.

  Thanks to otaolafranc for asking.
- **Intersect follows its face, and both show what they are** (#123) — what Intersect brings into a sketch (where a
  face or part crosses the sketch plane) now follows the part when it changes, as Use already did. When a face
  crosses in more or fewer curves after a change, each piece goes to the nearest new curve of its kind. Projected
  and intersected geometry no longer shows the anchor ⚓ of fixed geometry: projected shows ⇩, intersected ∩, and
  hovering the icon says what it follows. Thanks to otaolafranc for the nudge.
- **Projected edges follow their part** (#123) — an edge brought into a sketch with Use now stays linked to the edge
  it came from: change the part (make the square 15 x 15, move it, resize a hole) and the projected line, circle or
  arc moves with it, along with anything attached to it, as in Onshape. Before, it stayed where it was first put.
  Sketches made before this keep their projections where they are; use the edges again to link them. Thanks to
  otaolafranc for reporting it.
- **Shell next to a fillet makes an open tray** (#142, #149) — removing a face that meets a rounded edge used to say
  "Shell 1 created" and leave the part solid. Now the tray is made, with the round kept. Where it still can't be
  shelled (e.g. two removed faces next to a round), it says so instead of pretending it worked. Thanks to Tanops for
  the report and the fix.
- **Dimension labels come along with their shapes** (#152) — move a circle, line or point in a sketch, or change its
  size, and the dimension's number moves with it, rather than staying where it was put and trailing a long line
  behind. A radius or diameter keeps its side of the circle and its gap from the edge. Thanks to otaolafranc for
  reporting it.
- **Resizing a sketch no longer loses half a slot** (#150) — areas bounded by the same curves, such as the two halves of
  a slot's round end, could be mixed up when a dimension or variable changed, so one half was cut twice and the other
  not at all. They are now matched up together. Files made before this are put right when opened.
- **Overlapping sketch shapes extrude and revolve as one** (#150) — circles and rectangles drawn over one another, all
  picked, could give an extra part of nonsense size or "Feature produced no solid", also with Up to face.
- **Move face works on mirrored parts** (#150) — it did nothing on the flat faces of the mirrored half.
- **Sketches and extrudes on a mirrored part's faces go outwards** (#150) — like those on any other face, and so do
  planes and directions picked from one; they went into the part. What you have already made stays as it was: pick
  the face again to turn it round. Thanks to Tanops for the list of cases, with files, behind these four.

## 3.2.0

**FreeShape 3.2: frames, and the community's first big round.** Structural frames after Onshape's (members along
sketches and edges, trims, gussets, end caps and a cut list); tab groups; a toolbar you can lay out yourself; a
preview slider in every feature; and in sketches, select first and then press the tool, as in Onshape. Most of it
came from contributors: thanks to CebirSoftware, Tanops and otaolafranc.

- **Frames** (PR #127 by CebirSoftware) — a *Frame* group in the Part Studio toolbar, after Onshape's frame tools. **Frame** sweeps a profile
  along sketch curves, edges, vertices and the edges of picked faces, parts and whole sketches: a library of standard
  sections (square, rectangular and round tube, angle, UPN channel, IPE / HEA / HEB beams, flat, square and round bar,
  or a custom size) or your own sketch profile; alignment at the profile origin, the centroid, nine points of the
  section, one of its corners or a sketch point you pick, with an optional X / Y offset (a picture of the profile in
  the dialog shows the points, corners numbered, and takes clicks), an angle measured from a reference you pick,
  mirroring (the members of a closed loop all run the same way, the profile's +X into the loop; on a picked flat face
  its +Y points out of the face; along the edges of a picked part its axes follow the outward normals of the two faces
  that meet at the edge, +Y out of one and +X out of the other, so a corner alignment closes the cage: bottom left
  outside the part, top right inside it), *Lock profile faces*, *Merge tangent segments*, miter / butt / coped butt /
  none corners with a flip arrow, per-corner overrides picked on the path's corner points (only corners can be
  picked), and *Limit frame ends*; while the tool is open the parts its path lies on are drawn see-through, so members
  that sit inside them show clearly. **Frame trim** trims ordered groups of segments against one another, or segments
  to a face or plane. **Gusset** adds triangle or rectangle plates at the edges where two segments meet, centred or
  aligned. **End cap** closes segment ends with a matching, rectangular or round plate, inside or on the end, with
  fillet or chamfer corners. **Tag profile** gives a sketch profile its standard, description, alignment points and
  cut list columns. **Cut list** collects the segments, gussets and end caps into a table (item, quantity, length, end
  angles, description, standard, your columns and overrides) that follows the model: reorder and hide columns, copy it
  or export CSV, and click a row to select its parts. Frame segments keep their cut list data through Transform,
  Mirror, patterns and booleans.
- **Selection boxes show what a row is** (PR #129 by CebirSoftware) — with the mouse over a pick's row in a feature dialog's selection box, that
  pick (edge, corner, face, part, sketch curve …) stands out in red in the view, over everything else, so it is plain
  what the row's × will take out.
- **Tab groups** (PR #128 by CebirSoftware) — the **+** beside the tabs also offers *Create Group…*. A group is a button on the tab strip that
  holds any of your open tabs (Part Studios, Assemblies, Drawings); its tabs stay off the strip, except the one you
  are in. Click the group to search its tabs, open one, take one out (×), add another tab (+) or create a new Part
  Studio, Assembly or Drawing inside it; right-click a tab for *Move to group*, or a group to rename or delete it
  (its tabs stay open). Groups last for the session, as open tabs do.
- **A click in a number box selects its value** (PR #126 by Tanops) — as in Onshape, clicking into a value box (a
  depth, an angle, a Variable's value, mate and move values, the section view offset, simulation inputs, sketch text
  size, export and nesting settings) selects the whole value, so you just type the new one. Click again, or press
  Left / Right, to put the cursor in it and change part of it; a drag across part of the value keeps just that part.
- **An open feature's sketches show through the parts** (PR #113 by Tanops) — while a feature is open, the sketches
  it uses are drawn faintly through the parts in front of them, with its picks in them, and can be clicked through
  those parts: a cut's circle on a plane inside the block it cuts can be unpicked and picked again. Only the box
  holding those picks clicks through; with another box active (Direction, say), the click takes the face in front.
  A sketch whose picks have all been taken out stays shown until the feature closes.
- **New dividers in Customize toolbar** (#122, PR #125 by Tanops) — while the window is open, dividers are drawn
  wider in the accent colour and dragged along the toolbar like tools; drag one onto the window to take it off. Drag
  *Drag a new divider onto the toolbar* from the window to add one where the line shows, or press **Add divider**
  (Alt+D) to put one after the row picked in the list. New dividers are saved with the toolbar and gone after Reset
  to default. The window now follows the dark theme. Thanks to otaolafranc for asking.
- **Clicks in an open feature land on the parts before it** (#109, PR #110 by Tanops) — while a feature's dialog is
  open, the view shows the parts as they were before it, and that's what you pick on; the feature's result is drawn
  over them, see-through, as in Onshape. A face clicked in a Fillet's or Chamfer's edges box is the face before the
  fillet, so a bigger radius no longer gives "Missing edge reference", and a face whose edges are partly picked gets
  the rest added rather than swapped (all picked: the click takes them out). A pattern's copies can't be picked into
  that pattern, from the view or the Parts list. Thanks to otaolafranc for spotting the real cause.
- **Customize toolbar** (#45, PR #114 by Tanops) — right-click a toolbar (or View ▸ Customize toolbar…) to put its
  tools in your own order, as in Onshape. While the window is open, drag a tool along the toolbar (a line shows where
  it will go), let go of it over another tool so they share a ▾ button, open a ▾ and drag its tools up or down, or
  drag a tool onto the window to take it off. The window's list does the same with drag and drop, tick boxes and
  keyboard buttons. Reset to default puts a toolbar back as it came. The Part Studio, Sketch, Assembly and Drawing
  toolbars each keep their own layout between sessions, so the Sketch toolbar's Extrude can sit next to Select.
- **Preview slider** (#94, PRs #115 and #124 by Tanops) — every feature's dialog has a Preview slider at its foot, as in
  Onshape: slide it left to see the model before the feature, right to see it after (the parts it changes fade out
  and its result turns solid). It starts in the middle, the feature's result see-through over the parts before it;
  double-click it to put it back there. Clicks still land on the parts before the feature wherever it is. Its words
  are readable in the dark theme, and a part fading out shows only its own front surface, not its back edges.
- **Dragged sketch points snap and join** (#117) — a point dragged with Select now snaps to points, curves,
  midpoints and the face's edges as a point being drawn does, with the same marker and horizontal / vertical guides,
  and is held there when you let go: coincident with a point, on a curve, at a midpoint. Drag an arc's end onto a
  line's end and they're joined. Hold Shift to drag without snapping. A point never snaps to its own curves, and
  nothing is added where the sketch's other constraints won't allow it. Thanks to otaolafranc for reporting it.
- **A closed feature's preview no longer comes back** — a feature dialog draws its preview just after each change;
  closed in that moment (Cancel, ✓, or opening another feature), the preview could still run and draw the closed
  feature over the view, its picks and see-through parts back after Cancel, or over the next feature opened.
- **Pick areas and part geometry inside a sketch** (#121) — with Select, a click inside one of the sketch's areas
  picks it (click again to take it out), and Extrude, Revolve and Sweep from the sketch (its toolbar, Shift+E /
  Shift+W) then use just the areas picked; with none picked, all of them, as before. Parts' edges, corners and faces
  can be picked in the sketch too, and U (or the Use button) projects them all at once: an edge as a fixed line or
  arc, a corner as a fixed point, a face as its edges. With nothing picked, Use still lets you click edges one by
  one. What a click would pick lights up under the mouse first, as the sketch's curves do. A click on empty space,
  Esc or Space clears the picks. Thanks to otaolafranc for the suggestion and for testing it.
- **Revolve axis and Sweep path picked in the sketch** (#121) — as in Onshape, pick first, then press the tool: with
  one straight sketch line picked, Revolve from the sketch (its toolbar, Shift+W) takes that line as the axis, and
  the areas, including any the line is a side of, are still the profile; with sketch curves picked that join end
  to end, Sweep from the sketch takes them as the path. Anything else picked (two lines, a circle, curves that don't
  join) leaves the axis or path for you to pick, as before. Thanks to otaolafranc for the suggestion.
- **A line begun and cancelled leaves nothing behind** (#116, PR #133 by Tanops) — with the Line tool, the first
  click's point stayed in the sketch if the line was then cancelled, with whatever held it where it snapped (a
  constraint on a curve or a part's edge). Now Esc, another tool, a double-click or finishing the sketch takes the
  click back, and leaves no empty undo step. Thanks to otaolafranc for reporting it.

## 3.1.0

**FreeShape 3.1: features that follow your edits.** Faces and edges are named after the sketch curves they came from,
as in Onshape, so fillets and chamfers stay put when the model changes; threads made for 3D printing; live linear and
circular sketch patterns; and a round of Onshape polish — mate connectors made right in the dialog, Enclose filling
hollow parts, Trim on circles and arcs, toolbar ▾ buttons that remember your pick.

- **Thread: angle, starts, print fit and lead-in** (#105) — the Thread feature now has a *Thread angle* (60° ISO,
  55° BSP/Whitworth or your own), a *Number of starts* for multi-start threads (each start one pitch apart, so a
  2-start thread screws on twice as fast), *Print fit* presets for 3D-printed threads (Close 0.1 mm, Normal
  0.15 mm, Loose 0.25 mm per part, or Custom), and a *Lead-in chamfer at open ends*: a 45° bevel to the minor
  diameter on shafts and a countersink to the major diameter on holes, so the first turn isn't a thin sliver. The
  note in the dialog gives the coarsest layer height that prints the thread cleanly. Threads in existing files are
  unchanged (60°, one start, their own clearance, no chamfer).
- **Live sketch patterns** (#99) — a sketch linear pattern now stays editable. A dimensioned construction line
  from the first item gives its direction and spacing, and every copy is tied to it: turn the line, constrain it
  (horizontal, parallel to an edge …) or change its length and the copies follow — or delete that length and
  dimension between two copies instead. The count shows as **×N** at the end of each direction's line: click it to
  change it (1 drops that direction). Changing the original changes every copy. Picking a line for the direction
  keeps the pattern parallel to it.
- **The feature you're making shows in the feature list** (#98) — in bold, where it will go, while its dialog (or a
  new sketch) is open, renamed as you type; the parts it would make appear in Parts in italics. Cancel and both go
  back.
- **Transform → Translate by line** (#97) — one box takes either a line (move by its length and direction) or the
  point to move from; only a point opens a second box, which takes points only, for where to move to.
- **Sketch regions keep their features through sketch edits** — a region picked for an Extrude (or any feature) is
  now found again by the sketch curves around its outside, which keep their ids when the sketch changes. Go back to
  the sketch and draw holes in it, and they go through the Extrude, as in Onshape. Before, regions were found by
  position and size only: a big hole made the Extrude take the hole's disc instead, two holes made it fail with
  "Missing sketch region", and several small ones made it extrude one tiny disc. Changes to the outline itself —
  a notch cut into an edge, filleted corners, a tab — are followed too: the region whose outside still runs along
  all of its old curves is the one. A line drawn right across it keeps the whole area: its pieces are joined back
  into one face, so the part stays as it was (pick one piece again if you want only that). Regions picked in older
  files are still found by position until picked again.
- **Faces and edges keep their features through edits** — an Extrude or Revolve now names the faces it makes
  after the sketch curves they come from (and an Extrude's start and end caps), and an edge after the two faces it
  runs between, as Onshape does. Fillets, chamfers, shells and other features that picked them find them again by
  that name, however much the sketch or the depth changes; a fillet, a cut or a boss that trims a face passes its
  name on. Before, they were found by position and size only: making an Extrude deeper, making a hole in its sketch
  bigger, or reshaping the sketch a lot made the fillet or chamfer on it fail with "Missing edge reference". A
  notch drawn across a filleted edge now keeps the fillet on both pieces. Rebuilding is no slower (faster on big
  parts: a named edge is found straight away). Faces made by other features (fillet rounds, holes) and edges and
  faces picked in older files are still found by position, as before.
- **New mate connector, right in the dialog** (#67) — wherever a feature asks for a mate connector or an axis
  (Revolve and Circular pattern axes; Transform's rotate / distance axis and its two mate connectors), the list
  now ends with *New mate connector…*: pick a face, edge or vertex and it goes at the place on it nearest the
  click, drawn as a mate connector; *Next point* (or Shift) moves it on and the arrow flips its Z. It's kept in that
  feature, like Onshape's implicit mate connectors, so you no longer have to add a Mate connector feature first.
- **Live circular sketch patterns** — a sketch circular pattern now stays editable like a linear one: two
  construction lines from the centre (to the first item, and to its first copy) with the angle between them
  dimensioned drive the copies. Change the angle and they turn; move the centre (pick a sketch point, such as a
  circle's centre, and the pattern follows it) or change the original and they follow. Its count shows as **×N**
  past the second line: click it to change it, and the copies keep the angle they span (all the way round stays
  all the way round). Also, changing a linear pattern's spacing no longer drags the original along with it: the
  copies move, the original stays.
- **Trim works on circles and arcs** — Trim used to delete a whole circle or arc; now it removes just the piece
  you click, up to where other curves cross it, as it does for lines: a circle becomes an arc, an arc leaves one or
  two pieces. The pieces keep the centre, an arc's own end points (so a trimmed fillet stays joined to its lines)
  and the radius dimension.
- **Enclose fills the spaces inside parts** (#101) — pick solid parts and Enclose makes a solid of every space
  they close off, each a part of its own: a hollow part's voids, the space between a case's bottom and its lid, or a
  pocket closed off by a plane across it (before, picking a hollow part gave it back with its void filled).
  *Keep the surfaces* is now *Keep tools*, as elsewhere, and works for solid parts too: picking one ticks it for
  you, so the part stays; untick it and the parts are used up, leaving just the spaces. Enclose features in
  existing files are unchanged.
- **Toolbar ▾ buttons remember your pick** — as in Onshape, picking a tool from a ▾ menu (Enclose under Thicken,
  Thread under Hole, Circular pattern under Linear pattern …) puts it on the button, so the next click starts it
  again. The ▾ menus show their tools at full toolbar size.
- **Sketch pattern fixes** (#99) — while you drag in a sketch its filled areas now move with the geometry, not
  only when you let go. With a pattern line's length deleted, dragging a copy now moves the pattern (it didn't
  move before) and dragging the original no longer pulls the spacing out of shape. A click on one of the lines
  being patterned places the start point on it instead of taking it as the direction. The count box (×N) steps
  up and down with the mouse wheel.
- **Dimension tool pointer and highlight** (#106) — as in Onshape, in the sketch dimension tool the pointer is a
  cross with a small dimension mark, so you can see you're dimensioning, and the line, circle or point a click
  would dimension lights up as the mouse goes over it. The drawing tools show a plain cross.
- **Double-click another feature to carry on there** (#107) — as in Onshape, while you're editing a sketch or a
  feature, double-clicking another feature in the list accepts what you're doing (as ✓ does) and opens that one:
  add a shape to a sketch, double-click its Extrude and pick the new area straight away. If the edit can't be
  accepted you stay in it; and where the open box takes what you double-click (an Extrude's sketch areas, a
  pattern's features) it's a pick as before.
- **The sketch grid fills the view** (#108) — the grid now covers all of the sketch plane on screen, however the
  view is turned or zoomed; before, it was a square around the middle of the screen, so a tilted or zoomed-out view
  had empty corners. Seen very slantwise, the grid lines step out ten times so there aren't too many.
- **View → Keep Z up when rotating (turntable)** — rotating turns about the vertical, so the model never rolls
  over; the Up/Down arrows stop at straight down and straight up. Thanks to gntech (#71).

## 3.0.0

**FreeShape 3.0: simulation.** Stress and heat analysis of your parts, on your own computer — what Onshape keeps for
its paid plans. Plus STL meshes as solids, redrawn icons and a Flatpak.

- **Stress simulation** — stress and deflection of a part under load, run on your computer (in Onshape this needs a paid
  plan). Fix faces, put a force or a pressure on others, pick one of 13 materials (steels, aluminium, copper, titanium,
  brass, PLA, PETG, ABS, nylon …) and Run: the part is coloured by von Mises stress or deflection, with the
  bending exaggerated, the largest stress and deflection, and a safety factor. Quadratic elements, checked
  against beam theory. The setup is saved with the Part Studio and follows the model through edits.
- **Heat simulation** — switch the Simulation panel to *Heat*: put watts into faces, hold others at a temperature
  or insulate them, choose the cooling (still air, fans, water) and the surface finish, and see how hot the part
  runs, with the thermal resistance in °C/W as heatsink data sheets give it. Steady state, with convection and
  radiation; checked against textbook conduction, fin and radiation answers. Copper added to the materials.
- **Import STL meshes as solids.** *Import STEP / BREP / STL*, Open or dragging a file in: each separate body in the
  mesh becomes a solid part you can fillet, cut and sketch on, with flat areas merged back into single faces (curved
  ones stay faceted). Inside-out meshes are turned the right way; a mesh with holes comes in as a surface. Kept in the
  `.fshape` as exact geometry, like an imported STEP.
- **Redrawn icons** — every toolbar icon redrawn in one style: solids in true isometric, pale faces, and blue only
  on what the tool makes or changes. The sketch constraint tools are drawn rather than typed (no more blank Fix
  icon where a font lacked ⚓), and pages and the accent colour follow the dark theme.
- **FreeShape as a Flatpak:** each release now has `FreeShape-<version>-x86_64.flatpak` —
  `flatpak install --user` it (or double-click it) on Bazzite, Fedora Silverblue, SteamOS, Mint and any other system
  with Flatpak. It puts FreeShape in the app menu, and `.fshape`, `.fasm` and `.fdwg` files show their own icons and
  open in it. (Attached to the release, not on Flathub.)
- **Open / Save dialogs readable on a dark desktop** ([#103](https://github.com/richiewillmott/FreeShape/issues/103)):
  with a dark system theme (KDE on Wayland, say) the file lists had dark text on a dark background and the Back /
  Up / New folder buttons all but vanished. FreeShape's dialogs now take its own light or dark colours, and the
  matching light or dark variant of the desktop's icon theme.
- **Hidden parts are left out of automatic choices.** A new Extrude, Revolve or Sweep that touches a part you've hidden
  no longer switches to Add and merges into it (where the new material then stayed hidden): it looks only at the
  parts you can see ([#96](https://github.com/richiewillmott/FreeShape/issues/96)). Picking Add yourself still merges
  with every part it touches.
- **Hole: Parts to drill.** A hole drills the parts in this box (none: all of them, as before), and only they decide
  where its head and nut pocket go. With parts hidden, a new hole fills it with the ones you can see. A hidden part
  sitting in the same place but taller used to set where the nut pocket went, so it came out thin in the part you
  could see ([#80](https://github.com/richiewillmott/FreeShape/issues/80)).
- **A sketch line inside the part being made can be picked** — for an Extrude's Direction, say. The feature's own
  preview hid it from the mouse, though you could see it there
  ([#93](https://github.com/richiewillmott/FreeShape/issues/93)).
- **A sketch on a part's face has its origin where the world origin lies on that face**, as in Onshape, not at the
  middle of the face — so moving a sketch from Front onto a face in front of it leaves the drawing where it was.
  Sketches already on faces keep their origin ([#95](https://github.com/richiewillmott/FreeShape/issues/95)).
- **Dialogs look right again** ([#100](https://github.com/richiewillmott/FreeShape/issues/100)): drop-down lists (such
  as *What to pattern*) open as a plain list under the box, without the black bars above and below it; and a
  selection box shows up to 8 picks in full — it used to cut the last row off and squeeze a scrollbar against the ×s
  with only five. Past 8 it scrolls, with the ×s kept clear of the scrollbar.
- **Split with a whole part** ([#102](https://github.com/richiewillmott/FreeShape/issues/102)): a surface body (or a
  solid, which cuts with its faces) can be a Split tool — click it in the parts list, so a surface inside the part,
  or a hidden one, can be used. A one-face surface cuts right through unless *Trim to face boundaries* is ticked;
  with *Keep tools* off it is used up.
- **Auto explode lifts parts off what they sit on.** Parts on a fixed plate — gears on their shafts, say — now come
  straight up off it, clear of the shafts they're on, instead of sliding out sideways whenever they sat nearer the
  plate's end than its top. Parts side by side (meshing gears too) lift together rather than in a staircase; a stack
  still comes apart in order, washer then nut.

## 2.9.0

Extrude along any direction with a starting offset; holes from several sketches with nut pockets; points and normal
conditions in Loft; Tangent propagation in Fillet; Boolean offset; Face split; mate connectors placed as in Onshape;
and a long list of fixes from testing.

- **A fillet or chamfer that gets stuck no longer freezes FreeShape.** On some edges the geometry engine (OpenCascade)
  never finishes. Anything but simple straight and round edges is now worked out in a separate process and given up
  after 20 seconds with a message; the same stuck blend isn't waited for again. If OpenCascade crashes there, FreeShape
  carries on.
- **Extrude: the second end has its own direction arrow**, in the dialog (beside *Second end type*) and in the view —
  click the second arrow to turn it round. The first end's arrow now turns only the first end; the second stays where
  it is. With both ends on one side the extrusion is what lies between them
  ([#72](https://github.com/richiewillmott/FreeShape/issues/72)).
- **Sketch keys work after a dimension box.** Pressing Esc on the box that pops up after drawing (or Enter in it) left
  the keyboard on another part of the window, so D, L, R … did nothing until the view was clicked
  ([#74](https://github.com/richiewillmott/FreeShape/issues/74)).
- **The mouse wheel over a number box in a feature dialog turns its value** up or down: 1 a notch, Shift 10, Ctrl 0.1;
  counts by 1. A box holding an expression is left alone ([#75](https://github.com/richiewillmott/FreeShape/issues/75)).
- **Selection boxes, as Onshape's** ([#76](https://github.com/richiewillmott/FreeShape/issues/76)): an empty box shows
  just what it's for (no "Click to select" row or ✕); a click anywhere in a box makes it the one being picked for (a
  click on its empty row used to highlight the row and leave the other box active); the whole box lights up under the
  mouse; **Space** empties the box being picked for, from the view, the lists or the dialog.
- **Extrude: Direction and Starting offset** — extrude along an edge, sketch line or round face's axis instead of
  square to the sketch, and start a distance away from the sketch. *Stop short by* now works for *Up to part* and *Up
  to next* too. FEATURE_PARITY.md no longer claims options Extrude didn't have
  ([#77](https://github.com/richiewillmott/FreeShape/issues/77)).
- **View ▸ Icons ▸ Save the built-in icons** now saves every icon, including the direction arrow (*Opposite
  direction*: `dir_normal`, `dir_flipped`), the sketch constraint glyphs and *Finish sketch*
  ([#78](https://github.com/richiewillmott/FreeShape/issues/78)).
- **Hole** ([#79](https://github.com/richiewillmott/FreeShape/issues/79),
  [#80](https://github.com/richiewillmott/FreeShape/issues/80)):
  - A new hole no longer takes the latest sketch by itself — only a sketch selected in the feature list, or what you
    pick.
  - **Hole points**: pick sketch points and circle centres one by one, from any number of sketches (or still a whole
    sketch). Each hole goes into the material from its own side; **Drill these the other way** flips single holes.
  - **Own counterbore / countersink size** for ISO holes, and the **countersink angle**.
  - **Nut pocket** (a FreeShape extra): hex or square, ISO nut sizes for the hole size or your own, a clearance, measured
    from the hole's far end (through several parts: the last one) or its start, at an offset, as thick as the nut, a
    set depth, or out to the face to slide the nut in; and turned to any angle.
- **Loft** ([#81](https://github.com/richiewillmott/FreeShape/issues/81)): a **point** (sketch point or vertex) can be
  the first or last profile — a cone from a circle and a point off to one side; **Start / End condition: Normal to
  profile**, with a magnitude.
- **P hides and shows all planes** — yours as well as Top, Front and Right (View ▸ *Show planes*)
  ([#82](https://github.com/richiewillmott/FreeShape/issues/82)).
- **Shell works on a loft between circles.** OpenCascade couldn't offset the cone a loft makes (its seam is a curve,
  not a line): Shell failed inwards and made a broken solid outwards. Such round faces are now remade cleanly before
  shelling, and a broken result is never kept ([#83](https://github.com/richiewillmott/FreeShape/issues/83)).
- **Fillet: Tangent propagation** checkbox. Off, only the picked edges are rounded, even where they carry on smoothly
  into another round ([#84](https://github.com/richiewillmott/FreeShape/issues/84)).
- **Surface / Thin: a click on a sketch curve takes just that curve**, as in Onshape — not the whole chain it is part
  of. Picking the two sides of a U makes two flat surfaces, not the U; curves picked that touch still make one
  surface, and a second click takes a curve out again ([#85](https://github.com/richiewillmott/FreeShape/issues/85)).
- **Split** ([#86](https://github.com/richiewillmott/FreeShape/issues/86)): **Face** split — divide the picked faces
  where planes, faces or sketch curves cross them, the part staying one part; **Trim to face boundaries** (a face
  cuts only as far as it goes); **Keep tools** (off: a surface whose faces did the cutting is used up); and surfaces
  can be split as well as solids. (Several tools at once already worked, each keeping both sides or one.)
- **Mate connector, as Onshape's** ([#87](https://github.com/richiewillmott/FreeShape/issues/87)): the face, edge or
  vertex under the mouse shows every place a connector can go on it; a click on the face puts it at the place nearest
  the click; hold **Shift** over a face to lock it while you move to a place and click it. (A tap of Shift with
  nothing under the mouse still steps to the next place.)
- Found while testing: a click on something already picked in one box, while another box is the active one, now
  puts it in the active box too (e.g. a hole's point into *Drill these the other way*) instead of taking it out of
  the first.

From a second round of testing:

- **Extrude with a Direction** ([#77](https://github.com/richiewillmott/FreeShape/issues/77),
  [#91](https://github.com/richiewillmott/FreeShape/issues/91)): the *Starting offset* now slides the start along the
  direction (it lifted it straight up, off the line it should follow); *Draft* works with a direction (it failed);
  and a **plane or flat face** can be the direction — the extrusion goes square to it.
- **Hole starts where it goes into the part** ([#80](https://github.com/richiewillmott/FreeShape/issues/80)), as
  Onshape: a hole from a sketch point off in the air (an offset plane beside a round part) used to put its
  counterbore out in the air too. On a curved face the counterbore / countersink starts deep enough to be wholly in
  the material, and a nut pocket is a whole nut thick everywhere and open to the outside. *Start from the sketch
  plane* keeps the old way.
- **Fillet without Tangent propagation** ([#84](https://github.com/richiewillmott/FreeShape/issues/84)): the round
  stops square where the picked edge carries on smoothly into a bend (it ran on into the bend in a tapering tail and
  took the edge there away); where the bend turns back into the material it fails, as in Onshape.
- **Boolean** (#84): **Keep tools** for Union too (the union is a new part); **Offset** — the tools grown or shrunk
  before Subtract / Intersect, all their faces or the ones picked (a clearance round a part).
- **Split with several tools** works from the dialog — picking a second plane or face did nothing
  ([#86](https://github.com/richiewillmott/FreeShape/issues/86)); a split that cuts nothing is an error while the
  dialog is open, keeping one side or both.
- **Mate connector** ([#87](https://github.com/richiewillmott/FreeShape/issues/87)): the place a click would take is
  drawn as the connector (its axes) while you hover; **Align Z / Align X** turn its main and secondary axes along an
  edge, axis, flat face or plane.
- **Sketch plane box** ([#88](https://github.com/richiewillmott/FreeShape/issues/88)): after its ✕, the next plane
  or flat face clicked (in the view or the list) is the new sketch plane, keeping what's drawn. Taking everything out
  of a new Extrude also lets go of the part it had picked to add to.
- **Plane from a sketch line and a point** (and line + angle) ([#89](https://github.com/richiewillmott/FreeShape/issues/89)):
  sketch curves can be picked for a plane as well as part edges.
- **No stray edge on round walls** ([#90](https://github.com/richiewillmott/FreeShape/issues/90)): a circle cut by
  lines left an edge at the circle's start point on the extruded wall (Onshape has none), which a later hole then
  "removed".
- **The origin has its own eye** in the feature list ([#92](https://github.com/richiewillmott/FreeShape/issues/92)).

## 2.8.1

- **Sketch linear pattern: the second direction works.** The Enter that accepted *Spacing* was also taken as "no
  second direction", so it was never offered. Clicking away from the box now goes on to the second direction too
  ([#65](https://github.com/richiewillmott/FreeShape/issues/65)).
- **Sketch patterns say what to do next**: a label beside the mouse (how many are selected, then the centre, the start
  point, where the next copy goes), a cross pointer and a target mark while a point is wanted (#65).

## 2.8.0

Save image with a transparent background; named views in drawings and shared by all files; the parts list in sections;
sketch patterns with a live preview; more to pick as an axis; an update notice.

- **Parts list in sections**: when a Part Studio has more than one kind, the list is divided into **Solids**,
  **Compounds**, **Surfaces** and **Curves**. Each heading folds and has an eye that hides or shows all of them; the
  eye beside *Parts* does every part ([#56](https://github.com/richiewillmott/FreeShape/issues/56)).
- **Save image** (Document ▸ *Save image (PNG)…*): the 3D view as a picture, with a **transparent background**, up to
  three times as sharp as the screen, parts only or with the planes and sketches
  ([#69](https://github.com/richiewillmott/FreeShape/issues/69)).
- **Named views in drawings**: *Insert view* and *View properties* list the model's named views after the standard
  ones ([#70](https://github.com/richiewillmott/FreeShape/issues/70)).
- **Named views for all files**: *Use in all files* keeps a named view's direction for every file on this computer;
  going to it fits the model (#70).
- **Update notice**: when FreeShape starts it asks GitHub, in the background, whether there's a newer release, and if so
  shows its version number beside yours with **View release** (opens the releases page), **Skip this version** and
  **Later**. Nothing is downloaded or installed, and nothing happens offline. *Help* checks any time or turns it off.
- **Help menu**: Keyboard shortcuts, updates and About FreeShape, which were under Document.
- **Helix has its own toolbar button**, beside Plane instead of hidden under it.
- **Space clears the selection from the feature and parts lists too**: after a click in either list, Space did
  nothing. Picking a face, edge or vertex also marks its part in the parts list with a light band, as the feature
  that made it already was ([#55](https://github.com/richiewillmott/FreeShape/issues/55)).
- **Drawings of simple parts** no longer keep saying the exact views are being worked out when they already are.
- **Drawing tabs keep their own icon** after the theme is changed or icons are reloaded; they turned into the
  Part Studio icon ([#68](https://github.com/richiewillmott/FreeShape/issues/68)).
- **More to pick as an axis**: a round face (cylinder, cone, torus or other turned face) gives its axis, wherever an
  edge or sketch line did — Circular pattern, Revolve, Transform, Linear pattern's directions, plugins. Circular
  pattern, Revolve and Transform also take a **mate connector's** Z axis, from the list with the world axes. Files
  that use these need this version or later ([#67](https://github.com/richiewillmott/FreeShape/issues/67)).
- **Circular pattern asks for its axis**: a new one with nothing picked says so, instead of quietly turning about
  world Z. Existing ones are unchanged (#67).
- **Transform ▸ Translate by line takes two points** instead of a line (#67).
- **Box selection in more sketch tools**: drag a box on empty space in Mirror, the patterns, Transform and Copy to
  add what it takes to the selection ([#66](https://github.com/richiewillmott/FreeShape/issues/66)).
- **Sketch patterns**: pick as many curves as you like, lines included, then click empty space or press Enter; a dashed
  preview of the copies follows the mouse as you place the centre or direction, which snaps to the sketch. Linear
  patterns take their direction from a line or two points, and can have a second direction
  ([#65](https://github.com/richiewillmott/FreeShape/issues/65)).

## 2.7.0

More sketch snap points; plugins that run alongside the app; script projects that keep their links; fixes for
the 3D view on KDE and SVG icons with the Microsoft Store Python.

- **More sketch snap points**: where two lines or curves cross, the top, bottom and sides of a circle or arc, the
  middle of an arc, and the centre of a rectangle. A point snapped there stays there when the sketch changes
  (it's constrained, not just placed), and splitting an arc keeps a point snapped to its middle where it was.
  Files using an arc-middle snap lose that one constraint if opened in 2.6 or earlier (#60).
- **SVG icons when running from source with the Microsoft Store Python**: your own .svg icons and the checkbox
  tick now show. Qt's SVG support quietly failed to load there.
- **Plugins can run alongside the app** (plugin API version 2). `api.on_ready` and `api.on_shutdown` let a plugin
  start and stop a server or listener at the right time, including on **Reload**. `api.host` gives it the open
  documents: list them, find the active one, switch tabs, open a file, or start a new Part Studio or assembly.
  `host.open(path, allow=...)` can keep it to a folder: linked files it refuses aren't read. This is for bridges such as [FreeShapeBridge](https://github.com/pardeike/FreeShapeBridge) (#62). See PLUGINS.md.
- **Saving a script's project keeps its links**: the assemblies and drawings it writes now point at its Part
  Studio files by relative path, so they stay connected after the folder is moved (#63).
- **3D view no longer turns dark grey on Linux** desktops that use subpixel font smoothing (KDE Plasma, e.g.
  Bazzite, by default). Qt's text drawing left a blending setting on that tinted the background with the text
  colour. Recent-file thumbnails made there had the same dark background.

## 2.6.0

Selecting in the feature and parts lists works as in Onshape; Check interference for parts; Fill and Constrained
surface; renaming a variable anywhere follows it everywhere.

- **Check interference** in a Part Studio: select two or more parts, right-click ▸ *Check interference*, and
  where they overlap is shown in red with each pair's overlap volume listed (the assembly's check, for parts).
- **Fill** (in a new surface ▾ with Offset surface and Constrained surface, grouped as in Onshape): a surface patch over a closed loop of edges and sketch curves, just meeting or tangent to the surfaces
  around it, through any points you pick; *Add* sews it into the surface it closes.
- **Constrained surface**: a smooth surface fitted through points, or through every vertex of a part (a point
  cloud or scan imported as STEP / BREP), within a tolerance.
- **Renaming a variable** in its own dialog, or its name in the feature list, now renames it everywhere it's used
  (features, sketch dimensions, configurations), as the Variables table does, in one undo step. It used to break
  every use with "Unknown variable".
- **The feature list and the view work together like Onshape**: a feature clicked in the list shows what it
  made in the selection colour, exactly as picked geometry (it was a separate tint); picking a face or edge marks
  the feature that made it in the list (a fillet's face or edge marks the Fillet; a plane marks Top, Front, Right or its Plane feature); and a click on empty space or
  `Esc` deselects features in the list as well (it didn't when nothing was picked in the view).
- **Chamfer: Tangent propagation**, as in Onshape (on for new chamfers): the bevel carries on along smooth
  chains, or says it can't; untick it to bevel just the picked edges at any size. Before, a chamfer quietly
  switched from the whole chain to just the picked edge once it got bigger than the round it ran into.
  Chamfers in older files keep working as they did.
- **Fillet radius arrow and over-the-limit preview**, like Onshape: drag the arrow on the round (at the first edge, pointing
  into the corner) to set the radius — in for bigger (its size shows beside it); when the radius is too big to make, where the round would run is drawn in
  purple and its edges in red, as well as the message.
- **Fillets into a rounded corner**: an edge that runs into a corner an earlier fillet rounded can now take a
  radius as big as that fillet's or bigger — it used to stop at just under it ("the largest that works here is
  about 1.9 mm"). OpenCascade can't add such a fillet on its own, so when the earlier fillet is the last change to
  that part the two are rounded together and the corner blends, as Onshape's edge overflow does; Fillet 1 and
  Fillet 2 stay separate features.
- **Take one pick out of a selection box**: each edge, face or part listed in a feature dialog has its own × at the
  end of its row (red under the mouse), as in Onshape; `Delete` removes the highlighted one. (It took a hidden
  double-click before.) Clicking a picked edge or face again in the view still drops it too.
- Feature dialogs' **✓ and ✕** are drawn icons now — a clean tick and cross with round ends, in the theme's green and red,
  with a soft round highlight under the mouse — instead of font characters that looked different on every screen.
- Fixed: the feature being edited is shaded in the feature list again (the list's style sheet hid its colour).
- **Variable suggestions without the #**: type `w` in a value box and `#wall`, `#width` … are offered; picking one
  puts in the `#`. A letter straight after a number (`25 m`) is a unit, so it isn't offered variables.

- Clicks in the **feature list and the parts list add to the selection**, as in Onshape: click Part 1 then
  Part 2 and both are picked (for a Boolean, say) instead of the second replacing the first; click one again to
  drop it. The parts list and the 3D view now pick the same parts both ways, and Esc clears the lists too.
  ([#52](https://github.com/richiewillmott/FreeShape/issues/52))

## 2.5.0

Variables made on the fly, a Variables table, copy and paste for features, Transform with Onshape's types, mate
connectors in Part Studios, Curve and Point patterns, and the view facing a sketch when you edit it.

- **Create a variable as you type it**: type an unknown `#name` in a feature's value box — `#depth` in an Extrude's
  depth, say — and **Create #depth = 25 mm** appears (with what the box had); click it or press Enter and a Variable
  is added just before that feature (even one far up the list), and the box uses it. Lengths, angles and counts
  make the right kind of variable. Sketch dimension boxes offer it too (the variable goes before the sketch).
- **Type `#` for a list of the variables** you can use, with their values — in feature boxes, Variable values and
  sketch dimension boxes, part-way through an expression too.
- **Variables table** (Variable ▾ → *Variables table*): every variable with its value, kind and what uses it; change
  values and names in place — a rename follows the variable into every feature, sketch dimension and
  configuration.
- **Copy and paste features** (`Ctrl+C` / `Ctrl+V`, or right-click → *Copy* / *Paste after this*), within a Part
  Studio or between Part Studios and FreeShape windows; pasted features that used each other stay linked.
- **Orient normal to sketch on edit** now faces the sketch when you open an existing one to edit, as in Onshape (it
  only did for new sketches), and switching the option off while sketching goes back to the view you had.
- **Transform** has Onshape's types: Translate by line (by the line's own length), by distance, by XYZ, Transform by
  mate connectors, Rotate, Copy in place and Scale — plus Translate from point to point. Files from before open as
  "by XYZ" with their turn kept.
- **Mate connectors in Part Studios** (Transform ▾ → *Mate connector*): a frame on a face, edge or vertex. Each
  face offers its points — its middle, corners, edge middles and round-edge centres; a round face its axis at the
  middle or either end — shown as crosses: press **Shift** (or click a cross) to move to the next without picking
  the face again. Flip, turn about Z and move along X / Y / Z; drawn as small triads; used by Transform.
- **Curve pattern** — copies of parts, features or faces along a path (sketch curves or edges), spread along it or a
  set distance apart, turning with it or keeping their orientation. **Point pattern** — a copy at each picked
  vertex or sketch point, measured from a reference point (or from the middle of what's copied).
- **Normal** sketch constraint: a line at right angles to a circle, arc or ellipse where they meet. Pick a line and
  a curve with **Perpendicular** (`Shift+L`) and it makes one.
- **Up to vertex at both ends**, the Onshape way: first end up to a vertex, second end up to the same vertex stopping
  short by X makes a part X thick whose end is at the vertex (a second end's vertex on the first end's side now
  works instead of failing).
- The separate **Hexagon** tool is gone from the toolbar: Inscribed polygon does the same (6 sides to start, snapping
  level), and `Shift+X` now starts it.
- An Extrude's **second end position** (Blind) has its own arrow to drag, pointing the other way to the first,
  as in Onshape; it sets the Second depth.
- Fixed: unticking *Second end position* left the second end's picked vertex (or face) highlighted in the view.
- Fixed: a part in a feature's merge scope (Extrude → Add on a STEP import, say) was highlighted all over while
  you worked, hiding the preview. It lights up only while you're picking in the Merge scope box, as in Onshape.
- Fixed: a message shown while FreeShape starts (a file that needs a rebuild, a recovered autosave, an error)
  could hide behind the splash screen, which stays on top, leaving nothing you could click. The splash now
  closes the moment any message or dialog opens.
- Fixed: opening a sketch straight after a tab opened could snap the view back to isometric (the tab's delayed
  first view cancelled the turn to face the sketch).
- Fixed: suppressing or deleting a feature that makes parts no longer renumbers the parts made after it, so a
  fillet, chamfer, name or colour on a later part stays on that part (it could move to another body without an
  error). Part ids now count per feature. **Files are saved in a new format (2)**: files from earlier versions open
  and convert by themselves, and assemblies, drawings, derived parts, saved versions and exported scripts that use
  the old ids still find their parts. Files saved by 2.5.0 shouldn't be edited in older FreeShape versions.
- Fixed: when the edge or face a feature uses disappears upstream (its pocket suppressed or deleted, or the feature
  moved above it), the feature now says *Missing edge reference* instead of quietly rounding some other edge — an
  inside corner is never taken for an outside one, nor a pocket's floor for the top face. Edges and faces picked
  from this version on remember where they sit in the part; ordinary dimension changes still follow them.
- Sketch solver: constraints that repeat what others already say (a parallel added to a 3-point rectangle, an
  equal on a rectangle's opposite sides) no longer freeze the sketch — it solves and drags as it should. A circle
  can no longer be solved to a negative radius or shrunk to nothing and silently drop out of the profile: a radius
  of −4, or a tangency only a vanishing circle could meet, is shown as a constraint that can't be met. Big
  changes to a sketch with parallel and perpendicular lines now solve where they used to give up (and could leave
  points far off the screen). A constraint that can't be met (shown red) no longer freezes the rest of the sketch:
  you can still drag other geometry and add or change dimensions, as long as the change doesn't break something
  else — and the red constraint's own geometry stays put.
- Fixed: drawing DXFs give the right dimension values on views with their own scale (detail views, or a view
  given a scale in its properties) — a 2:1 view's 60 mm read 120 — and *full size* DXFs now draw those views at
  true size too.
- Fixed: a sheet metal part moved or turned with Transform keeps working as sheet metal — flanges, hems and the
  flat pattern follow it (a flange used to be built where the part had been). A copy made with Transform is sheet
  metal too; a scaled one becomes a plain part.
- Fixed: `P` (View ▸ Show default planes) and the planes' eyes in the feature list were two separate switches —
  P hid the planes but the list still showed them as shown, and while one had them off the other did nothing.
  They're one switch now: P hides (or shows) all three, the eyes show it, and an eye works after P. Hidden
  planes are saved with the Part Studio, as hidden sketches are.
- Fixed: saving no longer empties the file if something goes wrong part-way (the file is written alongside and
  swapped in); a feature that fails no longer leaves half its result in the model; a variable value that a sketch
  can't satisfy is reported on the sketch; `1e999` and other infinite values are refused; expressions work in every
  number box (second-direction counts, second radius and distance, draft angles, helix and scale); a circular
  pattern with count 0 explains itself; and names can no longer break out of comments in an exported script.
- For contributors: a `.gitattributes` keeps text files at LF line endings, so Git on Windows stops warning
  "LF will be replaced by CRLF" for every saved file.

## 2.4.0

A much fuller sketcher, Onshape's selection tools and keys, an S menu of your own tools, direction arrows that work
like Onshape's, resizable planes, and Export as Python script.

**Sketch**
- **Polygons with any number of sides**, inscribed (corners on a circle) or circumscribed (sides touching a circle,
  so you size it across flats — handy for nut pockets). They share a Polygon button with the hexagon, which used to
  sit under Rectangle.
- **Midpoint line**, **aligned 3-point rectangle** (at any angle), **tangent arc**, **elliptical arc**, **conic**
  (with rho; double-click to change it) and **control-point (Bézier-style) spline**.
- **Sketch chamfer**, **split** (cut a line or arc in two) and **extend** (lengthen a line or arc to the next curve).
- **Transform and Copy**: move and turn selected sketch geometry, or a copy of it.
- **Intersect** (under Use ▾): bring in where part faces cross the sketch plane.
- **Insert DXF** (in its own units, polylines and blocks included, ends joined into areas) and **Insert image** (a
  picture to trace over, sized by dimensioning its corners).
- The toolbar groups related tools under ▾ like other CAD programs (Line, Rectangle, Polygon, Arc, Spline,
  Fillet / Chamfer, Offset / Slot, Transform / Copy, Use / Intersect, Trim / Split / Extend, Insert), and its
  **Extrude ▾** button (Revolve, Sweep) finishes the sketch and starts the feature with its areas picked.

**Selecting**
- **Planes come last when picking**, as in Onshape: a face, sketch or edge under the mouse wins over a plane running
  through it, so a part centred on the origin no longer gives you Front or Right. Sketch lines and points hidden
  behind a face can't be picked through it either.
- **Select other and Tab**: Tab steps through everything under the mouse (hidden faces too, drawn through the
  model) and a click selects the one shown; `` ` `` or right-click → *Select other…* lists it all.
- **Right-click selection tools**: tangent-connected faces / edges, adjacent faces, edge loop, edges of a face,
  faces or edges of the same size (every hole of one size, say).

**Keys and menus**
- **The S menu**: press S over the model for a grid of your own favourite tools at the mouse — a separate menu for
  sketches, Part Studios, assemblies and drawings, each chosen and ordered with *Customize…* from every tool on that
  toolbar (plugins too). In a sketch, Esc picks Select (S used to).
- **Many more of Onshape's keys**: P planes, Shift+P construction, Shift+H sketches, Y / Shift+Y hide / show parts,
  Shift+I isolate, Shift+X section, Shift+V named views, Shift+R high quality, Z zoom out, W zoom window,
  Shift / Ctrl+arrow 90° / 5°, Shift+N rename, Shift+Enter accept and start another, ? for the list. In sketches:
  M trim, X extend, B parallel, Shift+L / O / M / Q / J / A / F / S for perpendicular, concentric, midpoint,
  symmetric, fix, tangent arc, fillet and point. **The hexagon moved from X to Shift+X.**
- **Double-click the middle mouse button** to zoom to fit.
- The **keyboard shortcuts window** (Document menu, or ?) is a table you can search: type *trim* or *Shift+X*.

**Features and planes**
- **Direction, Onshape style**: Up to next / face / part / vertex turn the Extrude (or Revolve) towards their target
  by themselves, for the second end as well. **Click the arrow** in the view to flip the direction (Revolve now has
  an arrow too). In the dialogs, *Opposite direction* tick boxes are now a clear **arrow button**.
- **Separate** on Extrude, Revolve and Sweep (off by default, with New): areas that touch in the sketch become
  one part each instead of one fused part — a square cut into four by a cross gives four bars (as SALOME does);
  *Colour each part differently* gives each its own colour.
- **Resize a plane** by dragging the dots at its corners (select it first; with several planes selected, each shows
  its dots). Kept in the file, undoable; right-click → *Reset plane size*.

**Scripts**
- **Export as Python script / Run Python script** (Document menu): a project — the Part Studios, assemblies and
  drawings linked to the tab you're on — as one script in three parts (CAD model, assembly, drawing) that builds it
  again, with your typed variables first as plain Python values. Run it in FreeShape to open it as tabs, or with
  Python to save the files. Each face, edge, corner or sketch area a feature uses is labelled in plain English
  (`# edge of Arm — circle Ø8 round (6, 66, 0)`).

**Fixed**
- With PySide6 6.11, submenus (the view cube's render and edge options, Open recent, Plugins …) could come up empty.
- A resized plane picked in a feature dialog was outlined at its default size; your own planes were outlined bigger
  than they're drawn.
- The Windows exe's Properties showed version 2.1.0; it now follows the app's version.
- Tests no longer leave autosaved "Part Studio 1" documents in your FreeShape folder (they were offered for recovery
  the next time FreeShape started).

## 2.3.1

Fixes for fillets after threads and for the Extrude dialog, and clearer undo / redo icons.

- **Fillets and chamfers that failed at any size** on some models now work. A modelled thread (or another earlier
  feature) could leave a solid that OpenCascade's checker flags as invalid, and every later fillet or chamfer on
  that part then failed with "too large", however small. The solid is now repaired first and the picked edges found
  again on it. When no size really works, the message now says so instead of "too large".
- Clearer **undo / redo** icons: hooked arrows, as in most apps.
- **Extrude / Revolve / Sweep, Surface and Thin:** switching from Solid now lists the area's **edges one by one**
  instead of a single "Outline of sketch region", so you can remove some. For example, take one edge off a square
  to get a C-shaped surface or wall. Switching back to Solid gives the area again if all its edges are still there.
- Fixed: with Surface or Thin chosen and nothing selected yet, clicking a face by mistake quietly made a **solid**,
  while the dialog still showed Surface with an empty list. The box for the chosen type is now always the active
  one, and Surface / Thin only take edges and sketch curves. The automatic choice of type now only happens for
  edges or faces you selected *before* starting the feature.
- A new **Extrude / Revolve / Sweep** now picks **New** when it touches no part, and **Add** when it does, with the
  parts it touches filled in as the merge scope, as Onshape does. It follows as you change the selection or depth,
  until you choose an option or a merge scope yourself. Before, it always chose Add whenever the model had a part.

## 2.3.0

Sub-assemblies, inch units, an Onshape-style toolbar, one Variable feature with units and text, STL resolution,
your own icons, five new plugins, and fixes for chamfers next to fillets and for small screens.

### Units: inches and more
- Each Part Studio and Assembly has its own **length unit** — millimetre, centimetre, metre, **inch** or foot —
  chosen from **Units ▾** at the bottom right (which also sets the default for new documents). Feature boxes, sketch
  dimensions and the values you type as you draw, the move triad, measurements, mass properties, variables measured
  from the model and the scale bar all use it, and a bare number you type is in it. `25 mm` or `1 in` always work.
- The model itself is still worked out in millimetres, so changing the unit never changes the part: a 25.4 mm
  block shows as 1 in. Expressions keep the unit they were typed in (`#w + 1` typed in inches is saved as
  `#w + (1 in)`), so changing the unit later doesn't change what they mean. Drawings stay in millimetres for now.

### Toolbars organised like Onshape's
- **Sketch comes first**, with its name beside a new icon, then the features in Onshape's order and groups: make
  (Extrude, Revolve, Sweep, Loft, Thicken ▾), change (Fillet, Chamfer, Draft, Rib, Shell, Hole ▾), copy (Pattern ▾,
  Mirror), parts (Boolean, Split, Transform, Delete part, Compound ▾, direct edits ▾), Plane ▾, Sheet metal ▾,
  then variables, configurations and the rest. Related tools share a button with a **▾** menu (the button runs the
  first one), so the toolbar is about 400 pixels shorter.
- The sketch toolbar groups variants the same way — rectangle / centre rectangle / hexagon, circle / ellipse, the
  two arcs, the two patterns — and the shared button shows and repeats the one used last.
- The feature list starts with a **Default geometry** group (origin, Top, Front, Right) that folds away.
- Hovering the origin or a default plane in the feature list highlights it in the 3D view, as in Onshape.

### Sub-assemblies
- **Insert an assembly into an assembly.** Open assemblies are listed in the Insert panel (*as a sub-assembly*),
  and *From file…* takes a `.fasm`. The sub-assembly comes in laid out as it is in its own tab and moves as **one
  rigid group**: drag, move or turn any of its parts and the rest follow, fix or unfix it as a whole, and it counts
  as one body for degrees of freedom. **Mate to any of its parts** like any other instance.
- **It stays linked:** add, remove or move parts in the sub-assembly's own tab (or file) and the assembly using it
  follows. The parts are saved in the file too, so it still opens if the sub-assembly's file is missing.
- Sub-assemblies can contain sub-assemblies; an assembly can't contain itself (directly or further down).
  Deleting any of a sub-assembly's parts removes the whole sub-assembly (Ctrl+Z brings it back). The parts list,
  drawings and export list every part.

### Text variables (issue #31 follow-up)
- **Any expression** variables can hold **text**: `"Rev B"`, or built from pieces with `+`, like
  `"PN-" + #part + "-" + #size` (numbers are written out). The feature list shows `#rev = "Rev B"`.
- **Sketch text from variables:** tick *From variables* in the sketch Text dialog and type an expression such as
  `#rev` or `"PN-" + #part`; the letters change whenever the variable (or the configuration) does.
- A text variable in a number box is a clear error ("#rev is text, not a number").

### STL resolution
- Exporting STL asks for the resolution: **Coarse**, **Medium** (as before), **Fine**, or **Custom** with your own
  deviation (mm) and angle (°). The choice is remembered. Each export makes a fresh mesh, so a fine export no longer
  sticks to the part for later coarse ones.

### Your own icons (issue #30)
- **View ▸ Icons**: put an `.svg` or `.png` named like a tool (`extrude.svg`, `fillet.png`, `plugin_gridfinity.svg`
  …) in your icons folder and it replaces the built-in icon, on the toolbars and in the feature list. *Save the
  built-in icons there* writes every built-in icon as a PNG with the right name, to start from; *Reload icons*
  applies changes without restarting. Delete a file to get the built-in icon back.

### New example plugins
Document ▸ Plugins ▸ Manage plugins… ▸ **Add the examples** installs them.
- **Gridfinity bin / baseplate** — bins for the Gridfinity storage system: grid size, height units, dividers, a
  stacking lip that takes the foot of the bin above, magnet holes; or a baseplate.
- **Timing pulley** — GT2 2 mm / 3 mm and HTD 3M / 5M from the number of teeth (a GT2 20-tooth comes out at the
  standard 12.22 mm outside diameter), with flanges, hub, bore, M3 grub screw hole and a print clearance.
- **Lighten** — triangle (isogrid), hexagon or circle pockets in flat faces, through or to a depth, with set rib
  width and a solid border round the edges and holes; corners rounded.
- **Laser-cut box** — six finger-jointed panels from the size and sheet thickness (outside or inside sizes, with
  or without a lid), assembled or laid flat, with a **kerf** setting so cut parts come out the drawn size and the
  joints are snug; **Export flat panels as DXF…** writes them for the laser cutter.
- **Batch export parts…** — every part, or the selected ones, to its own STL and / or STEP file named after it.

### Fixes
- **Chamfer after a fillet** — chamfering a straight side edge that runs up into filleted (rounded) edges failed
  with "Chamfer too large" even for small sizes, because OpenCascade's chamfer can't finish at the rounded corner.
  Such edges are now bevelled by cutting along them, carried on through the rounded corner, as Onshape does.
- **Window wider than the screen** — on a 1920-pixel (or smaller) screen the Part Studio toolbar made the window
  wider than the screen, cutting off the view cube until it was un-maximised and maximised again. The toolbars now
  scroll sideways when they don't fit (mouse wheel over them, or the ‹ › at their ends), and FreeShape opens at a
  size that fits the screen.

### Variables and units (issue #31)
- **One Variable feature.** *Measure value* and *Variable* are now a single **Variable** feature (one toolbar
  button and the (x) button): its *Type* is **Length**, **Angle**, **Number**, **Any expression**, or one of the
  measured types (distance, angle, area, volume, …). A Length or Angle has a **unit** (mm, cm, m, in, ft / deg, rad)
  for bare numbers, so `1` in *m* is stored as 1000 mm and shown as `#v = 1 m`; a value with its own unit
  (`2 in`) is converted. New variables get a free name (v, v2, v3 …). Files with the old Variable or Measure value
  features open and work as before.
- **Units are checked.** Each variable remembers its kind (length, angle, number, area, volume), and every
  feature box checks what you give it: an angle as an extrude depth (`#a`, `90 deg`), a length as a draft angle, a
  measured area as a length, or adding a length to an angle is now an error that says so ("Depth '#a': that's an
  angle — this needs a length") instead of being used as a silent wrong number. Bare numbers, `sqrt(#area)`,
  `sin(30 deg) * #w` and old variables without a type work as before.
- **No more silent reverts.** A number box that can't be used (wrong unit, an undefined `#name`, text it can't
  read, below the minimum) keeps what you typed, shows why in red under the dialog, and ✓ waits until it's fixed —
  before, it quietly went back to the previous value (often 0).

## 2.2.0

Whole features from Onshape's Part Studio menu, measured variables, smarter selection, and Onshape's view options.

### New features
- **Thicken** — surfaces or faces into solids: one side, the other side, both sides equally, or two
  thicknesses; New / Add / Remove / Intersect with a merge scope. Faces of one part are thickened as walls that
  join, and outside corners between neighbouring flat faces are filled.
- **Enclose** — a solid from the space that surfaces, faces and planes close off (they may cross each other).
  The surfaces are used up unless *Keep the surfaces* is ticked.
- **Rib** — a wall from straight sketch lines, grown out until it meets the part (parallel to the sketch plane or
  along its normal, either way) and joined to it.
- **Helix** — around a world axis, a sketch line or edge, a circle edge or a cylinder; turns and pitch, height and
  turns, or height and pitch; start angle; left- or right-handed. The helix is a curve part: sweep a profile
  along it for a spring. (Curve-only parts are drawn and picked in the 3D view, count for zoom to fit, are left
  out of STL export and are never merged into by Add.)
- **Delete part** and **Bounding box** (a box part around chosen parts or all of them, with clearance).
- **Compound** (from SALOME — Onshape has nothing like it) — several solids as **one part whose solids share the
  faces where they touch** (*Glue faces*): two cubes side by side become 12 vertices, 20 edges, 11 wires, 11 faces,
  2 shells and 2 solids, instead of 16 / 24 / 12 / 12 / 2 / 2 — the solids stay separate but are joined
  conformally, for meshing / FEA. Faces that only partly touch are split so the touching patch is shared; an
  optional tolerance glues faces that are nearly touching; untick *Glue faces* to just gather the solids. A
  compound stays one part through later features (Add doesn't fuse new material into it; Remove / Intersect keep
  it glued). **Right-click a part ▸ Shape info…** lists its vertices, edges, wires, faces, shells and solids, like
  SALOME's *What is*. Export as **BREP** to keep the shared faces — FreeShape's STEP export doesn't keep them yet (each solid
  gets its own faces), though the STEP format can hold them.
- **Explode** (as SALOME's) — a part split into its **solids** (a compound back into separate parts), or into its
  **faces** (surface parts) or **edges** (curve parts); *Keep the original part* leaves it in place. Right-click a
  compound ▸ **Explode into solids** opens it ready filled in.
- **Measure value** — a `#variable` measured from the model and re-measured on every rebuild: distance (minimum,
  maximum or centre to centre; total or X / Y / Z), angle, diameter, radius, length / perimeter, area, volume,
  count, vertex coordinate, centre of mass, bounding-box size; optional rounding to a multiple. The feature list
  shows the current value (`#d = 23.749 mm`). Its options follow the *Measure value* FeatureScript for Onshape
  (Konstantin Sh / CADSharp): **Infinite propagation** distance (lines, circles and faces extended), **Ray distance**
  (closest hit, n-th hit counted from either end, box intersection, origin offset), **Flip angle** and the angle
  between curved edges, **Count** of the faces / edges matching the one picked (all the holes the same size),
  coordinates **Local** to a plane's frame or **Along a direction**, bounding box in a plane's frame, **Inertia**
  (moment about a frame axis, with density) and **Hide preview** — the measured line is drawn while editing.
  FreeShape has no mate connectors in a Part Studio, so a plane or an axis stands in for one. Round to, Count and
  Ray offset take `#variables` too. (Measure value features saved before this keep counting the picked items.)
- **Measure bar → variable**, as in Onshape: the measure panel in the bottom-right corner is now a compact bar with
  the main measurement (`Min dist: 107.521 mm`) and an **(x)** button that adds a Measure value feature for exactly
  that measurement, with the picks filled in: two vertices / edges → minimum distance, a face or a **surface body →
  area**, a solid → volume, an edge or sketch curve → length (a round one → diameter). The variable is always the
  value shown. Click the value for every measurement (offsets, angle, centre to centre …).
- **Vertices are selectable by default** (as in Onshape), and **sketch points** — line ends, circle centres, sketch
  points — can be picked in the 3D view. Measure value takes sketch points and single sketch curves, and they follow
  edits of the sketch; sketch points also work wherever a feature asks for a vertex (planes, *Up to vertex*).

### View options (the view cube menu, as in Onshape)
- The menu under the view cube now has Onshape's options, and **View ▸ Display** has the same display settings:
  - **Isometric / Dimetric / Trimetric** views.
  - **Previous view** (Alt+Left) goes back through the last changes of view — turning, panning, zooming, standard
    views — within the document.
  - **Zoom to window** (Shift+Z): drag a box around the area to fill the view with (Esc cancels).
  - **Named views…**: save the current view under a name and go back to it; saved in the file.
  - **Perspective view**, as well as the parallel view; picking, sketching and measuring work in both.
  - **Orient normal to sketch on edit** — untick it to keep the view when a sketch is opened.
  - Render mode: **Shaded with edges**, **Shaded without edges**, **Unshaded** (a line drawing) or **Translucent**.
  - **Hidden edges removed / visible** (dashed, through the model).
  - **Tangent edges visible / hidden / as phantom lines** (e.g. the edges of a fillet).
  - **View in high quality** (finer meshes) and **Highlight boundary edges** (the open edges of surfaces).
  - **Graphics preferences…** has them all in one window, plus the translucent opacity and shiny surfaces.
  - **Section view…**.
  The display settings are remembered between sessions.

### Selection and options
- **Smarter selection** for Extrude, Revolve and Sweep: edges or sketch lines picked before opening the feature
  make a **Surface** from exactly those edges (a click in the dialog still takes the whole chain). Switching from
  **Solid to Thin or Surface** keeps the selection — faces and regions become their outlines in the curves box —
  and switching back to Solid gives the faces back.
- **Solid / Surface / Thin** is a row of buttons, like New / Add / Remove / Intersect.
- **Surfaces: New / Add** — *Add* sews the new surface into the surface bodies it meets. (Surfaces made with
  2.1 stay New.)
- **Non-conformal surfaces** (Onshape fails on these) — sketch curves or edges that **branch or cross** make a
  surface each way instead of an error: a + of four lines gives **four surfaces**, two lines that cross are split
  where they cross (four surfaces), a T gives three. One click on a curve of a + or T takes all of it. Where three
  or more sheets meet along an edge they stay separate surface bodies (a sheet can't be non-manifold); runs
  between junctions are one sheet each, and *Add* still sews onto a matching arm. Works for Extrude, Revolve,
  Sweep and Loft surfaces; with **Thin**, the walls of a + or T are fused into one solid. (Before, the pick
  stopped at the junction and only one arm was built.)
- **Symmetric second end** for Extrude — the other side is the first end mirrored over the sketch plane, whatever
  its type (up to a vertex, with a draft …). Revolve's *Up to* ends get *Symmetric* too.
- FEATURE_PARITY.md lists the new features and options (93% of the listed Onshape options).

### Fixes
- **View ▸ Front … Isometric and Shift+1 … Shift+7** turn the view again (they did nothing), as do the
  *Views* entries of the right-click menu.
- The measure bar now widens for a longer value: picking a second vertex after a first no longer cuts
  the `Min dist` number off.
- The selection-count badge no longer sits on top of the measure bar's **(x)** button.

## 2.1.0

Feature options brought up to Onshape's, built once and shared between features (issue #27), a hexagon sketch
tool, and big speed-ups for large models — especially ones with imported STEP files.

### Feature options, built once and shared (issue #27)
- Options that several features have are now written **once** and used by every feature that has them, so they
  look and behave the same everywhere. **FEATURE_PARITY.md** lists every feature's options against Onshape —
  done, partial or still to do — with a parity percentage (95% overall), and the shared tools each is built on.
  It is generated from `freeshape/parity.py` (`python -m freeshape.parity`); a test keeps it current.
- **Creation type — Solid / Surface / Thin** for Extrude, Revolve, Sweep and Loft. *Surface* makes open
  surfaces from sketch curves, part edges or region outlines (e.g. extrude an L-shaped curve into a sheet, or a
  rectangle's outline into an open tube). *Thin* thickens curves or outlines into a wall — both sides equally,
  one side, or two different thicknesses — and the wall then joins the model like any solid.
- **Extrude**
  - **Draft** (taper) — + narrows, − widens. A Symmetric extrude with draft now narrows both ways (before, it
    narrowed one way and widened the other).
  - **Second end** with its own end type — Blind, Through all or any Up to — and its own **draft angle**.
  - **Up to** ends now work for surfaces too (Extrude and Revolve).
- **Revolve** — **Two directions**, a different angle each way.
- **Sweep** — **Profile control**: normal to the path (as before), keep the profile's orientation, lock it to a
  direction, lock it to faces the path runs on, or follow a guide curve.
- **Loft** — Surface and Thin; **sketch curves** as profiles; **loft along a path**.
- **Chamfer** — **Two distances**, or **Distance and angle**, with *Flip sides*.
- **Fillet** — **Variable radius**, changing from one radius to another along the edge.
- **Hole** — **Up to next** (just through the material it starts in), **Up to face / plane** and **Up to vertex**,
  each with *Stop short by*. Counterbores, countersinks and drill points work with them as usual.
- **Linear pattern** — a **second direction**, for a grid.
- **Patterns and Mirror**
  - **Faces**: pick all the faces of a boss, rib or pocket and only that is repeated or mirrored — useful on
    imported parts with no feature history. (It works out the boss / pocket by healing the faces away, the same
    way Delete face does.)
  - Copies of parts can now **Remove** from or **Intersect** with other parts, as well as New / Add.
- **Merge scope** — for Add / Remove / Intersect, choose which parts it acts on (none chosen: all of them), in
  Extrude, Revolve, Sweep, Loft, the patterns and Mirror.
- Already there, now recorded: fillets, chamfers and drafts follow smooth (tangent) chains of edges and faces;
  Boolean *Intersect* is Onshape's *Subtract complement*.
- Not yet (listed in FEATURE_PARITY.md): conic fillets, loft guide curves and start / end tangency, parting-line
  draft; sweep takes one guide curve.

### Sketching
- **Hexagon** tool (`X`, next to the rectangles): click the centre, then a corner. It is a true regular hexagon —
  corners on a construction circle, all sides equal — so it stays regular when resized. It snaps flat-top or
  point-top (and is locked that way) when drawn close to either. While drawing, the size across flats shows by
  the cursor, and the size box that pops up afterwards takes the size **across flats** (13 for an M8 nut).
  Click-and-drag works too.
- The size box that pops up after drawing now also works for dimensions that measure from a point (it ignored
  them before).
- **Smoother sketching on detailed parts**: moving the mouse only redraws the view when what's under it changes;
  finding what's under the mouse and drawing the sketch are many times faster; and editing a sketch no longer
  re-measures every face of the part it sits on.

### Speed, especially with big models
- **Imported STEP files are kept as exact geometry** in the `.fshape` (OpenCascade's BREP, with the part names
  and colours) instead of the STEP text. Opening the file no longer translates the STEP again: a 638-part model
  loads in 0.4 s instead of 14.5 s, and its file went from 65 MB to 12.5 MB (the STEP was also stored twice,
  once for version history). Files from 2.0 and earlier still open, and convert themselves when next saved —
  versions in their history that hold the same STEP are converted too.
- **Read STEP files are cached** on your computer with their 3D view, so a big model opens quickly the second
  time, even after restarting (`%LOCALAPPDATA%\FreeShape\step_cache` on Windows, `~/.cache/FreeShape/step_cache`
  elsewhere; oldest entries go past 3 GB; safe to delete).
- **The 3D view of a big import is built in the background** with the STEP reader, so the window no longer
  freezes afterwards; turning parts into triangles is about twice as fast, and repeated parts (screws in an
  assembly STEP) are meshed once.
- **Derived parts** use the copy saved in the file while the source Part Studio file hasn't changed since,
  instead of loading and rebuilding the whole source each time the file opens (13.6 s → 0.01 s on a part derived
  from a large STEP). Edit the source, or have it open in a tab, and the part follows it again.
- **Modelled threads** build several times faster: identical threads (four M4 holes) are made once, cut into the
  part in one go, and booleans use all CPU cores (a bracket with four threaded holes: 5.8 s → 1.4 s to open).
- **Undo** no longer copies big imported files into every step — each step could hold tens of MB, up to 200 of
  them.
- The rebuild cache no longer re-reads large embedded files on every change.

### Other
- The **progress bar** moves feature by feature while a model rebuilds, showing which feature it's on.
- The Windows exe's version details (Properties ▸ Details) showed 1.9.3; they now match the release.

### Compatibility
- Everything made in 2.0 opens and rebuilds the same in 2.1; new options default to the old behaviour.
- A Part Studio holding an imported STEP, **once saved in 2.1**, keeps the import as geometry — FreeShape 2.0
  can't rebuild that import. Keep a copy saved from 2.0 if you need to go back.

## 2.0.0

The biggest update yet: everyday modelling (splines, ellipses, text, "Up to" ends, feature patterns, sketching
from a part's edges), configurations and derived parts, assemblies (standard parts, exploded views, relations,
patterns), drawings (sections, details, parts lists, balloons), sheet metal (hems, jogs, tabs, convert, nesting
for cutting), version history, Python plugins, and new navigation. It was built and tested in stages — the
1.9.x previews below — which together make 2.0.0.

### Split, reworked (issue #20)
- **Split with any surface**: planes, any face — flat or **curved** (a cylinder, cone, sphere, torus or an extruded
  curve is extended so it cuts right through) — or **sketch curves** (lines, arcs, splines, pushed out both ways
  into a cutting surface).
- **As many splitting tools as you like** in one Split. Each has its own **Keep both sides**; untick it and an
  **arrow** shows which side stays — drag it across, or click **Flip**, to keep the other side. Two crossing
  planes through a cube give four pieces, or just the one quarter you choose.
- Splits made before 2.0 open unchanged (their plane becomes the first tool).
- Sweep can now follow sketch splines too.

### 1.9.5 — stage 5 preview: plugins and version history
- **Python plugins**: a plugin is a `.py` file in the plugins folder (Document ▸ Plugins ▸ Manage plugins…). It
  can add
  - **parametric features**, with the same dialog as built-in ones: numbers (expressions and `#variables`
    work), choices, tick boxes, selections (faces, edges, vertices, parts, planes, axes, sketch regions) and
    New / Add / Remove / Intersect. They preview live and rebuild with the model.
  - **commands**, run once from the jigsaw button on the toolbar or Document ▸ Plugins.

  A small geometry API (`freeshape.api`: boxes, cylinders, polygons, smooth outlines, extrude, revolve, union,
  subtract, fillet …) keeps plugins short. Documents keep a copy of what each plugin feature made, so they open
  — unchanged — on a computer without the plugin. **Run a Python script…** runs a script once against the open
  Part Studio. Two examples come with FreeShape: a **Spur gear** feature (real involute teeth from the module and
  number of teeth) and a **Part weights** command. See [PLUGINS.md](PLUGINS.md).
- **Version history** (clock button, or Document ▸ Version history, Ctrl+Alt+H):
  - **Create version…** keeps the model as it is now, with a name and a description; every save also keeps a
    version when something changed (the last 50 of those are kept). Versions are saved in the file.
  - Click a version to see **what changed since**, or Ctrl+click two to compare them, in plain words: features
    added and removed, renamed, moved, suppressed, each setting that changed ("Depth: 10 mm → 16 mm"), sketch
    edits ("Added a distance dimension (40 mm)", "Added 2 lines"), variables ("#wall: 3 → 4"), configurations,
    part names and colours — and each part's volume before and after.
  - **Show in 3D** shows the material added (green) and removed (red).
  - **Restore** goes back to a version (undoable; a version of how it was is kept first), and **Open in a new
    tab** opens an old version beside the current one.

### 1.9.4 — sketching on a part
- **Draw from the part's edges**, like Onshape: when you sketch on a face, its corners, edge midpoints, circle
  centres and edges are snap targets for every drawing tool (they light up as you get near). A point placed on
  a corner, midpoint or centre is fixed there; a point placed on an edge is held on it (a construction copy of
  the edge is added for it), so the sketch stays attached to the part.
- **Dimension from the part**: with the Dimension tool, click a corner of the face (or any part edge, as before)
  and then your sketch geometry.
- Drawing a horizontal or vertical line up to one of the face's edges ends it exactly on the edge, keeping it
  level / upright.
- The dashed diagonal that holds a centre rectangle's centre (and the edge copies made by snapping) only shows
  while you edit the sketch, not in the 3D view afterwards.

### 1.9.3 — stage 4 preview: configurations, derived parts, more sheet metal
- **Configurations**: the Configurations button opens a table — each row a configuration (say "M5 × 20",
  "M6 × 30") setting the studio's variables (values or expressions), plus optional columns that switch features
  off. Pick the configuration shown from the toolbar. Assemblies insert any configuration (each shows in the
  Insert panel), drawings can be of any configuration, and parts lists name it ("Spacer (Long)").
- **Derived parts**: the Derived feature brings parts from another Part Studio (all, or the ones you pick, in
  any configuration), kept linked: edit them there and they update here. A copy is saved with the document, so it
  still opens if the other studio isn't there.
- **Sheet metal**:
  - **Hem**: fold edges right back over the sheet (180°), with a tight radius (half the thickness unless you
    choose one).
  - **Jog**: from an edge the sheet steps up or down by an offset and carries on parallel (two opposite 90°
    bends).
  - **Tab**: more sheet in a panel's own plane, from a sketch region drawn on it and touching it; flanges can go
    on the tab's edges.
  - **Convert to sheet metal**: a flat plate of even thickness (imported, or extruded) becomes sheet metal —
    holes and all — so it can get flanges, be unfolded and be nested. Anything that isn't a plate is refused
    with a clear message.
  - All of them unfold exactly in the flat pattern (bend allowance from the K-factor) and export to DXF.

### 1.9.2 — stage 3 preview: assemblies
- **Standard parts library**, made on the spot from ISO size tables (no download, works offline), in the
  assembly's Insert panel: socket head cap screws (ISO 4762), countersunk screws (ISO 10642), hex head screws
  (ISO 4017), hex nuts (ISO 4032), washers (ISO 7089), dowel pins (ISO 8734), deep groove ball bearings (623 to
  6205) and heat-set inserts, M2 to M20, with sensible lengths per size and a quantity. Screws sit with the
  underside of the head on their origin and nuts / washers / bearings on theirs, so mates are quick. They show in
  the bill of materials by their proper names, and are saved in the assembly.
- **Exploded views**: the Explode button opens a panel: *Auto explode* moves every part out from the fixed one —
  screws come out towards their heads, and stacks (washer, then nut) come apart in order, each clear of the last —
  or add your own steps (select parts, a direction and a distance). A slider runs between assembled and
  exploded. Only the display moves; positions and mates don't change. *Drawing of this exploded view* makes a
  drawing of it, parts list and balloons included.
- **Relations** between mates: **Gear** (two revolute mates turn together by the ratio of their teeth, opposite
  ways or the same way for an internal gear), **Rack and pinion** (a revolute drives a slider: one turn moves
  2π × the pinion radius) and **Screw** (a cylindrical mate moves by its pitch per turn). They keep counting
  through any number of turns, take away a degree of freedom, and appear in the mates list (double-click to edit).
- **Instance patterns**: select parts and choose Linear pattern (along X, Y, Z or a mate's axis, count and
  spacing) or Circular pattern (round X, Y, Z or a revolute / cylindrical mate's axis, count and angle). The
  copies follow their originals when those move; double-click the pattern to change it; deleting a copy skips it,
  deleting an original removes its copies.

### Navigation and export (from the 2.0 list)
- **Binary STL**: exports are binary instead of text, about a fifth of the size for curved parts.
- **Wheel zoom** follows how far you scroll, at most one notch per wheel event, so high-resolution wheels and
  touchpads no longer zoom far too fast. **View > Zoom speed**: Slow, Normal, Fast.
- **View > Mouse style**: Onshape (the default, unchanged), Touchpad (two-finger scroll pans, pinch or
  Ctrl + scroll zooms, Alt-drag turns), and the FreeCAD-style CAD, Gesture, Blender, SolidWorks, OpenInventor,
  Revit and OpenSCAD. A click without moving still selects in every style. All bindings are one table in
  `freeshape/ui/navstyles.py`.
- **Ctrl+Shift+arrow** pans the view.
- **N** in the 3D view squares up to the flat face, plane or sketch under the mouse (or else the selected one)
  from the nearer side, turned so its edges run level and upright on screen; again for the other side. With
  nothing flat there it looks from the opposite side (Right
  becomes Left); over a curved face it does nothing. (Issue #13.)
- **Shift+E / Shift+W while sketching** finish the sketch and open Extrude / Revolve with its areas picked.
- **Open, Save as, Import and Export** dialogs start in the folder you used last.

### 1.9.1 — stage 2 preview: drawings and cutting
- **Section views**: click *Section view*, click two points across a view for the cutting line (it snaps level
  or upright; it can start just outside the view), then click beside it to place the section — you look from the
  side you place it on. The cut faces are hatched (alternating direction from one part to the next), the parent
  view gets the chain cutting line with thick ends, arrows and letters, and the view is titled *SECTION A-A*.
- **Detail views**: click the middle of an area, click again for the circle, then place the enlarged view (2×
  its parent). It shows everything the parent does inside the circle, hatching included, titled
  *DETAIL B (4:1)*. Deleting a view takes its sections and details with it.
- **Nest for cutting** (sheet metal toolbar, Document menu, or a sheet-metal part's right-click menu): set how
  many of each part, the stock sheet (presets or custom), gap, edge margin and kerf compensation, and see them
  laid out as you change things. Each part is turned to its tightest box; copies that interlock (triangles,
  L shapes) are paired 180° apart. Shows sheets, material use, part and sheet weight, optional cost and the
  offcut left, and exports every sheet in one DXF (layers SHEET, CUT, BEND, NOTES). Parts are filtered by
  thickness, since a sheet is one thickness.
- **Parts list and balloons** in drawings of an assembly (or of all the parts in a Part Studio): *Parts list*
  puts the bill of materials as a table on the title block (ITEM, PART, QTY); *Balloon* — click a part in a view,
  then where its number goes; *Auto balloon* numbers every part in a view, pointing at a spot you can actually
  see. Balloons stay attached to their part, and everything exports to DXF and PDF.
- Fixed: making a vertical sketch line horizontal (or the other way round) squashed it to a dot. The new
  constraint now replaces the old one and the line turns, keeping its length; H / V work on several lines at once.

### 1.9.0 — stage 1 preview: everyday modelling
- **Sketch splines**: click the points the curve passes through; double-click or Enter to finish, or click the
  first point again to close it into a loop. Its points are ordinary sketch points, so they can be dragged,
  dimensioned and constrained (fix, coincident, horizontal / vertical distance …).
- **Sketch ellipses**: click the centre, the end of the long axis, then the width. The long axis is a dashed
  construction line you can dimension or align; the Dimension tool on the ellipse sets half its width. Points can
  be put on an ellipse.
- **Sketch text**: click where it starts and type it; choose the font, size (mm), bold, italic and angle.
  Double-click text to edit it. Letters are real outlines, so they can be extruded, cut or engraved — the holes in
  letters such as "o" and "A" stay holes. Text can be dimensioned from its start point.
- **"Up to" end types for Extrude and Revolve**: *Up to next* (the first part in the way), *Up to face* (a face
  or plane, flat or curved), *Up to part* and *Up to vertex*. Face and vertex take *Stop short by* (negative goes
  past). Works for adding and cutting.
- **Feature patterns and mirror**: Linear pattern, Circular pattern and Mirror can now repeat *features* (a hole,
  a pocket, a boss) instead of whole parts: set *What to pattern* to Features and click them in the feature list.
  The copies follow when the original feature is edited.
- Test builds on GitHub now include **FreeShape-portable-<version>.zip** for Windows: unzip it and run
  FreeShape.exe, nothing to install.

## 1.8.5
- **Folders in the feature list**, like Onshape. Select a run of features (next to each other in the list) and
  right-click → *Add to new folder*, or click the new-folder button beside *Features*. A folder row shows its name
  and how many features it holds; click its arrow (or double-click it) to collapse or expand it. Right-click a
  folder to rename it, suppress / unsuppress everything in it, ungroup it (the features stay) or delete it with its
  features. Selecting a folder row selects its features. Drag a feature under a folder row or between two of its
  features to put it in; drag it elsewhere to take it out (or right-click → *Remove from folder*). The filter box
  also matches folder names. A folder holding the rollback bar, or the feature being edited, always shows open.
  Folders are saved in the file and are part of undo; grouping features never rebuilds the model.
- **Hovered faces are outlined, not filled**: the face (or part) under the mouse gets an orange outline of its
  edges, while selected faces stay filled, so the two can't be confused. Faces with no edges to outline (a sphere)
  are still filled.
- **Selection count beside the pointer**: a small badge next to the mouse shows how many things are selected, so
  you can check you have all five faces before starting Delete face.
- **Auto colour**: select several parts, right-click (in the Parts list or the 3D view) → *Auto colour N parts*.
  Each part gets a different colour; choose it again for a different set, or Undo. Right-click empty space for
  *Auto colour all parts*. Oranges and yellows are avoided, as those are the selection colours.
- **BREP export and import** (OpenCascade's native `.brep`): Document → *Export BREP…*, the export dialogs, and
  the Parts list menu. BREP stores the exact shapes as the kernel holds them, so nothing is translated or healed —
  the most faithful exchange with FreeCAD and other OpenCascade programs. It has no part names or colours. BREP
  files open like STEP files (a new tab, or *Import into this tab*), and assemblies can export BREP too.
- **Right-click acts on the whole selection**: with several parts selected (in the Parts list or the 3D view),
  right-clicking one of them hides, shows, isolates or exports them all. Several selected sketches / planes hide
  together too. Right-clicking something that isn't selected still acts on just that one.
- Fixed: hiding a part while a feature window (Split, Extrude …) was open left it in the view, catching clicks
  meant for the parts behind it.
- Fixed: small circles and holes on big parts were drawn as polygons (14 sides on a 5 mm hole in a 44 mm gear).
  Curved edges now always get at least ~63 segments per full circle.
- Fixed: the show / hide eyes disappeared off the right of the feature and parts lists when the side panel was
  narrow or a name was long. Long names are now shortened with "…" (hover for the full name).

### 1.8.4
- **Space bar** deselects everything, in the 3D view and in the sketcher.
- **Arrow keys turn the view** 15° per tap (Right, Left, Up, Down), animated. From the Right view, three taps
  give the edge between Right and Front, six taps give Front.
- **Search tools** (Ctrl+Space, Alt+C, or the "Search tools…" box in the top bar): type to filter tools and
  commands (words like "round" find Fillet), Up / Down to choose, a description on the right, Enter starts the
  tool, Esc closes.
- **Delete face** for imported (STEP) bodies: remove faces and **Heal** the gap, **Cap** it, or **Leave void open**.
  **Move face** pushes or pulls faces. **Offset surface** makes a new surface body a set distance from flat or
  curved faces.
- **3-point arc keeps its three points**: the third point is a real point on the arc instead of being turned
  into a two-point arc with a radius.
- **Sketch snapping / inference** (issue #1): hover a point or a line's midpoint, then move the cursor roughly
  level or plumb with it — a yellow dotted guide appears and the new point snaps in line, with a horizontal /
  vertical constraint added when you click. Hovering a line's midpoint snaps to it (midpoint constraint) and can
  be used as an alignment source too. Works for lines, rectangles, circles and points. **Tangent inference**:
  start a line at an arc's end and move along its tangent, or hover a circle / arc to snap to the point where the
  line touches it — a "T" guide appears and a tangent constraint is added.
- **Box selection** (issue #2), in the 3D view and in the sketcher: drag a box on empty space. Left-to-right (blue,
  solid) selects what is fully inside; right-to-left (green, dashed) also selects what it touches. Hold Shift or
  Ctrl to add to the selection.
- **Select menu** (issue #3) in the top bar: switch vertices, edges, faces, solids, sketches and planes on or off, for
  clicks and for box selection. **Vertices can now be selected** (off by default; tick Vertices in the menu).
- **Resizable feature windows** (issue #4): drag the right edge, bottom edge or corner of a feature or sketch
  panel. The width is remembered, and extra height goes to the selection lists.
- **Plane types** (issue #5): Offset, Plane + point, Line + angle, Point + edge normal, Three points, Mid plane,
  Curve + point and Tangent. The default *Automatic* picks the type from what is selected (three vertices → three
  point plane, a face and a vertex → plane through the point, two faces → mid plane …), and you can select first
  and press Plane. **Sketch does the same**: with a selection that defines a plane it creates that plane and starts
  the sketch on it. Existing planes open as Offset planes, unchanged.

### 1.8.3
- **Linux: fixed the 3D view breaking** on Wayland desktops (most modern Ubuntu / Fedora / KDE setups): the
  sketch and model vanished with "Attempt to retrieve context when no valid context". The OpenGL library picked
  Wayland's EGL while the window used X11's GLX; it now always matches the window.
- Extrude, Loft and other features that use sketch areas: **click a sketch in the feature list** to use it, like
  Onshape (also works for hidden sketches). For Loft, a sketch with several areas gives its outline (with any holes).
- Fillet and chamfer: a radius / distance too big for the edges is now an error that says the largest size that
  fits, instead of a broken, overlapping part (OpenCascade sometimes "succeeded" with an invalid result).

### 1.8.2
- Extrude, loft and other features that want a sketch's area: clicking the sketch's **line** now picks the
  area it outlines (the smallest one, so a hole's circle picks the hole), not just clicking inside it. If the
  sketch isn't a closed shape, the status bar says so instead of nothing happening.
- Deleting a feature shows the sketches it used again (they're hidden while a feature uses them), unless another
  feature still uses them. Undo puts it all back.
- **Show / hide eyes** in the feature and parts lists, like Onshape: hover a sketch, plane or part and click the
  eye at the end of the row. Hidden ones keep a faint crossed-out eye so you can see what's hidden.

### 1.8.1
- Drawings of flat patterns: the **bend lines can be dimensioned** (to an edge, a corner or another bend line),
  and those dimensions follow the model.
- **Linux AppImage**: one file that runs on recent Linux distros without installing Python
  (`packaging/linux/build_appimage.sh` builds it).
- **Mac** (in testing): `FreeShape.app` / `.dmg`, built and tested automatically on GitHub's Macs
  (Actions → Mac build); files double-clicked in Finder open in FreeShape.

### 1.8.0
- Windows installer: fixed "The setup files are corrupted" (files are now compressed one by one).
- **Drawings** stay smooth on big models:
  - The sheet is drawn once into a picture: panning just slides it, zooming stretches it and redraws sharply
    when the wheel stops, hovering and selecting only redraw the highlights.
  - Dragging a view (or a dimension / note) moves its picture; the drawing is updated once, when you let go.
  - Only views that actually changed are rebuilt (adding a dimension no longer redoes every view).
  - The Dimension tool's hover snapping uses cached, vectorised arrays per view (~6× faster).
  - Working out views of big STEP models: removing hidden lines that sit under visible ones went from minutes
    to well under a second (lines are grouped by the infinite line they're on and binary-searched).
- **3D view**: picking under the mouse checks all parts' boxes in one go (~15× faster on a 250-part PCB),
  hover picking runs once per event-loop turn with the latest mouse position instead of for every mouse-move
  event, and the plane labels don't re-test what's in front of them while the view is moving.
- Drawings: the Dimension tool no longer offers "invisible" circles. Round faces such as a gear's tooth flanks
  are only small parts of a cylinder; their full circle used to be clickable all the way round. Now a circle
  can only be picked where its line is actually drawn under the mouse — and that line must run along the circle
  to drawing accuracy, not just pass near it (a gear's tooth outlines run close to its flank arcs). An arc
  lights up only along its drawn part, not as a whole circle. Hidden edges only count when the view shows them.

## r7
- **Sheet metal**, like Onshape's:
  - **Sheet metal** turns a sketch region into a flat sheet: thickness, inside bend radius and K-factor
    (0.44 default — suits most steel and aluminium on a press brake).
  - **Flange**: click edges of the sheet to bend flanges up (or down) at any angle up to 180°, with the length
    measured to the outside of the bend. *Outside the edge* adds the bend beyond the edge; *inside the edge*
    keeps the outline the same size. Flanges can go on flanges (channels, boxes), and each can have its own
    bend radius.
  - **Flat pattern** button shows sheet metal parts unfolded; the flat is exact: each bend uses
    angle × (radius + K × thickness) of sheet.
  - Holes and cut-outs made afterwards with normal features (extrude cut, Hole …) appear in the flat pattern.
  - **Export flat pattern (DXF)** for laser / plasma / waterjet: the outline on layer CUT, bend lines dashed
    on layer BEND with "UP 90° R1.5" notes. Also from the right-click menu on the part.
  - **Drawings of the flat pattern** (pick "… — flat pattern" in New Drawing, or right-click the part): one
    face-on view with the bend lines and their notes, ready to dimension.
  - Everything is parametric: change the thickness, radius or a flange length and it all rebuilds.
  - **Automatic corner reliefs**: where two bends meet at a corner, a square notch is cut through the corner
    and the ends of both bends (in the 3D part and the flat pattern), so the corner folds cleanly instead of
    tearing. Size = 1.5 × thickness by default; switch it off or change it in the Sheet metal feature.

## r6
- **2D drawings** — a new Drawing tab (`.fdwg`), like Onshape's:
  - Pick a part, a whole Part Studio or an Assembly; choose the sheet (A4–A0, landscape / portrait) and first
    angle (ISO / BS 8888) or third angle (ANSI). The front, plan, side and isometric views are laid out at the
    biggest standard scale that fits.
  - Views from the real 3D model with hidden-line removal: thick visible edges, dashed hidden edges, centre
    marks on holes; optional tangent edges. Insert view (any direction and scale), Projected view (click beside
    a view; off a corner for an isometric). Projected views stay lined up; dimensions move with their view.
  - Dimensions: lengths, horizontal / vertical / aligned distances between corners and hole centres,
    point-to-edge distances, diameters and radii — with a live preview while placing, prefix / suffix text and
    decimal places. They follow the model: edit the part and the drawing shows the new sizes.
  - Notes, a border with grid zones, and a title block (title, drawing number, revision, drawn by, date, scale,
    sheet size, projection symbol, company, material, general tolerances).
  - Export **DXF** — AutoCAD 2010 DXF with **real AutoCAD dimensions** (grip-editable, restylable; they read
    the model sizes at any sheet scale), Arial text, proper layers and line types, at paper size or true 1:1
    size — and **PDF** (vector, exact sheet size). Needs the `ezdxf` library, which FreeShape installs itself
    on first start (without it, a plain R12 DXF with dimensions drawn as lines and text).
  - Saved drawings keep a copy of the model; home page thumbnails; `.fdwg` file icon and double-click to open
    from the installer.
  - Complex parts (gears, STEP models): views appear straight away from the part's mesh, and the exact views are
    worked out in background processes and swapped in (saved in the file, so reopening is instant). Exports
    wait for the exact views.
  - Centre marks only on whole circles (one per centre); hidden edges start off on views too busy to read them.
  - Cylinders can be dimensioned side-on: click its two outline edges for its Ø (added automatically), or one
    outline edge for its length; any two parallel edges give the distance between them.
  - Holes drilled across round parts (e.g. a grub-screw / tapped hole through a gear hub) are recognised from
    their cylinder: click the hole's outline for its Ø, and it gets a centre mark.

## r5
- Assemblies: Onshape-style **move / rotate triad**. Click a part (or its name in the list) and a triad appears:
  arrows slide along an axis, rings at the arrow ends turn about it (Shift for 15° steps), squares slide in a
  plane, the centre ball moves freely. The distance / angle shows while dragging; afterwards just type a
  number and press Enter to set it exactly (Esc leaves it as dragged). Works with mates: a hinged part turns about its hinge, a mated group with nothing fixed moves as one.
  Undo puts it back.
- Sketch dimensions can go to a **part's edges and corners**, like Onshape: with Dimension, click a sketch item
  and then an edge of the model (or near its end for the corner). Edges seen side-on — the rim of a cylinder or
  gear from the side — count as the straight line they look like. Use (`U`) handles those edges too.
- Dimensions: once you've picked what to measure, the dimension follows the mouse so the next click clearly
  places it, and the hint says what to click next. The number now sits in the middle of the dimension line.
- A dimension that would over-define the sketch (e.g. a second one from the other side) is refused with a
  red message instead of being added, and a value that can't work puts everything back and says so — no more
  geometry flying off the screen.
- **Splash screen** while FreeShape starts (from Python and from FreeShape.exe): logo, version and a progress
  bar through loading the geometry kernel, the interface and the file being opened.

## r4
- Windows app: `build_exe.bat` packs FreeShape into `FreeShape.exe` (no Python needed to run it), with the logo
  as the program icon, a portable zip, and — if Inno Setup is installed — an installer with Start-menu and
  desktop shortcuts, file icons for `.fshape` / `.fasm`, double-click-to-open, and "Open with" for STEP files.
- Sharper icons at every size (16–256 px), plus document icons for Part Studios and Assemblies.
- Hole: also goes at the centres of circles in the sketch, has a new size option "Size of the sketch circles"
  (chosen automatically when the sketch only has circles), and you can pick the sketch by clicking it.
- Assemblies: dragging a part whose mated group has nothing fixed now slides the whole group together (like
  Onshape) instead of spinning the parts round each other. With a fixed part, dragging prefers sliding and
  only turns parts when the mates make it.

## r3
- Onshape look: plain white background, steel-blue default part colour, and shiny surfaces (smooth
  per-pixel lighting with highlights — View → Shiny surfaces turns it off).
- Plane names fade when they're behind a part instead of printing over it.
- Default planes are a fixed 150 × 150 mm.

## r2
- Onshape-style view cube: bevelled edges and corners (click any of 26 views), names printed on the faces,
  arrows to turn the view 90° up / down / left / right, curved arrows to roll it, an X/Y/Z triad, and a
  view menu (▾) with the named views and zoom to fit. The cube's turns keep the origin (or the model's centre)
  in place on screen.
- Smoother: mouse-wheel zoom glides instead of jumping, and the view cube is drawn from a cached picture
  (about 5× less work per frame).

## r1
- Assemblies: insert linked parts, fastened / revolute / slider / cylindrical / planar / ball mates, drag through
  mates, precise move, interference check, bill of materials, STEP assembly export, `.fasm` files.
- Home page with recent projects and thumbnails; drag files onto the window.
- Big STEP imports read in the background with a progress window and Cancel.
- Much faster display and picking with hundreds of parts.
- Hover / click a feature in the list to highlight what it made.
- Rotation centre: the point under the mouse, else the model's centre (View → Rotate around).
- Fixes: whole-face threads on a plain rod; no reinstall when `.venv` is copied.
