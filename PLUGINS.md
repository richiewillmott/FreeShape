# FreeShape plugins

A plugin is a Python file that adds **parametric features** (with their own dialog, rebuilt with the model like
Extrude or Fillet) and **commands** (run once from the Plugins menu).

## Installing

**Document ▸ Plugins ▸ Manage plugins…** shows what's installed. From there:

- **Install plugin file…** copies a `.py` file into your plugins folder.
- **Add the examples** installs the examples that come with FreeShape (below).
- **Open plugins folder** opens the folder, so you can put files there yourself.
- **Reload** picks up changes after you edit a plugin.

The plugins folder is `FreeShape/plugins` in your data folder: `%APPDATA%` on Windows,
`~/Library/Application Support` on macOS and `~/.local/share` on Linux. Set `FREESHAPE_PLUGINS` to use another
folder. Files whose names start with `_` are skipped, so you can keep helper modules there.

Plugin features appear under the **jigsaw button** on the Part Studio toolbar and in **Document ▸ Plugins**.
Commands appear in the same menus.

> Plugins are ordinary Python and run with the same rights as FreeShape. Only install plugins you trust.

## The examples

![Gridfinity bin, timing pulley, Lighten and laser-cut box](docs/images/plugins.png)

| | |
|---|---|
| **Gridfinity bin / baseplate** | Bins for the Gridfinity storage system (42 mm grid, 7 mm height units): size, height, dividers, stacking lip, magnet holes. Or a baseplate for them. |
| **Timing pulley** | GT2 (2 / 3 mm) and HTD (3M / 5M) pulleys from the number of teeth, with flanges, a hub, a bore, an M3 grub screw hole and a print clearance. |
| **Spur gear** | Involute spur gears from the module and number of teeth. |
| **Lighten (pockets)** | Pick flat faces: triangle (isogrid), hexagon or circle pockets, through or to a depth, with ribs of a set width and a solid border round the edges and every hole. |
| **Laser-cut box** | Six finger-jointed panels from the size and sheet thickness, with or without a lid, assembled or laid flat. **Export flat panels as DXF…** writes them for the laser cutter. |
| **Batch export parts…** | Every part (or the selected ones) to its own STL and / or STEP file, named after the part. |
| **Part weights…** | Volume, area and weight of parts in common materials. |

They're ordinary plugins, so they're also good starting points for your own.

## A first plugin

Save this as `washer.py` in the plugins folder, then click **Reload**:

```python
"""Plain washers."""

def register(api):
    api.info(name="Washer", version="1.0", description="Plain washers")
    fs = api.geom

    def build(ctx):
        t = ctx["t"]
        ring = fs.subtract(fs.cylinder(ctx["od"] / 2, t), fs.cylinder(ctx["id"] / 2, t))
        return fs.move(ring, *ctx.points("at")[0]) if ctx["at"] else ring

    api.add_feature("washer", "Washer", build, fields=[
        api.number("od", "Outside diameter", 20),
        api.number("id", "Hole diameter", 10.5),
        api.number("t", "Thickness", 2),
        api.select("at", "Centre (a vertex)", kinds="vertex", multi=False),
    ])
```

**Washer** now sits in the Plugins menu. The dialog previews as you type. Numbers can be expressions such as
`#bolt + 0.5`, which follow your variables, and *New / Add / Remove / Intersect* work like they do for Extrude.

## `register(api)`

| | |
|---|---|
| `api.info(name, version, description)` | What the Plugins window shows. |
| `api.add_feature(id, label, build, fields=[], boolean=True, help="")` | A parametric feature. `build(ctx)` returns a solid or a list of solids, which are added to the model with the chosen New / Add / Remove / Intersect. With `boolean=False` the result is always new parts. If `build` changed parts itself (see `ctx.replace_part`), return `None`. |
| `api.add_command(label, run)` | A menu command. `run(ctx)` gets a command context (below). |
| `api.on_ready(callback)`, `api.on_shutdown(callback)` | Run alongside the app (below). |
| `api.host` | The running app: its open documents (below). |
| `api.geom` | The geometry functions (`freeshape.api`, below). |
| `api.version` | The plugin API version (3). |

