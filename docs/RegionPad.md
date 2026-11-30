# Region-based Pad (Inference build 1.1.4.4)

Pad now lets you select enclosed sketch regions and choose **New Part**, **Add**,
**Remove**, or **Intersect**.
The existing Pad command/shortcut opens this workflow for sketch inputs.
The Pocket command/shortcut opens the same workflow as **Remove**, targeting the
active Body (or the sketch's Body) and cutting 5 mm into it. Planar faces and other
non-sketch profiles still use the classic Pad and Pocket dialogs.

1. Select a sketch and invoke Pad, or invoke Pad and choose its source sketch.
2. Choose the operation. Add, Remove, and Intersect require one target part.
3. Use **Picking regions** to toggle enclosed areas in the viewport. Click several
   areas without Ctrl. The list supports Remove and Clear.
   Clicks resolve against the sketch plane, so regions of a sketch drawn on a part
   face stay clickable even though that face lies in the same plane.
4. Set the normal Pad dimensions, direction, symmetry/two sides, taper, or end condition.
5. Check the preview and part count, then accept.

Selecting an entire sketch initially preserves its conventional holes. When the
sketch's outlines overlap or share branched corners (so no single closed outline
describes the profile), holes are chosen even-odd from the regions themselves: a
region inside an odd number of other regions' outlines is a hole, so an island
inside a hole is kept. **Profile**
restores that selection. **All** selects every enclosed area, including the insides
of holes, and can therefore fill them intentionally. Construction lines do not
partition regions. New Part does not need an active Body; Add is suggested when
the sketch belongs to the active Body and that Body already contains material.

New Part creates an independent Body for each connected solid. Adjacent selected
regions that form one solid become one part. Contact with an existing part does
not merge it. Add fuses only with the chosen target and rejects detached material.
Remove cuts the extrusion from the target; Intersect keeps only the part of the
target inside the extrusion. Both are rejected when they would leave the target
unchanged, delete it entirely, or split it into separate pieces. Use **Reversed**
to extrude into a part from a sketch on its face. Switching a committed operation
between Add, Remove, and Intersect keeps its result feature and downstream history.
Patterns and mirrors replay a Remove result as a cut; an Intersect result has no
tool shape and cannot be patterned.
The source sketch remains in its original container.

Double-click a result's Pad feature, use its Edit shared Pad action, or edit the
shared Pad producer to change the common operation. Bodies support subsequent
native Part Design features. Newly created parts can be placed independently.

Region references use native sketch topology names, validated against persistent
sketch geometry identities and boundary orientation. Resizing or moving a sketch
retains the selected regions. If a selected region is deleted or changed
ambiguously, edit Pad and explicitly reselect it. Unrelated newly drawn regions
are not automatically added to an existing operation.

If changing regions or taper changes the output parts, existing result features
report that Pad needs an update. Edit the shared Pad and accept its new preview
to reconcile the outputs. Matching parts keep their identity. Removal of a Body
with other features or downstream dependents is blocked; resolve those
dependencies first. Recompute never creates or deletes document objects.

Cancel restores the sketch's previous region-generation setting, visibility and
selection. Accept creates the producer and Bodies as one undoable transaction.
Existing legacy Pads retain their previous behavior and properties. Planar-face
Pad inputs remain available through the legacy path. Pocket remains the cut tool.

This version accepts regions from one sketch in the current document and Add to
one target Body. New Part with no base uses Dimension or an explicit up-to
face/shape; implicit To first/To last require an Add target. New producer/result
types require this fork for editing/recomputation; use STEP to share resulting
solids with another CAD installation.

## Installing the update

Close FreeCAD Inference, run `FreeCAD-Inference-1.1.4.4-Windows-x64-Setup.exe`,
and keep the existing Inference installation folder to update it. The application
and runtime are replaced; FreeCAD 1.1 user settings, macros, and user addons remain
in their existing per-user locations. The installer keeps the separate Inference
shortcut and uninstall identity and rejects overwriting an unrelated FreeCAD
installation. It is an unsigned local custom build.

## Implementation and verification

Version 1.1.4.4 makes the whole-sketch default work for sketches away from the
origin, with overlapping outlines, and with outlines that share edges. Region
clicks resolve against the sketch plane, so a sketch on a part face is reliably
pickable. Hovered-point inference also works in the Point, Circle, Arc, Polygon
and Slot tools.

Version 1.1.4.3 fixes missing enclosed regions when outer tab/frame edges share
branched corners or repeated edges. It recovers omitted bounded faces with a
planar partition while retaining the original faces and their order. Saved
sketches refresh their region cache when Pad is edited. The fix does not modify
the sketch's lines, constraints, or construction flags.

`PartDesign::RegionPad` subclasses Pad and shares its native extrusion engine.
It is a Body-independent producer with explicit regions and target semantics.
`PartDesign::RegionPadResult` is a native additive Part Design feature in each
destination Body. It references the producer and a stable output key. Output
reconciliation is an explicit transaction through `updateParts()`; persistence
and geometry recompute work without the GUI.

The native tests in `PartDesignTests/TestRegionPad.py` exercise selected and
adjacent regions, holes, independent Bodies, Add, invalid inputs, stable
references, transformed containers, downstream features, save/reopen and undo.
`TestRegionPadGui.py` exercises the actual Pad command, task controls, viewport
clicks, cancellation, shared editing and invalid-preview acceptance behavior.
The package verification macro also reruns the original hovered-point inference
tests against the installed application.
