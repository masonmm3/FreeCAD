# SPDX-License-Identifier: LGPL-2.1-or-later
"""Real Qt task-panel and viewport tests for the Pad command."""
import os
import math
import unittest
import FreeCAD as App
import FreeCADGui as Gui
import Part
from pivy import coin
from PySide import QtCore, QtGui, QtWidgets
from PySide6 import QtTest
from PartDesignTests.TestRegionPad import TestRegionPad


class TestRegionPadGui(unittest.TestCase):
    def setUp(self):
        self.model = TestRegionPad()
        self.model.setUp()
        self.doc = self.model.doc
        self.window = Gui.getMainWindow()
        self.size = self.window.size()
        self.window.resize(1450, 980)
        Gui.activateWorkbench('PartDesignWorkbench')
        self.view = Gui.activeDocument().activeView()
        self.view.setCameraType('Orthographic')
        self.view.viewTop()
        self.view.getViewer().getSoRenderManager().getCamera().height = 90
        self.viewport = self.view.graphicsView().viewport()
        self.messages = []
        self.guard = QtCore.QTimer()
        self.guard.timeout.connect(self.close_unexpected_message)
        self.guard.start(100)

    def close_unexpected_message(self):
        dialog = QtWidgets.QApplication.activeModalWidget()
        if isinstance(dialog, QtWidgets.QMessageBox):
            self.messages.append(dialog.text())
            dialog.reject()

    def tearDown(self):
        try:
            if Gui.Control.activeDialog():
                self.button(QtWidgets.QDialogButtonBox.Cancel).click()
            Gui.activeDocument().resetEdit()
        finally:
            self.guard.stop()
            if self.doc.Name in App.listDocuments():
                App.closeDocument(self.doc.Name)
            self.window.resize(self.size)

    def start(self, sketch=None):
        Gui.Selection.clearSelection()
        if sketch is not None:
            Gui.Selection.addSelection(sketch)
        Gui.runCommand('PartDesign_Pad')
        Gui.updateGui()
        QtTest.QTest.qWait(350)
        self.assertFalse(self.messages, self.messages)
        pads = [obj for obj in self.doc.Objects if obj.TypeId == 'PartDesign::RegionPad']
        self.assertEqual(len(pads), 1)
        return pads[0]

    def widget(self, cls, name):
        widget = self.window.findChild(cls, name)
        self.assertIsNotNone(widget, name)
        return widget

    def button(self, which):
        for box in self.window.findChildren(QtWidgets.QDialogButtonBox):
            button = box.button(which)
            if button and button.isVisible():
                return button
        self.fail('Task panel buttons missing')

    def click(self, x, y):
        sx, sy = self.view.getPointOnScreen(App.Vector(x, y, 0))
        scale = self.viewport.devicePixelRatioF()
        local = QtCore.QPointF(sx / scale, self.viewport.height() - 1 - sy / scale)
        for event, button, buttons in (
            (QtCore.QEvent.MouseMove, QtCore.Qt.NoButton, QtCore.Qt.NoButton),
            (QtCore.QEvent.MouseButtonPress, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton),
            (QtCore.QEvent.MouseButtonRelease, QtCore.Qt.LeftButton, QtCore.Qt.NoButton),
        ):
            QtWidgets.QApplication.sendEvent(self.viewport, QtGui.QMouseEvent(event, local, button, buttons, QtCore.Qt.NoModifier))
            Gui.updateGui()
            QtTest.QTest.qWait(30)
        QtTest.QTest.qWait(200)

    def test_command_new_part_accepts_without_active_body(self):
        sketch = self.model.sketch()
        self.model.circle(sketch)
        self.doc.recompute()
        pad = self.start(sketch)
        self.assertEqual(pad.Operation, 'New Part')
        self.assertEqual(len(pad.Profile[1]), 1)
        self.button(QtWidgets.QDialogButtonBox.Ok).click()
        QtTest.QTest.qWait(200)
        self.assertFalse(self.messages, self.messages)
        self.assertFalse(Gui.Control.activeDialog())
        outputs = [obj for obj in self.doc.Objects if obj.TypeId == 'PartDesign::RegionPadResult']
        self.assertEqual(len(outputs), 1)
        self.model.valid(outputs[0])
        self.assertFalse(pad.Visibility)
        self.assertFalse(any(obj.Name.startswith('RegionSelectionPreview') for obj in self.doc.Objects))

    def test_cancel_restores_sketch_settings_and_selection(self):
        sketch = self.model.sketch()
        self.model.circle(sketch)
        sketch.MakeInternals = False
        self.doc.recompute()
        self.start(sketch)
        self.button(QtWidgets.QDialogButtonBox.Cancel).click()
        QtTest.QTest.qWait(200)
        self.assertFalse(sketch.MakeInternals)
        self.assertFalse(any(obj.TypeId == 'PartDesign::RegionPad' for obj in self.doc.Objects))
        self.assertFalse(any(obj.TypeId == 'PartDesign::Body' for obj in self.doc.Objects))
        self.assertIn(sketch, Gui.Selection.getSelection())

    def test_viewport_click_toggles_and_accumulates_regions_without_ctrl(self):
        sketch = self.model.sketch()
        self.model.circle(sketch, x=-12, r=5)
        self.model.circle(sketch, x=12, r=5)
        self.doc.recompute()
        pad = self.start()
        self.assertEqual(len(pad.Profile[1]), 0)
        self.click(-12, 0)
        self.assertEqual(len(pad.Profile[1]), 1)
        self.click(12, 0)
        self.assertEqual(len(pad.Profile[1]), 2)
        self.click(-12, 0)
        self.assertEqual(len(pad.Profile[1]), 1)
        self.click(-12, 0)
        self.assertEqual(len(pad.Profile[1]), 2)
        screenshot = os.environ.get('FREECAD_REGION_PAD_PREVIEW')
        if screenshot:
            self.window.grab().save(screenshot)
        self.button(QtWidgets.QDialogButtonBox.Ok).click()
        QtTest.QTest.qWait(200)
        self.assertFalse(self.messages, self.messages)
        self.assertEqual(len([obj for obj in self.doc.Objects if obj.TypeId == 'PartDesign::Body']), 2)

    def test_active_body_defaults_add_and_can_switch_to_new_part(self):
        body, base = self.model.base()
        Gui.activeDocument().activeView().setActiveObject('pdbody', body)
        sketch = self.model.sketch(body)
        self.model.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        self.doc.recompute()
        pad = self.start(sketch)
        self.assertEqual(pad.Operation, 'Add')
        self.assertEqual(pad.BaseFeature, base)
        combo = self.widget(QtWidgets.QComboBox, 'regionPadOperation')
        combo.setCurrentIndex(0)
        QtTest.QTest.qWait(250)
        self.assertEqual(pad.Operation, 'New Part')
        self.assertIsNone(pad.BaseFeature)
        self.button(QtWidgets.QDialogButtonBox.Ok).click()
        QtTest.QTest.qWait(200)
        self.assertFalse(self.messages, self.messages)
        self.assertEqual(body.Tip, base)

    def test_remove_from_active_body_through_task_panel(self):
        body, base = self.model.base()
        Gui.activeDocument().activeView().setActiveObject('pdbody', body)
        sketch = self.model.sketch(body)
        self.model.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        self.doc.recompute()
        pad = self.start(sketch)
        combo = self.widget(QtWidgets.QComboBox, 'regionPadOperation')
        self.assertEqual(combo.count(), 4)
        combo.setCurrentIndex(2)
        self.widget(QtWidgets.QCheckBox, 'checkBoxReversed').setChecked(True)
        QtTest.QTest.qWait(400)
        self.assertEqual(pad.Operation, 'Remove')
        self.assertEqual(pad.BaseFeature, base)
        self.assertTrue(self.button(QtWidgets.QDialogButtonBox.Ok).isEnabled(), pad.getStatusString())
        self.button(QtWidgets.QDialogButtonBox.Ok).click()
        QtTest.QTest.qWait(200)
        self.assertFalse(self.messages, self.messages)
        self.assertEqual(body.Tip.TypeId, 'PartDesign::RegionPadResult')
        self.assertAlmostEqual(body.Shape.Volume, 500 - 4 * math.pi * 5, places=5)  # through the 5 mm part

    def test_pocket_command_opens_region_remove_on_active_body(self):
        body, base = self.model.base()
        Gui.activeDocument().activeView().setActiveObject('pdbody', body)
        sketch = self.model.sketch(body)
        self.model.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        self.doc.recompute()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(sketch)
        Gui.runCommand('PartDesign_Pocket')
        Gui.updateGui()
        QtTest.QTest.qWait(400)
        self.assertFalse(self.messages, self.messages)
        pad = [obj for obj in self.doc.Objects if obj.TypeId == 'PartDesign::RegionPad'][0]
        self.assertEqual(pad.Operation, 'Remove')
        self.assertEqual(pad.BaseFeature, base)
        self.assertEqual(self.widget(QtWidgets.QComboBox, 'regionPadOperation').currentIndex(), 2)
        self.assertTrue(self.button(QtWidgets.QDialogButtonBox.Ok).isEnabled(), pad.getStatusString())
        self.button(QtWidgets.QDialogButtonBox.Ok).click()
        QtTest.QTest.qWait(200)
        self.assertFalse(self.messages, self.messages)
        self.assertAlmostEqual(body.Shape.Volume, 500 - 4 * math.pi * 5, places=5)

    def test_pocket_on_planar_face_keeps_legacy_pocket(self):
        body, base = self.model.base()
        Gui.activeDocument().activeView().setActiveObject('pdbody', body)
        face = next(i for i, f in enumerate(base.Shape.Faces, 1)
                    if abs(f.CenterOfMass.z - 5) < 1e-9 and abs(f.normalAt(0, 0).z - 1) < 1e-9)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(self.doc.Name, base.Name, 'Face%d' % face)
        Gui.runCommand('PartDesign_Pocket')
        Gui.updateGui()
        QtTest.QTest.qWait(400)
        self.assertTrue(any(obj.TypeId == 'PartDesign::Pocket' for obj in self.doc.Objects))
        self.assertFalse(any(obj.TypeId == 'PartDesign::RegionPad' for obj in self.doc.Objects))

    def test_invalid_selection_disables_accept_and_clears_preview(self):
        sketch = self.model.sketch()
        self.model.circle(sketch)
        self.doc.recompute()
        pad = self.start()
        self.assertFalse(self.button(QtWidgets.QDialogButtonBox.Ok).isEnabled())
        self.assertFalse(pad.Visibility)
        clear = [button for button in self.window.findChildren(QtWidgets.QPushButton)
                 if button.isVisible() and button.text() == 'All'][0]
        clear.click()
        QtTest.QTest.qWait(250)
        self.assertTrue(self.button(QtWidgets.QDialogButtonBox.Ok).isEnabled())
        clear = [button for button in self.window.findChildren(QtWidgets.QPushButton)
                 if button.isVisible() and button.text() == 'Clear'][0]
        clear.click()
        QtTest.QTest.qWait(250)
        self.assertFalse(self.button(QtWidgets.QDialogButtonBox.Ok).isEnabled())
        self.assertTrue(pad.Shape.isNull())

    def test_editing_result_opens_shared_pad_and_preserves_other_parts(self):
        sketch = self.model.sketch()
        self.model.circle(sketch, x=-12)
        self.model.circle(sketch, x=12)
        pad = self.model.pad(sketch)
        outputs = self.model.outputs(pad)
        self.doc.openTransaction('Edit shared Pad')
        self.assertTrue(Gui.activeDocument().setEdit(outputs[1].Name))
        QtTest.QTest.qWait(300)
        self.widget(QtWidgets.QComboBox, 'regionPadOperation')
        pad.Length = 14
        self.doc.recompute()
        self.button(QtWidgets.QDialogButtonBox.Ok).click()
        QtTest.QTest.qWait(200)
        self.assertFalse(self.messages, self.messages)
        self.assertFalse(Gui.Control.activeDialog())
        for output in outputs:
            self.model.valid(output)

    def test_viewport_regions_inside_existing_body(self):
        body, base = self.model.base()
        Gui.activeDocument().activeView().setActiveObject('pdbody', body)
        sketch = self.model.sketch(body)
        self.model.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        self.doc.recompute()
        pad = self.start(sketch)
        clear = [button for button in self.window.findChildren(QtWidgets.QPushButton)
                 if button.isVisible() and button.text() == 'Clear'][0]
        clear.click()
        QtTest.QTest.qWait(250)
        self.click(5, 5)
        self.assertEqual(len(pad.Profile[1]), 1)
        self.assertTrue(self.button(QtWidgets.QDialogButtonBox.Ok).isEnabled())

    def test_regions_win_over_coplanar_target_face_everywhere(self):
        # The sketch lies on the target's top face; whichever coplanar object the
        # viewport pick reports at a pixel, a click inside the circle toggles it.
        body, base = self.model.base()
        Gui.activeDocument().activeView().setActiveObject('pdbody', body)
        sketch = self.model.sketch(body)
        self.model.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        self.doc.recompute()
        pad = self.start(sketch)
        self.assertEqual(len(pad.Profile[1]), 1)  # whole-profile default of a placed sketch
        clear = [button for button in self.window.findChildren(QtWidgets.QPushButton)
                 if button.isVisible() and button.text() == 'Clear'][0]
        clear.click()
        QtTest.QTest.qWait(250)
        for count, (x, y) in enumerate(((4, 4), (5, 5), (6, 4.5), (5.5, 6), (4.2, 5.8)), 1):
            self.click(x, y)
            self.assertEqual(len(pad.Profile[1]), count % 2, (x, y))
        self.click(1, 1)  # target face outside the sketch region is ignored
        self.assertEqual(len(pad.Profile[1]), 1)

    def test_pad_can_start_from_sketch_edit_mode(self):
        sketch = self.model.sketch()
        self.model.circle(sketch)
        self.doc.recompute()
        Gui.activateWorkbench('SketcherWorkbench')
        Gui.activeDocument().setEdit(sketch.Name)
        QtTest.QTest.qWait(150)
        Gui.runCommand('PartDesign_Pad')
        QtTest.QTest.qWait(350)
        self.assertFalse(self.messages, self.messages)
        pads = [obj for obj in self.doc.Objects if obj.TypeId == 'PartDesign::RegionPad']
        self.assertEqual(len(pads), 1)
        self.assertEqual(len(pads[0].Profile[1]), 1)

    def test_viewport_can_pick_plate_band_between_tabs_and_center(self):
        sketch = self.model.sketch()
        self.model.tabbed_plate(sketch)
        self.doc.recompute()
        pad = self.start()
        self.assertEqual(len(sketch.InternalShape.Faces), 6)
        self.click(-27, 0)
        self.assertEqual(len(pad.Profile[1]), 1)
        self.assertEqual(len(pad.Shape.Solids), 1)
        self.assertAlmostEqual(pad.Shape.Volume, 11000)
        screenshot = os.environ.get('FREECAD_REGION_PAD_BORDER_PREVIEW')
        if screenshot:
            self.window.grab().save(screenshot)
        self.button(QtWidgets.QDialogButtonBox.Ok).click()
        QtTest.QTest.qWait(200)
        self.assertFalse(self.messages, self.messages)
        outputs = [obj for obj in self.doc.Objects if obj.TypeId == 'PartDesign::RegionPadResult']
        self.assertEqual(len(outputs), 1)
        self.model.valid(outputs[0])
        self.assertAlmostEqual(outputs[0].Shape.Volume, 1100 * pad.Length.Value)
