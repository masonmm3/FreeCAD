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
    wires = [wire for wire in sketch.Shape.Wires if wire.isClosed()]
    if not wires:
        return []
    profile = Part.makeFace(wires, "Part::FaceMakerBullseye")
    return [name for name, face in zip(names, faces)
            if face.common(profile).Area > max(1e-10, face.Area * 0.5)]


def start():
    """Open Pad without requiring an active Body; retain planar-face legacy Pad."""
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
        pad.Label = "Pad"
        pad.Profile = (source, chosen)
        body = source.getParentGeoFeatureGroup()
        active = Gui.activeDocument().activeView().getActiveObject('pdbody')
        if body is active and body is not None and body.isDerivedFrom("PartDesign::Body") and body.Tip is not None and body.Tip.Shape.Solids:
            pad.Operation = "Add"
            pad.BaseFeature = body.Tip
        pad.Visibility = False
        doc.recompute()
        if not Gui.activeDocument().setEdit(pad.Name):
            raise RuntimeError("Could not open the Pad region editor")
    except Exception:
        doc.abortTransaction()
        raise
