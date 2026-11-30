# Remembered-point inference in Sketcher

This branch extends FreeCAD 1.1.4's existing drawing tools. It does not add a
replacement sketch object or require a separate drawing command. Inference applies
to every stage of a tool that places a real sketch point:

| Tool | Inferred points |
| --- | --- |
| Line, Polyline (straight/free segments) | Each endpoint |
| Rectangle | Corners/center; not the corner-radius or frame-thickness stage |
| Point | The point |
| Circle (center method) | The center; the rim stage only picks the radius |
| Arc | Center and start point, or both endpoints (3-point method) |
| Polygon | Center and first corner |
| Slot | Both arc centers; not the radius stage |

## Drawing

1. Enable **Auto constraints** in the sketch.
2. Start one of the supported drawing tools.
3. Hover over an existing endpoint, center point, or the origin. Up to four of the
   most recently hovered points are remembered while the tool remains active.
4. Move away horizontally or vertically from a remembered point. Within the pick
   tolerance, the moving point aligns to that reference and an orange dashed guide
   appears.
5. Click to place the point. The normal geometry transaction includes a normal
   point-to-point Horizontal or Vertical constraint. Undo works as usual.

Two remembered references can provide independent X and Y alignment. Direct
vertex/edge snaps take precedence. Hold **Shift** to suppress remembered-point
inference temporarily; explicit Ctrl-angle snapping and entered tool dimensions
take precedence too.

For an adjacent rectangle with matching height: start the new rectangle at an
existing bottom corner, hover over the corresponding top corner, then move
sideways to place the new opposite corner. Its height is inherited through an
alignment constraint, while the width remains free.

The guides are temporary, unpickable, and excluded from Fit All. Saved documents
contain ordinary sketch geometry and constraints, so the resulting sketch can be
edited with an unmodified FreeCAD installation.

## Preferences

**Edit → Preferences → Sketcher → General → Infer alignment from hovered points**
enables the feature (default: enabled). The parameter is
`BaseApp/Preferences/Mod/Sketcher/PointInference`. The existing View `PickRadius`
sets its screen-space capture tolerance, including display scaling.

Hovered points are remembered in every stage of an active tool, including the
scalar stages above, so references carry over to the next shape when a tool runs
in continuous mode. Leaving a tool clears its references. Referenced coordinates are refreshed before
use, and invalid references are discarded. Inference never runs during normal
selection or dragging.

## Development

The inference selection algorithm is independent of Qt, Coin, and the solver in
`src/Mod/Sketcher/Gui/PointInference.h`. Its GoogleTest target is
`SketcherPointInference_tests_run`. With developer tests enabled:

```text
cmake --build <build> --config Release --target SketcherPointInference_tests_run
ctest --test-dir <build> -C Release -R SketcherPointInference --output-on-failure
```

The drawing handler acquires references and produces native constraint
suggestions; the existing per-tool generation and redundancy handling retain
control over geometry. Legacy Polyline suggestions are diagnosed before optional
alignment constraints are added. The edit-mode Coin manager renders guides in
sketch coordinates, with no document objects created for previews.

### Reproduce the Windows build

Use Visual Studio 2022 C++ Build Tools, CMake, and the official
`LibPack-1.1.0-v3.1.1.3-Release` dependency pack. Initialize the pinned source
submodules, then run from PowerShell:

```powershell
git submodule update --init --depth 1
.\tools\build-sketcher-inference.ps1 -LibPack C:\path\to\LibPack-1.1.0-v3.1.1.3-Release
```

The script builds a focused development application with Sketcher, Part, Part
Design, import, materials, measurement, and Start. It also assembles the required
material/style/Python resources and runs the native inference tests. Other
workbenches can be enabled through the normal FreeCAD CMake options when building
a full distribution. The executable is in `<build>/bin/FreeCAD.exe`.

Run the nine interactive regressions in a GUI session with a working OpenGL
context:

```text
FreeCAD -t TestSketcherGui
```

These exercise the existing Line, Polyline, Rectangle, Point, Circle, and Slot commands, real
point-to-point constraints, two remembered references, disabling inference, and
the one-remaining-width-DoF rectangle scenario.

### Package the Windows installer

Install NSIS 3, then package the focused build using a new output directory:

```powershell
.\tools\package-sketcher-inference.ps1 -BuildDirectory C:\path\to\build -LibPack C:\path\to\LibPack-1.1.0-v3.1.1.3-Release -OutputDirectory C:\path\to\installer
```

The installer contains the application, Python/Qt/native dependencies, material
resources, dependency notices, and a SHA-256 payload manifest. The staging tool
follows normal and delayed PE imports to collect runtime DLLs without packaging
the compiler toolchain. The output directory also contains the installer SHA-256.

It installs per user to `%LOCALAPPDATA%\Programs\FreeCAD Inference`, creates its
own desktop and Start menu shortcuts, and provides a Windows Apps uninstall entry.
It shares FreeCAD 1.1 user preferences and addons. Uninstall removes only files
from the packaged manifest; user preferences and user-created files remain.
This focused build includes the workbenches listed above, rather than the full
official distribution. It is an unsigned custom build.

For package QA, `/S /PACKAGE_TEST /D=C:\path\to\test-install` installs silently
without creating shortcuts or registry entries. Run that copy with isolated
`-u` and `-s` configuration files and `tools/verify-inference-package.FCMacro`,
setting `FREECAD_PACKAGE_QA_DIR` to the report directory. It runs the six drawing
regressions from the installed package, checks the core workbenches, and exits.
The report records the actual loaded module paths so build-tree dependencies
can be detected.
