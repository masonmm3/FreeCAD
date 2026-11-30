# SPDX-License-Identifier: LGPL-2.1-or-later
"""Entry/selection helpers for the native region Pad command.

Geometry and persistent result recompute live in PartDesign's native features.
"""
import FreeCAD as App
import Part


def regions(sketch, whole_profile=False):
    """Return native InternalFace names, optionally preserving whole-profile holes."""
    sketch.MakeInternals = True
    sketch.Document.recompute()
    faces = sketch.InternalShape.Faces
    names = ["InternalFace%d" % (index + 1) for index in range(len(faces))]
    if not whole_profile:
        return names
    chosen = []
    wires = [wire for wire in sketch.Shape.Wires if wire.isClosed()]
    if wires:
        try:
            profile = Part.makeFace(wires, "Part::FaceMakerBullseye")
            picked = [(name, face) for name, face in zip(names, faces)
                      if _covered(face, profile)]
            # Regions partition the plane, so a correct profile has exactly the
            # area of the regions it covers. Repeated or branched outline edges
            # can make Bullseye miss a nesting and fill a hole as its own face.
            area = sum(face.Area for _, face in picked)
            if abs(area - profile.Area) <= max(1e-7, profile.Area * 1e-6):
                chosen = [name for name, _ in picked]
        except Part.OCCError:
            chosen = []  # e.g. overlapping outlines, which Bullseye rejects
    return chosen or _even_odd(names, faces)


def _covered(face, shape):
    try:
        return face.common(shape).Area > max(1e-10, face.Area * 0.5)
    except Part.OCCError:
        return False


def _even_odd(names, faces):
    """Whole-profile fill from the regions themselves.

    Used when the sketch's own wires do not describe the profile: outlines that
    share branched corners produce no single closed wire, and crossing outlines
    make Bullseye fail. A region is a hole when it lies inside an odd number of
    other regions' filled outer boundaries, so islands inside holes are kept.
    """
    outlines = []
    for face in faces:
        try:
            outlines.append(Part.Face(face.OuterWire))
        except Part.OCCError:
            outlines.append(None)
    chosen = []
    for index, (name, face) in enumerate(zip(names, faces)):
        depth = sum(1 for other, outline in enumerate(outlines)
                    if other != index and outline is not None
                    and outline.BoundBox.intersect(face.BoundBox)
                    and _covered(face, outline))
        if depth % 2 == 0:
            chosen.append(name)
    return chosen


def _target_tip(body):
    if body is None or not body.isDerivedFrom("PartDesign::Body"):
        return None
    tip = body.Tip
    if tip is None or not tip.Shape.Solids:
        return None
    return tip


def start(operation=None):
    """Open the region Pad editor without requiring an active Body.

    ``operation="Remove"`` is the Pocket entry point: it targets the active
    Body (or the sketch's Body) and starts with Pocket's 5 mm cut into the part.
    """
    from PySide import QtWidgets
    import FreeCADGui as Gui
    doc = App.ActiveDocument
    if doc is None or Gui.Control.activeDialog() and Gui.activeDocument().getInEdit() is None:
        return
    selection = Gui.Selection.getSelectionEx()
    source = None
    chosen = []
    for item in selection:
        if item.Object.isDerivedFrom("Sketcher::SketchObject"):
            source = item.Object
            chosen = [name for name in item.SubElementNames if name.startswith("InternalFace")]
            break
    editing = Gui.activeDocument().getInEdit()
    if editing is not None:
        if not editing.Object.isDerivedFrom("Sketcher::SketchObject"):
            return
        source = editing.Object
        if source.solve() != 0:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(), "Pad", "Resolve sketch solver errors before padding its regions.")
            return
        Gui.activeDocument().resetEdit()
    sketches = [obj for obj in doc.Objects if obj.isDerivedFrom("Sketcher::SketchObject")]
    if not sketches:
        QtWidgets.QMessageBox.information(Gui.getMainWindow(), "Pad", "Create a sketch before selecting regions to pad.")
        return
    had_source = source is not None
    source = source or sketches[0]
    doc.openTransaction("Pad sketch regions")
    try:
        all_names = regions(source)
        if not chosen and had_source:
            chosen = regions(source, whole_profile=True)
        chosen = [name for name in chosen if name in all_names]
        pad = doc.addObject("PartDesign::RegionPad", "RegionPad")
        pad.Label = "Pocket" if operation == "Remove" else "Pad"
        pad.Profile = (source, chosen)
        body = source.getParentGeoFeatureGroup()
        active = Gui.activeDocument().activeView().getActiveObject('pdbody')
        if operation == "Remove":
            pad.Operation = "Remove"
            pad.Length = 5
            pad.Reversed = True
            target = _target_tip(active) or _target_tip(body)
            if target is not None:
                pad.BaseFeature = target
        elif body is active and _target_tip(body) is not None:
            pad.Operation = "Add"
            pad.BaseFeature = body.Tip
        pad.Visibility = False
        doc.recompute()
        if not Gui.activeDocument().setEdit(pad.Name):
            raise RuntimeError("Could not open the Pad region editor")
    except Exception:
        doc.abortTransaction()
        raise