### Dialog fields

| | |
|---|---|
| `api.number(key, label, default, unit="mm", minimum=None)` | A number. Units can be `"mm"`, `"deg"` or `""`. |
| `api.integer(key, label, default, minimum=1)` | A whole number. |
| `api.angle(key, label, default)` | An angle in degrees. |
| `api.choice(key, label, options, default=None)` | A drop-down. Options are values, or `(value, label)` pairs. |
| `api.check(key, label, default=False)` | A tick box. |
| `api.text(key, label, default="")` | Text. |
| `api.select(key, label, kinds, multi=True)` | Things to click. Kinds can be `face`, `edge`, `vertex`, `part`, `plane`, `axis` or `region` (sketch regions). |
| `api.note(text)` | A line of help. |
| `api.group(label, fields, collapsed=False)` | A heading that folds its fields away and back, for a feature with many settings. `collapsed=True` starts it folded; after that the dialog remembers how it was left. Fields outside a group are always shown. |

```python
api.add_feature("plate", "Stair plate", build, fields=[
    api.number("w", "Width", 40),
    api.group("Pins", [api.check("pins", "Add pins"), api.number("pin", "Pin size", 3)], collapsed=True),
])
```

### The feature context, `build(ctx)`

| | |
|---|---|
| `ctx["key"]`, `ctx.get("key", default)` | A field's value. Expressions have already been worked out. |
| `ctx.faces(key)`, `ctx.edges(key)` | The selected faces / edges, as OCP shapes. |
| `ctx.points(key)` | The selected vertices, as `(x, y, z)` arrays. |
| `ctx.parts(key)` | The selected parts (`.id`, `.name`, `.shape`, `.color`). `ctx.parts()` returns every part. |
| `ctx.plane(key, default="Top")` | The selected plane, or the default. Its methods are `.origin`, `.normal`, `.xdir`, `.to_world(u, v)` and `.to_local(p)`. |
| `ctx.axis(key, default="Z")` | `(point, direction)`. |
| `ctx.regions(key)` | The selected sketch regions, as faces. |
| `ctx.variables` | The studio's variables. |
| `ctx.add_part(shape, name)`, `ctx.replace_part(id, shape)`, `ctx.remove_part(id)` | Change parts directly. |
| `ctx.fail("message")` | Stop with a message. The feature turns red and shows the message. |

### The command context, `run(ctx)`

| | |
|---|---|
| `ctx.doc`, `ctx.state` | The open document and its model (`state.parts`, `state.vars`, …). |
| `ctx.selection`, `ctx.selected_parts()` | What's selected. |
| `ctx.message(text)`, `ctx.ask_number(label, value)` | Talk to the user. Messages can be simple HTML. |
| `ctx.add_shape(shape, name)` | Put a solid into the Part Studio. It is added as an imported feature, so it can be undone and is saved. |
| `ctx.add_feature(type, **params)` | Add any feature, built-in or a plugin's: `ctx.add_feature("washer", od=30)`. |

### Running alongside the app: `on_ready`, `on_shutdown` and `api.host`

Some plugins do more than add features and commands. They might run a small server that other programs (or an
AI assistant) talk to. Start that kind of thing in `on_ready`, never in `register()`, and stop it in `on_shutdown`:

```python
def register(api):
    server = MyServer()

    @api.on_ready
    def start(host):
        server.start()             # the window is up and its first document is open

    @api.on_shutdown
    def stop(host):
        server.stop()              # FreeShape is closing, or the plugin is being reloaded
```

`on_ready` runs once the main window is showing and its first document is open. If the plugin is installed or
reloaded while FreeShape is running, it runs straight away. **Reload** calls every `on_shutdown` first, then
loads the plugins again. If a callback raises an error, the Plugins window shows it and the other plugins carry on.

Callbacks run on the app's main (Qt) thread, like everything else that touches documents. A server running on
its own thread has to hand its work back to the main thread, for example with a `QTimer.singleShot(0, …)`.

