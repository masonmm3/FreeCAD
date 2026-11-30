# SPDX-License-Identifier: LGPL-2.1-or-later
"""Native region Pad geometry, history and persistence regressions."""
import math
from pathlib import Path
import tempfile
import unittest

import FreeCAD as App
import Part
import Sketcher
import PartDesign


class TestRegionPad(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument('RegionPadTest')
        self.doc.UndoMode = 1

    def tearDown(self):
        if self.doc.Name in App.listDocuments():
            App.closeDocument(self.doc.Name)

    def sketch(self, body=None):
        obj = self.doc.addObject('Sketcher::SketchObject', 'Sketch')
        if body:
            body.addObject(obj)
        return obj

    def circle(self, sketch, x=0, y=0, r=3):
        return sketch.addGeometry(Part.Circle(App.Vector(x, y, 0), App.Vector(0, 0, 1), r), False)

    def rectangle(self, sketch, x=0, y=0, w=10, h=10):
        points = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
        sketch.addGeometry([Part.LineSegment(App.Vector(*a, 0), App.Vector(*b, 0))
                            for a, b in zip(points, points[1:]+points[:1])], False)

    def pad(self, sketch, names=None, length=10):
        sketch.MakeInternals = True
        self.doc.recompute()
        pad = self.doc.addObject('PartDesign::RegionPad', 'RegionPad')
        pad.Profile = (sketch, names or ['InternalFace%d' % (i+1) for i in range(len(sketch.InternalShape.Faces))])
        pad.Length = length
        self.doc.recompute()
        return pad

    def valid(self, pad):
        self.assertNotIn('Invalid', pad.State, pad.getStatusString())
        self.assertNotIn('Error', pad.State, pad.getStatusString())
        self.assertFalse(pad.Shape.isNull(), pad.getStatusString())
        self.assertTrue(pad.Shape.isValid())

    def outputs(self, pad):
        self.valid(pad)
        result = pad.updateParts()
        self.doc.recompute()
        for obj in result:
            self.valid(obj)
        return result

    def base(self, part=None):
        body = self.doc.addObject('PartDesign::Body', 'Target')
        if part:
            part.addObject(body)
        sketch = self.sketch(body)
        self.rectangle(sketch)
        pad = body.newObject('PartDesign::Pad', 'BasePad')
        pad.Profile = sketch
        pad.Length = 5
        self.doc.recompute()
        return body, pad

    def test_disconnected_regions_make_independent_bodies(self):
        sketch = self.sketch()
        self.circle(sketch, r=5)
        self.circle(sketch, x=20)
        pad = self.pad(sketch)
        outputs = self.outputs(pad)
        self.assertEqual(len(outputs), 2)
        self.assertNotEqual(outputs[0].getParentGeoFeatureGroup(), outputs[1].getParentGeoFeatureGroup())
        self.assertAlmostEqual(sum(obj.Shape.Volume for obj in outputs), math.pi * 34 * 10, places=6)

    def test_divided_rectangle_can_pad_only_one_region(self):
        sketch = self.sketch()
        self.rectangle(sketch)
        sketch.addGeometry(Part.LineSegment(App.Vector(5, 0, 0), App.Vector(5, 10, 0)), False)
        pad = self.pad(sketch, ['InternalFace1'])
        self.valid(pad)
        self.assertAlmostEqual(pad.Shape.Volume, 500)

    def test_adjacent_regions_union_to_one_part(self):
        sketch = self.sketch()
        self.rectangle(sketch)
        sketch.addGeometry(Part.LineSegment(App.Vector(5, 0, 0), App.Vector(5, 10, 0)), False)
        pad = self.pad(sketch)
        self.assertEqual(len(self.outputs(pad)), 1)
        self.assertAlmostEqual(pad.Shape.Volume, 1000)

    def test_ring_region_retains_hole(self):
        sketch = self.sketch()
        self.circle(sketch, r=5)
        self.circle(sketch, r=2)
        sketch.MakeInternals = True
        self.doc.recompute()
        face = max(enumerate(sketch.InternalShape.Faces), key=lambda pair: pair[1].Area)[0]
        pad = self.pad(sketch, ['InternalFace%d' % (face+1)])
        self.assertEqual(len(self.outputs(pad)), 1)
        self.assertAlmostEqual(pad.Shape.Volume, math.pi * 21 * 10, places=6)

    def test_new_does_not_merge_touching_existing_part(self):
        body, base = self.base()
        sketch = self.sketch(body)
        self.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        pad = self.pad(sketch, length=3)
        outputs = self.outputs(pad)
        self.assertIsNone(pad.getBaseObject())
        self.assertNotEqual(outputs[0].getParentGeoFeatureGroup(), body)
        self.assertEqual(body.Tip, base)
        self.assertAlmostEqual(base.Shape.Volume, 500)

    def test_add_changes_only_target(self):
        body, base = self.base()
        other, other_base = self.base()
        sketch = self.sketch()
        self.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        pad = self.pad(sketch, length=3)
        pad.Operation = 'Add'
        pad.BaseFeature = base
        self.doc.recompute()
        outputs = self.outputs(pad)
        self.assertEqual(body.Tip, outputs[0])
        self.assertEqual(other.Tip, other_base)
        self.assertAlmostEqual(outputs[0].Shape.Volume, 500 + math.pi * 4 * 3, places=6)
        self.assertAlmostEqual(other.Shape.Volume, 500)

    def test_add_rejects_detached_result(self):
        body, base = self.base()
        sketch = self.sketch()
        self.circle(sketch, x=30)
        pad = self.pad(sketch)
        pad.Operation = 'Add'
        pad.BaseFeature = base
        self.doc.recompute()
        self.assertTrue(pad.Shape.isNull())
        self.assertIn('connected', pad.getStatusString())
        with self.assertRaises(RuntimeError):
            pad.updateParts()
        self.assertEqual(body.Tip, base)

    def test_add_requires_target(self):
        sketch = self.sketch()
        self.circle(sketch)
        pad = self.pad(sketch)
        pad.Operation = 'Add'
        self.doc.recompute()
        self.assertTrue(pad.Shape.isNull())

    def test_resize_and_move_preserve_output_identity(self):
        sketch = self.sketch()
        self.circle(sketch)
        radius = sketch.addConstraint(Sketcher.Constraint('Radius', 0, 3))
        pad = self.pad(sketch)
        outputs = self.outputs(pad)
        keys = pad.ResultKeys
        sketch.setDatum(radius, 4)
        sketch.moveGeometry(0, 3, App.Vector(2, 0, 0))
        self.doc.recompute()
        self.valid(pad)
        self.assertEqual(pad.ResultKeys, keys)
        self.assertFalse(pad.NeedsUpdate)
        self.assertAlmostEqual(outputs[0].Shape.Volume, math.pi * 16 * 10, places=6)

    def test_unselected_open_wire_and_construction_do_not_invalidate_region(self):
        sketch = self.sketch()
        self.circle(sketch)
        sketch.addGeometry(Part.LineSegment(App.Vector(20, 0, 0), App.Vector(25, 0, 0)), False)
        sketch.addGeometry(Part.LineSegment(App.Vector(-10, 0, 0), App.Vector(10, 0, 0)), True)
        pad = self.pad(sketch)
        self.valid(pad)
        self.assertAlmostEqual(pad.Shape.Volume, math.pi * 9 * 10, places=6)

    def test_unrelated_geometry_does_not_change_selection(self):
        sketch = self.sketch()
        self.circle(sketch)
        pad = self.pad(sketch)
        outputs = self.outputs(pad)
        keys = pad.ResultKeys
        self.circle(sketch, x=30)
        self.doc.recompute()
        self.valid(pad)
        self.assertEqual(pad.ResultKeys, keys)
        self.assertEqual(len(pad.Profile[1]), 1)
        self.assertAlmostEqual(outputs[0].Shape.Volume, math.pi * 9 * 10, places=6)

    def test_split_selected_region_requires_reselection(self):
        sketch = self.sketch()
        self.rectangle(sketch)
        pad = self.pad(sketch)
        self.outputs(pad)
        sketch.addGeometry(Part.LineSegment(App.Vector(5, 0, 0), App.Vector(5, 10, 0)), False)
        self.doc.recompute()
        self.assertTrue(pad.Shape.isNull())
        self.assertIn('reselect', pad.getStatusString().lower())

    def test_invalid_region_does_not_reuse_successful_preview(self):
        sketch = self.sketch()
        self.circle(sketch)
        pad = self.pad(sketch)
        self.outputs(pad)
        pad.Profile = (sketch, ['InternalFace99'])
        self.doc.recompute()
        self.assertTrue(pad.Shape.isNull())

    def test_two_sides_symmetric_reverse_and_custom_direction(self):
        sketch = self.sketch()
        self.circle(sketch)
        pad = self.pad(sketch)
        pad.SideType = 'Symmetric'
        self.doc.recompute()
        self.valid(pad)
        self.assertAlmostEqual(pad.Shape.BoundBox.ZMin, -5)
        self.assertAlmostEqual(pad.Shape.BoundBox.ZMax, 5)
        pad.SideType = 'Two sides'
        pad.Length2 = 4
        self.doc.recompute()
        self.valid(pad)
        self.assertAlmostEqual(pad.Shape.Volume, math.pi * 9 * 14, places=6)
        pad.SideType = 'One side'
        pad.Reversed = True
        self.doc.recompute()
        self.assertAlmostEqual(pad.Shape.BoundBox.ZMin, -10)
        pad.Reversed = False
        pad.UseCustomVector = True
        pad.Direction = App.Vector(1, 0, 1)
        self.doc.recompute()
        self.valid(pad)

    def test_up_to_face_and_taper(self):
        sketch = self.sketch()
        self.circle(sketch)
        plane = self.doc.addObject('Part::Plane', 'EndPlane')
        plane.Length = 50
        plane.Width = 50
        plane.Placement.Base = App.Vector(-25, -25, 15)
        pad = self.pad(sketch)
        pad.Type = 'UpToFace'
        pad.UpToFace = (plane, ['Face1'])
        self.doc.recompute()
        self.valid(pad)
        self.assertAlmostEqual(pad.Shape.BoundBox.ZMax, 15, places=6)
        pad.Type = 'Length'
        pad.TaperAngle = 5
        self.doc.recompute()
        self.valid(pad)
        self.assertNotAlmostEqual(pad.Shape.Volume, math.pi * 9 * 10)

    def test_transformed_source_part_is_in_world_coordinates(self):
        part = self.doc.addObject('App::Part', 'Container')
        body = self.doc.addObject('PartDesign::Body', 'SourceBody')
        part.addObject(body)
        part.Placement = App.Placement(App.Vector(100, 20, 30), App.Rotation(App.Vector(0, 1, 0), 90))
        sketch = self.sketch(body)
        self.circle(sketch, r=2)
        pad = self.pad(sketch)
        output = self.outputs(pad)[0]
        self.assertAlmostEqual(output.Shape.BoundBox.XMin, 100, places=5)
        self.assertAlmostEqual(output.Shape.BoundBox.XMax, 110, places=5)
        self.assertAlmostEqual(output.Shape.CenterOfMass.y, 20, places=5)
        part.Placement.Base.x = 120
        self.doc.recompute()
        self.assertAlmostEqual(output.Shape.BoundBox.XMin, 120, places=5)

    def test_downstream_native_pad_recomputes_and_blocks_output_removal(self):
        sketch = self.sketch()
        self.circle(sketch)
        pad = self.pad(sketch)
        output = self.outputs(pad)[0]
        body = output.getParentGeoFeatureGroup()
        next_sketch = self.sketch(body)
        self.circle(next_sketch, r=2)
        next_sketch.Placement.Base.z = 10
        next_pad = body.newObject('PartDesign::Pad', 'NextPad')
        next_pad.Profile = next_sketch
        next_pad.Length = 3
        self.doc.recompute()
        self.valid(next_pad)
        old_volume = next_pad.Shape.Volume
        pad.Length = 12
        self.doc.recompute()
        self.valid(next_pad)
        self.assertGreater(next_pad.Shape.Volume, old_volume)
        pad.Operation = 'Add'
        pad.BaseFeature = next_pad
        self.doc.recompute()
        self.assertTrue(pad.Shape.isNull())

    def test_save_reopen_and_recompute_preserve_outputs(self):
        sketch = self.sketch()
        self.circle(sketch)
        self.circle(sketch, x=20)
        pad = self.pad(sketch)
        outputs = self.outputs(pad)
        keys = pad.ResultKeys
        names = [obj.Name for obj in outputs]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'RegionPad.FCStd'
            self.doc.recompute()
            self.doc.saveAs(str(path))
            App.closeDocument(self.doc.Name)
            self.doc = App.openDocument(str(path))
            pad = self.doc.getObject('RegionPad')
            pad.Length = 12
            self.doc.recompute()
            self.valid(pad)
            self.assertEqual(pad.ResultKeys, keys)
            self.assertFalse(pad.NeedsUpdate)
            self.assertAlmostEqual(sum(self.doc.getObject(n).Shape.Volume for n in names), math.pi * 18 * 12, places=5)

    def test_undo_redo_includes_all_created_parts(self):
        sketch = self.sketch()
        self.circle(sketch)
        self.circle(sketch, x=20)
        self.doc.openTransaction('New region Pad')
        pad = self.pad(sketch)
        names = [obj.Name for obj in self.outputs(pad)]
        self.doc.commitTransaction()
        self.doc.undo()
        self.assertTrue(all(self.doc.getObject(name) is None for name in names))
        self.doc.redo()
        self.doc.recompute()
        for name in names:
            self.valid(self.doc.getObject(name))

    def test_reconcile_preserves_matching_part_identity(self):
        sketch = self.sketch()
        self.circle(sketch)
        self.circle(sketch, x=20)
        pad = self.pad(sketch)
        outputs = self.outputs(pad)
        pad.RegionSignatures = []
        pad.Profile = (sketch, [pad.Profile[1][0]])
        self.doc.recompute()
        self.assertTrue(pad.NeedsUpdate)
        remaining = self.outputs(pad)
        self.assertEqual(len(remaining), 1)
        self.assertIn(remaining[0], outputs)
        self.assertEqual(len([o for o in self.doc.Objects if o.TypeId == 'PartDesign::Body']), 1)

    def test_reconcile_protects_output_body_features(self):
        sketch = self.sketch()
        self.circle(sketch)
        self.circle(sketch, x=20)
        pad = self.pad(sketch)
        outputs = self.outputs(pad)
        for output in outputs:
            extra = self.sketch(output.getParentGeoFeatureGroup())
            self.circle(extra, r=1)
        pad.RegionSignatures = []
        pad.Profile = (sketch, [pad.Profile[1][0]])
        self.doc.recompute()
        with self.assertRaisesRegex(RuntimeError, 'Body contains|downstream'):
            pad.updateParts()
        self.assertEqual(len([o for o in self.doc.Objects if o.TypeId == 'PartDesign::RegionPadResult']), 2)

    def test_result_supports_fillet_and_chamfer(self):
        for kind, parameter in (('Fillet', 'Radius'), ('Chamfer', 'Size')):
            sketch = self.sketch()
            self.circle(sketch)
            pad = self.pad(sketch)
            output = self.outputs(pad)[0]
            body = output.getParentGeoFeatureGroup()
            dressup = body.newObject('PartDesign::' + kind, kind)
            edge = next(i+1 for i, e in enumerate(output.Shape.Edges) if isinstance(e.Curve, Part.Circle))
            dressup.Base = (output, ['Edge%d' % edge])
            setattr(dressup, parameter, 0.3)
            self.doc.recompute()
            self.valid(dressup)
            self.assertLess(dressup.Shape.Volume, output.Shape.Volume)
            pad.Length = 12
            self.doc.recompute()
            self.valid(dressup)

    def test_add_inside_transformed_target_part(self):
        part = self.doc.addObject('App::Part', 'Container')
        body, base = self.base(part)
        part.Placement.Base = App.Vector(100, 20, 30)
        sketch = self.sketch(body)
        self.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        pad = self.pad(sketch, length=3)
        pad.Operation = 'Add'
        pad.BaseFeature = base
        self.doc.recompute()
        output = self.outputs(pad)[0]
        self.assertAlmostEqual(output.Shape.BoundBox.ZMax, 8, places=6)
        self.assertAlmostEqual(output.Shape.Volume, 500 + 12 * math.pi, places=6)
        part.Placement.Base.x = 120
        self.doc.recompute()
        self.valid(output)
        self.assertAlmostEqual(output.Shape.BoundBox.XMin, 0, places=5)

    def test_rotated_sketch_normal_reference_axis(self):
        part = self.doc.addObject('App::Part', 'Container')
        body = self.doc.addObject('PartDesign::Body', 'SourceBody')
        part.addObject(body)
        part.Placement = App.Placement(App.Vector(100, 0, 0), App.Rotation(App.Vector(0, 1, 0), 90))
        sketch = self.sketch(body)
        self.circle(sketch)
        pad = self.pad(sketch)
        pad.ReferenceAxis = (sketch, ['N_Axis'])
        self.doc.recompute()
        self.valid(pad)
        self.assertAlmostEqual(pad.Shape.BoundBox.XMax, 110, places=5)

    def test_new_part_keeps_independent_body_placement_when_length_changes(self):
        sketch = self.sketch()
        self.circle(sketch)
        pad = self.pad(sketch)
        output = self.outputs(pad)[0]
        body = output.getParentGeoFeatureGroup()
        body.Placement.Base.x = 50
        pad.Length = 12
        self.doc.recompute()
        self.valid(output)
        self.assertAlmostEqual(body.Shape.CenterOfMass.x, 50, places=5)

    def test_result_supports_additive_mirror(self):
        sketch = self.sketch()
        self.circle(sketch, x=1)
        pad = self.pad(sketch)
        output = self.outputs(pad)[0]
        body = output.getParentGeoFeatureGroup()
        mirrored = body.newObject('PartDesign::Mirrored', 'Mirrored')
        mirrored.Originals = [output]
        mirrored.MirrorPlane = (sketch, ['V_Axis'])
        self.doc.recompute()
        self.valid(mirrored)
        self.assertGreater(mirrored.Shape.Volume, output.Shape.Volume)

    def test_committed_add_can_switch_to_new_without_deleting_target_history(self):
        body, base = self.base()
        sketch = self.sketch()
        self.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        pad = self.pad(sketch, length=3)
        pad.Operation = 'Add'
        pad.BaseFeature = base
        self.doc.recompute()
        self.outputs(pad)
        pad.Operation = 'New Part'
        pad.BaseFeature = None
        self.doc.recompute()
        outputs = self.outputs(pad)
        self.assertEqual(body.Tip, base)
        self.assertAlmostEqual(base.Shape.Volume, 500)
        self.assertNotEqual(outputs[0].getParentGeoFeatureGroup(), body)

    def test_pattern_uses_feature_local_tool_when_profile_is_translated(self):
        sketch = self.sketch()
        self.circle(sketch)
        sketch.Placement.Base.x = 1
        pad = self.pad(sketch)
        output = self.outputs(pad)[0]
        body = output.getParentGeoFeatureGroup()
        plane = next(obj for obj in body.Origin.OriginFeatures if obj.Name.startswith('YZ_Plane'))
        mirrored = body.newObject('PartDesign::Mirrored', 'Mirrored')
        mirrored.Originals = [output]
        mirrored.MirrorPlane = (plane, [''])
        self.doc.recompute()
        self.valid(mirrored)
        self.assertAlmostEqual(mirrored.Shape.CenterOfMass.x, 0, places=5)

    def test_defining_external_geometry_forms_a_persistent_region(self):
        reference = self.sketch()
        self.circle(reference)
        radius = reference.addConstraint(Sketcher.Constraint('Radius', 0, 3))
        self.doc.recompute()
        sketch = self.sketch()
        sketch.addExternal(reference.Name, 'Edge1')
        sketch.setConstruction(-3, False)
        pad = self.pad(sketch)
        output = self.outputs(pad)[0]
        keys = pad.ResultKeys
        reference.setDatum(radius, 4)
        self.doc.recompute()
        self.valid(pad)
        self.assertEqual(pad.ResultKeys, keys)
        self.assertAlmostEqual(output.Shape.Volume, math.pi * 16 * 10, places=6)

    def tabbed_plate(self, sketch, inner_circle=False):
        # Four outward tabs share their inner edges with the plate perimeter.
        # Repeated edges and branched corners used to suppress the plate cell.
        for args in ((-30, -30, 60, 60), (-31, -30, 1, 60), (30, -30, 1, 60),
                     (-30, 30, 60, 1), (-30, -31, 60, 1)):
            self.rectangle(sketch, *args)
        if inner_circle:
            return self.circle(sketch, r=20)
        self.rectangle(sketch, -25, -25, 50, 50)

    def test_plate_band_with_shared_tab_edges_is_a_selectable_region(self):
        sketch = self.sketch()
        self.tabbed_plate(sketch)
        sketch.MakeInternals = True
        self.doc.recompute()
        self.assertEqual(len(sketch.InternalShape.Faces), 6)
        bands = [(i, face) for i, face in enumerate(sketch.InternalShape.Faces) if len(face.Wires) == 2]
        self.assertEqual(len(bands), 1)
        index, face = bands[0]
        self.assertAlmostEqual(face.Area, 1100)
        pad = self.pad(sketch, ['InternalFace%d' % (index+1)])
        output = self.outputs(pad)[0]
        self.assertAlmostEqual(output.Shape.Volume, 11000)

    def test_recovered_plate_band_preserves_reference_when_inner_loop_changes(self):
        sketch = self.sketch()
        inner = self.tabbed_plate(sketch, inner_circle=True)
        radius = sketch.addConstraint(Sketcher.Constraint('Radius', inner, 20))
        sketch.MakeInternals = True
        self.doc.recompute()
        index = next(i for i, face in enumerate(sketch.InternalShape.Faces) if len(face.Wires) == 2)
        pad = self.pad(sketch, ['InternalFace%d' % (index+1)])
        output = self.outputs(pad)[0]
        keys = pad.ResultKeys
        sketch.setDatum(radius, 22)
        self.doc.recompute()
        self.valid(pad)
        self.valid(output)
        self.assertEqual(pad.ResultKeys, keys)
        self.assertAlmostEqual(output.Shape.Volume, (3600 - math.pi * 22**2) * 10, places=5)

    def whole_profile(self, sketch):
        import PartDesign.RegionPad
        return PartDesign.RegionPad.regions(sketch, whole_profile=True)

    def test_whole_profile_keeps_hole_when_outlines_share_edges(self):
        sketch = self.sketch()
        self.tabbed_plate(sketch)
        names = self.whole_profile(sketch)
        self.assertEqual(len(names), 5)  # band and four tabs; the inner square is a hole
        pad = self.pad(sketch, names)
        self.valid(pad)
        self.assertAlmostEqual(pad.Shape.Volume, (1100 + 4 * 60) * 10, places=5)

    def test_whole_profile_of_overlapping_outlines_fills_their_union(self):
        sketch = self.sketch()
        self.circle(sketch, r=5)
        self.circle(sketch, x=6, r=5)
        names = self.whole_profile(sketch)
        self.assertEqual(len(names), 3)
        pad = self.pad(sketch, names)
        self.valid(pad)
        lens = 2 * 25 * math.acos(0.6) - 3 * math.sqrt(64)
        self.assertAlmostEqual(pad.Shape.Volume, (2 * math.pi * 25 - lens) * 10, places=5)

    def test_whole_profile_keeps_island_inside_hole(self):
        sketch = self.sketch()
        self.rectangle(sketch, -10, -10, 20, 20)
        self.circle(sketch, r=6)
        self.circle(sketch, r=2)
        names = self.whole_profile(sketch)
        pad = self.pad(sketch, names)
        self.valid(pad)
        self.assertAlmostEqual(pad.Shape.Volume, (400 - math.pi * 36 + math.pi * 4) * 10, places=5)

    def target_pad(self, operation, sketch, base, length=3, reversed=True):
        pad = self.pad(sketch, length=length)
        pad.Operation = operation
        pad.BaseFeature = base
        pad.Reversed = reversed
        self.doc.recompute()
        return pad

    def test_remove_cuts_only_target(self):
        body, base = self.base()
        other, other_base = self.base()
        sketch = self.sketch()
        self.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        pad = self.target_pad('Remove', sketch, base)
        output = self.outputs(pad)[0]
        self.assertEqual(body.Tip, output)
        self.assertEqual(other.Tip, other_base)
        self.assertAlmostEqual(output.Shape.Volume, 500 - 12 * math.pi, places=6)
        self.assertAlmostEqual(other.Shape.Volume, 500)

    def test_remove_inside_transformed_target_part(self):
        part = self.doc.addObject('App::Part', 'Container')
        body, base = self.base(part)
        part.Placement.Base = App.Vector(100, 20, 30)
        sketch = self.sketch(body)
        self.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        pad = self.target_pad('Remove', sketch, base)
        output = self.outputs(pad)[0]
        self.assertAlmostEqual(output.Shape.Volume, 500 - 12 * math.pi, places=6)
        self.assertAlmostEqual(output.Shape.BoundBox.ZMax, 5, places=6)
        part.Placement.Base.x = 120
        self.doc.recompute()
        self.valid(output)
        self.assertAlmostEqual(output.Shape.Volume, 500 - 12 * math.pi, places=6)

    def test_remove_rejects_missing_or_detached_cut(self):
        body, base = self.base()
        sketch = self.sketch()
        self.circle(sketch, x=30)
        sketch.Placement.Base.z = 5
        pad = self.target_pad('Remove', sketch, base)
        self.assertTrue(pad.Shape.isNull())
        self.assertIn('cut material', pad.getStatusString())
        self.assertEqual(body.Tip, base)

    def test_remove_rejects_split_target(self):
        body, base = self.base()
        sketch = self.sketch()
        self.rectangle(sketch, -1, 4, 12, 2)  # a slot across the whole part
        sketch.Placement.Base.z = 5
        pad = self.target_pad('Remove', sketch, base, length=5)
        self.assertTrue(pad.Shape.isNull())
        self.assertIn('splits', pad.getStatusString())

    def test_intersect_keeps_only_overlap(self):
        body, base = self.base()
        sketch = self.sketch()
        self.circle(sketch, x=10, y=5, r=2)  # half of the circle lies over the part
        pad = self.target_pad('Intersect', sketch, base, length=10, reversed=False)
        output = self.outputs(pad)[0]
        self.assertEqual(body.Tip, output)
        self.assertAlmostEqual(output.Shape.Volume, 2 * math.pi * 5, places=6)

    def test_intersect_rejects_no_overlap(self):
        body, base = self.base()
        sketch = self.sketch()
        self.circle(sketch, x=30)
        pad = self.target_pad('Intersect', sketch, base, length=10, reversed=False)
        self.assertTrue(pad.Shape.isNull())
        self.assertIn('overlap', pad.getStatusString())

    def test_committed_add_can_switch_to_remove_keeping_result(self):
        body, base = self.base()
        sketch = self.sketch()
        self.circle(sketch, x=5, y=5, r=2)
        sketch.Placement.Base.z = 5
        pad = self.target_pad('Add', sketch, base, reversed=False)
        output = self.outputs(pad)[0]
        pad.Operation = 'Remove'
        pad.Reversed = True
        self.doc.recompute()
        self.assertFalse(pad.NeedsUpdate)
        self.assertEqual(self.outputs(pad), [output])
        self.assertAlmostEqual(output.Shape.Volume, 500 - 12 * math.pi, places=6)

    def test_removed_result_patterns_as_a_cut(self):
        body, base = self.base()
        sketch = self.sketch()
        self.circle(sketch, x=2.5, y=5, r=1)
        sketch.Placement.Base.z = 5
        pad = self.target_pad('Remove', sketch, base)
        output = self.outputs(pad)[0]
        axis = next(obj for obj in body.Origin.OriginFeatures if obj.Name.startswith('X_Axis'))
        pattern = body.newObject('PartDesign::LinearPattern', 'Pattern')
        pattern.Originals = [output]
        pattern.Direction = (axis, [''])
        pattern.Length = 5
        pattern.Occurrences = 2
        self.doc.recompute()
        # A second hole at x=7.5; an additive tool would leave the volume unchanged.
        self.valid(pattern)
        self.assertAlmostEqual(pattern.Shape.Volume, 500 - 2 * 3 * math.pi, places=5)
