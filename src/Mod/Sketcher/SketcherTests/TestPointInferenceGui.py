# SPDX-License-Identifier: LGPL-2.1-or-later
"""Exercise the existing drawing commands with synthetic Qt viewport events.

Requires a working OpenGL GUI; run with FreeCAD -t TestSketcherGui.
"""
import os
import unittest

import FreeCAD as App
import FreeCADGui as Gui
import Part
import Sketcher
from pivy import coin  # Register Coin's SWIG types before accessing the camera.
from PySide import QtCore, QtGui, QtWidgets
try:
    from PySide import QtTest
except ImportError:
    try:
        from PySide6 import QtTest
    except ImportError:
        from PySide2 import QtTest


class TestPointInferenceGui(unittest.TestCase):
    def setUp(self):
        self.preferences = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Sketcher")
        self.saved_inference = self.preferences.GetBool("PointInference", True)
        self.preferences.SetBool("PointInference", True)
        self.snap = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Sketcher/Snap")
        self.saved_grid = self.snap.GetBool("SnapToGrid", False)
        self.snap.SetBool("SnapToGrid", False)
        self.view_preferences = App.ParamGet("User parameter:BaseApp/Preferences/View")
        self.saved_animations = self.view_preferences.GetBool("UseNavigationAnimations", True)
        self.view_preferences.SetBool("UseNavigationAnimations", False)
        self.window = Gui.getMainWindow()
        self.saved_size = self.window.size()
        self.window.resize(1400, 900)
        Gui.activateWorkbench("SketcherWorkbench")
        self.doc = App.newDocument("PointInferenceGuiTest")
        self.sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        # Fixed references give the rectangle a known height and starting corner.
        for x, y in ((-20., -10.), (-20., 15.), (45., 30.)):
            index = self.sketch.addGeometry(Part.Point(App.Vector(x, y, 0)), True)
            self.sketch.addConstraint(Sketcher.Constraint("Block", index))
        self.doc.recompute()
        self.sketch.ViewObject.Autoconstraints = True
        Gui.activeDocument().setEdit(self.sketch.Name)
        self.view = Gui.activeDocument().activeView()
        self.view.setCameraType("Orthographic")
        self.view.viewTop()
        self.view.fitAll()
        self.view.getViewer().getSoRenderManager().getCamera().height = 160.
        self.viewport = self.view.graphicsView().viewport()
        self.viewport.setFocus()
        Gui.updateGui()
        QtTest.QTest.qWait(100)

    def tearDown(self):
        try:
            Gui.activeDocument().resetEdit()
        finally:
            App.closeDocument(self.doc.Name)
            self.preferences.SetBool("PointInference", self.saved_inference)
            self.snap.SetBool("SnapToGrid", self.saved_grid)
            self.view_preferences.SetBool("UseNavigationAnimations", self.saved_animations)
            self.window.resize(self.saved_size)

    def _event(self, kind, x, y, button=QtCore.Qt.NoButton, buttons=QtCore.Qt.NoButton):
        sx, sy = self.view.getPointOnScreen(App.Vector(x, y, 0))
        scale = self.viewport.devicePixelRatioF()
        local = QtCore.QPointF(sx / scale, self.viewport.height() - 1 - sy / scale)
        event = QtGui.QMouseEvent(kind, local, button, buttons, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(self.viewport, event)
        Gui.updateGui()
        QtTest.QTest.qWait(35)

    def move(self, x, y):
        self._event(QtCore.QEvent.MouseMove, x, y)

    def click(self, x, y):
        self.move(x, y)
        self._event(QtCore.QEvent.MouseButtonPress, x, y, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
        self._event(QtCore.QEvent.MouseButtonRelease, x, y, QtCore.Qt.LeftButton)

    def alignments(self, kind):
        return [constraint for constraint in self.sketch.Constraints
                if constraint.Type == kind and constraint.FirstPos != 0 and constraint.SecondPos != 0]

    def test_line_hover_alignment_creates_real_point_constraint(self):
        Gui.runCommand("Sketcher_CreateLine")
        self.click(-35, -20)
        self.move(-20, 15)
        self.move(25, 15.15)
        preview = os.environ.get("FREECAD_INFERENCE_PREVIEW")
        if preview:
            self.view.saveImage(preview, 1100, 750, "Current")
        self.click(25, 15.15)
        self.assertEqual(self.sketch.GeometryCount, 4)
        matches = self.alignments("Horizontal")
        self.assertTrue(any(constraint.Second == 1 for constraint in matches))
        self.assertAlmostEqual(self.sketch.getPoint(3, 2).y, 15., places=6)
        self.assertEqual(self.sketch.solve(), 0)

    def test_polyline_uses_existing_command(self):
        Gui.runCommand("Sketcher_CreatePolyline")
        self.click(-35, -20)
        self.move(-20, 15)
        self.click(25, 15.15)
        self.assertEqual(self.sketch.GeometryCount, 4)
        self.assertTrue(any(constraint.Second == 1 for constraint in self.alignments("Horizontal")))
        self.assertEqual(self.sketch.solve(), 0)

    def test_rectangle_inherits_height_and_only_width_remains_free(self):
        Gui.runCommand("Sketcher_CreateRectangle")
        self.click(-20, -10)
        self.move(-20, 15)
        self.click(25, 15.15)
        self.assertEqual(self.sketch.GeometryCount, 7)
        self.assertTrue(any(constraint.Second == 1 for constraint in self.alignments("Horizontal")))
        self.assertEqual(self.sketch.solve(), 0)
        self.assertEqual(self.sketch.DoF, 1)
        example = os.environ.get("FREECAD_INFERENCE_EXAMPLE")
        if example:
            self.doc.Label = "Inferred rectangle - only width free"
            self.doc.saveAs(example)

    def test_two_references_locate_one_endpoint(self):
        Gui.runCommand("Sketcher_CreateLine")
        self.click(-35, -20)
        self.move(-20, 15)
        self.move(45, 30)
        self.click(45.15, 15.15)
        self.assertTrue(self.alignments("Horizontal"))
        self.assertTrue(self.alignments("Vertical"))
        point = self.sketch.getPoint(3, 2)
        self.assertAlmostEqual(point.x, 45., places=6)
        self.assertAlmostEqual(point.y, 15., places=6)

    def test_preference_disables_inference(self):
        self.preferences.SetBool("PointInference", False)
        Gui.runCommand("Sketcher_CreateLine")
        self.click(-35, -20)
        self.move(-20, 15)
        self.click(25, 15.15)
        self.assertFalse(self.alignments("Horizontal"))

    def test_disabling_autoconstraints_disables_inference(self):
        self.sketch.ViewObject.Autoconstraints = False
        Gui.runCommand("Sketcher_CreateLine")
        self.click(-35, -20)
        self.move(-20, 15)
        self.click(25, 15.15)
        self.assertFalse(self.alignments("Horizontal"))

    def test_circle_center_aligns_and_rim_is_not_inferred(self):
        Gui.runCommand("Sketcher_CreateCircle")
        self.move(-20, 15)
        self.click(25, 15.15)
        self.click(25, 20.15)  # rim stage: picks the radius, never snapped
        self.assertEqual(self.sketch.GeometryCount, 4)
        matches = [c for c in self.alignments("Horizontal") if c.Second == 1]
        self.assertTrue(any(c.First == 3 and c.FirstPos == 3 for c in matches))
        self.assertAlmostEqual(self.sketch.getPoint(3, 3).y, 15., places=6)
        self.assertEqual(self.sketch.solve(), 0)

    def test_point_tool_aligns_to_hovered_point(self):
        Gui.runCommand("Sketcher_CreatePoint")
        self.move(45, 30)
        self.click(45.15, -25)  # off the X axis, which would snap directly
        self.assertEqual(self.sketch.GeometryCount, 4)
        self.assertTrue(any(c.Second == 2 for c in self.alignments("Vertical")))
        self.assertAlmostEqual(self.sketch.getPoint(3, 1).x, 45., places=6)

    def test_slot_second_center_aligns_to_point_not_its_line(self):
        Gui.runCommand("Sketcher_CreateSlot")
        self.click(25, 0)
        self.move(-20, 15)
        self.click(38, 15.15)
        self.click(30, 3)
        matches = [c for c in self.alignments("Horizontal") if c.Second == 1]
        self.assertTrue(matches)
        for constraint in matches:
            self.assertEqual(constraint.FirstPos, 3)  # an arc center
            self.assertEqual(self.sketch.Geometry[constraint.First].TypeId, "Part::GeomArcOfCircle")
        self.assertEqual(self.sketch.solve(), 0)