`host`, also available as `api.host`:

| | |
|---|---|
| `host.ready` | True between `on_ready` and `on_shutdown`. |
| `host.documents(kind=None)` | The open documents, in tab order. `kind` can be `"studio"`, `"assembly"` or `"drawing"`. |
| `host.active_document()` | The document in the current tab. |
| `host.activate(doc)` | Switch to that document's tab. |
| `host.open(path, allow=None)` | Open a `.fshape`, `.fasm` or `.fdwg` file, or switch to it if it's already open. Returns the document. Problems raise an error rather than showing a message. `allow` is explained below. |
| `host.new_document(kind="studio", name=None)` | A new empty Part Studio or assembly in its own tab. |
| `host.context()` | A command context (above) for the current tab, with `add_feature`, `add_shape`, the selection and so on. |

A document is the same object for as long as its tab is open, so you can keep hold of it and compare with `is`.
Its `.uid` is saved in the file, so two copies of one file share it. Opening a file while the current tab is an
untouched, empty Part Studio reuses that tab, just as **Open** does in the app.

Assemblies and drawings read the Part Studios and assemblies they link to from disk. To keep a plugin inside a
folder, pass `allow`, a function that takes a full path and returns True or False:

```python
def in_workspace(path):
    return os.path.normcase(path).startswith(os.path.normcase(WORKSPACE + os.sep))

doc = api.host.open(path, allow=in_workspace)
```

FreeShape asks about the file itself (refusing it raises `PermissionError`) and about every linked file it would
read to open it. A refused link isn't read: that part shows the copy saved in the assembly or drawing, with an
error on it, as if the file were missing. It stays refused when the document rebuilds later, until someone opens
that file from the app. Documents already open in a tab are used as they are, without asking.

## Geometry (`freeshape.api`)

All lengths are in millimetres and all angles in degrees. Shapes are OCP (OpenCascade) shapes, so the full OCP
library works on them too, but the functions below are the ones FreeShape promises to keep.

- **Solids:** `box(x, y, z, at=(0, 0, 0), centred=False)`, `cylinder(r, h, at, axis)`, `cone(r1, r2, h, at, axis)`,
  `sphere(r, at)`
- **Flat profiles** (on `"Top"`, `"Front"`, `"Right"` or any `plane(...)`):
  - `polygon(points, on)`
  - `circle(r, centre, on)`
  - `outline(segments, on)`: a closed chain of segments. Two points make a straight line; more make a smooth curve.
- **From profiles:** `extrude(face, height, direction=None)`, `revolve(face, angle=360, axis, about)`
- **Combining:** `union(*shapes)`, `subtract(shape, *tools)`, `intersect(a, b)`
- **Moving:** `move(shape, dx, dy, dz)`, `rotate(shape, angle, axis, about)`, `mirror(shape, about="Right")`
- **Edges and faces:** `fillet(shape, edges, r)`, `chamfer(shape, edges, d)`, `shell(shape, open_faces, t)`
- **Looking:** `faces`, `edges`, `solids`, `volume`, `bbox`, `centre_of_mass`, `is_valid`
- **Files:** `save_step(shapes, path)`, `save_stl(shapes, path, resolution="medium", ascii=False)`,
  `save_3mf(shapes, path, resolution="medium")`, `save_obj(shapes, path, resolution="medium")`
- `plane("Top")` or `plane(origin, normal, xdir)`; `KernelError`

## Opening files without the plugin

A document saves a copy of what each plugin feature made. On a computer without the plugin, the file still opens
and shows that saved shape. To change the feature's settings, though, you need the plugin. The Plugins window
lists the plugins a document uses but which aren't installed.

## Scripts

**Document ▸ Plugins ▸ Run a Python script…** runs a `.py` file once. In the script, `fs` is the geometry module
and `ctx` is a command context:

```python
part = fs.subtract(fs.box(60, 40, 10), fs.cylinder(5, 10, at=(30, 20, 0)))
ctx.add_shape(part, "Plate")
```

The examples in [`freeshape/plugin_examples`](freeshape/plugin_examples) are good starting points.
