// SPDX-License-Identifier: LGPL-2.1-or-later
#include <algorithm>
#include <cstdint>
#include <map>
#include <set>
#include <sstream>
#include <BRepGProp.hxx>
#include <GProp_GProps.hxx>
#include <Precision.hxx>
#include <Base/BoundBox.h>
#include <App/Document.h>
#include <App/GeoFeature.h>
#include <App/GeoFeatureGroupExtension.h>
#include <Base/Exception.h>
#include <Mod/Part/App/TopoShapeOpCode.h>
#include <Mod/Sketcher/App/SketchObject.h>
#include <Mod/Sketcher/App/GeometryFacade.h>
#include <Mod/Sketcher/App/ExternalGeometryFacade.h>
#include "Body.h"
#include "FeatureRegionPad.h"
#include "RegionPadPy.h"

using namespace PartDesign;
PROPERTY_SOURCE(PartDesign::RegionPad, PartDesign::Pad)
PROPERTY_SOURCE(PartDesign::RegionPadResult, PartDesign::FeatureAddSub)

namespace
{
// Appended values only: saved documents store the index.
const char* operations[] = {"New Part", "Add", "Remove", "Intersect", nullptr};
enum OperationIndex : long
{
    NewPart = 0,
    AddOp = 1,
    RemoveOp = 2,
    IntersectOp = 3
};
// Output key of the single result inside an existing target Body. Kept as "Add"
// for every target operation so documents saved before Remove/Intersect existed,
// and operation switches between them, keep their result feature.
const char* targetKey = "Add";

void toWorld(Part::TopoShape& shape, const App::DocumentObject* obj)
{
    if (auto geo = dynamic_cast<const App::GeoFeature*>(obj); geo && !shape.isNull()) {
        const auto parent = geo->globalPlacement() * geo->Placement.getValue().inverse();
        shape.transformShape(parent.toMatrix(), false);
    }
}

double measure(const Part::TopoShape& shape, bool volume = false)
{
    if (shape.isNull()) {
        return 0;
    }
    GProp_GProps props;
    if (volume) {
        BRepGProp::VolumeProperties(shape.getShape(), props);
    }
    else {
        BRepGProp::SurfaceProperties(shape.getShape(), props);
    }
    return std::abs(props.Mass());
}

std::string key(std::vector<std::string> names)
{
    std::sort(names.begin(), names.end());
    std::uint64_t hash = 14695981039346656037ULL;
    for (const auto& name : names) {
        for (unsigned char c : name) {
            hash = (hash ^ c) * 1099511628211ULL;
        }
        hash = (hash ^ 0xffU) * 1099511628211ULL;
    }
    std::ostringstream stream;
    stream << std::hex << hash;
    return stream.str();
}

struct SketchCurve
{
    std::string identity;
    Part::TopoShape shape;
    Base::BoundBox3d bounds;
};

// Region-defining sketch curves in world coordinates with their persistent
// identities. Built once per recompute rather than once per region edge.
std::vector<SketchCurve> regionCurves(const Sketcher::SketchObject* sketch)
{
    std::vector<SketchCurve> curves;
    const auto placement = sketch->globalPlacement().toMatrix();
    for (const auto geo : sketch->getCompleteGeometry()) {
        std::ostringstream identity;
        if (geo->hasExtension(Sketcher::ExternalGeometryExtension::getClassTypeId())) {
            auto facade = Sketcher::ExternalGeometryFacade::getFacade(geo);
            if (!facade->testFlag(Sketcher::ExternalGeometryExtension::Defining)) {
                continue;
            }
            identity << "external:" << facade->getRef() << ':' << facade->getId();
        }
        else {
            if (Sketcher::GeometryFacade::getConstruction(geo)) {
                continue;
            }
            identity << Sketcher::GeometryFacade::getId(geo);
        }
        if (geo->is<Part::GeomPoint>()) {
            continue;  // Points never bound a region.
        }
        Part::TopoShape curve(geo->toShape());
        curve.transformShape(placement, false);
        auto bounds = curve.getBoundBox();
        bounds.Enlarge(Precision::Confusion());
        curves.push_back({identity.str(), curve, bounds});
    }
    return curves;
}

std::string boundaryKey(
    const Part::TopoShape& face,
    const Sketcher::SketchObject* sketch,
    const std::vector<SketchCurve>& curves
)
{
    std::vector<std::string> edges {std::string("source:") + sketch->getNameInDocument()};
    for (const auto& edge : face.getSubTopoShapes(TopAbs_EDGE)) {
        bool found = false;
        const auto edgeBounds = edge.getBoundBox();
        for (const auto& curve : curves) {
            if (!curve.bounds.Intersect(edgeBounds)) {
                continue;
            }
            Part::TopoShape overlap;
            overlap.makeElementBoolean(Part::OpCodes::Common, {edge, curve.shape});
            GProp_GProps length;
            if (!overlap.isNull()) {
                BRepGProp::LinearProperties(overlap.getShape(), length);
            }
            if (std::abs(length.Mass()) > 1e-8) {
                std::ostringstream stream;
                stream << curve.identity << ':' << edge.getShape().Orientation();
                edges.push_back(stream.str());
                found = true;
            }
        }
        if (!found) {
            throw Base::ValueError("Region boundary could not be matched to persistent sketch geometry. Reselect regions.");
        }
    }
    return key(edges);
}

std::vector<std::string> sorted(std::vector<std::string> values)
{
    std::sort(values.begin(), values.end());
    return values;
}
}  // namespace

RegionPad::RegionPad()
{
    ADD_PROPERTY_TYPE(Operation, (0L), "Pad", App::Prop_None, "Create new parts or add to one target part");
    Operation.setEnums(operations);
    Profile.setScope(App::LinkScope::Global);
    BaseFeature.setScope(App::LinkScope::Global);
    UpToFace.setScope(App::LinkScope::Global);
    UpToFace2.setScope(App::LinkScope::Global);
    UpToShape.setScope(App::LinkScope::Global);
    UpToShape2.setScope(App::LinkScope::Global);
    ADD_PROPERTY_TYPE(
        RegionSignatures,
        (std::vector<std::string> {}),
        "Regions",
        App::Prop_Hidden,
        "Persistent boundary identities; clear only when explicitly reselecting regions"
    );
    ADD_PROPERTY_TYPE(
        ResultKeys,
        (std::vector<std::string> {}),
        "Outputs",
        App::Prop_ReadOnly,
        "Persistent result identity in solid order"
    );
    ADD_PROPERTY_TYPE(
        CommittedKeys,
        (std::vector<std::string> {}),
        "Outputs",
        App::Prop_Hidden,
        "Part identities accepted in the document"
    );
    ADD_PROPERTY_TYPE(
        NeedsUpdate,
        (false),
        "Outputs",
        App::Prop_ReadOnly,
        "Edit Pad and update parts to reconcile changed outputs"
    );
}

short RegionPad::mustExecute() const
{
    return Operation.isTouched() || RegionSignatures.isTouched() || CommittedKeys.isTouched()
        ? 1
        : Pad::mustExecute();
}

void RegionPad::observeContextPlacements()
{
    contextChanges.disconnect();
    contextChanges = getDocument()->signalChangedObject.connect(
        [this](const App::DocumentObject& object, const App::Property& prop) {
            if (isRestoring() || &object == this) {
                return;
            }
            const std::string name = prop.getName();
            if (name == "Group") {
                touch();
                return;
            }
            if (name != "Placement") {
                return;
            }
            std::vector<App::DocumentObject*> inputs {
                Profile.getValue(),
                ReferenceAxis.getValue(),
                getBaseObject(true),
                UpToFace.getValue(),
                UpToFace2.getValue()
            };
            for (auto ref : UpToShape.getValues()) {
                inputs.push_back(ref);
            }
            for (auto ref : UpToShape2.getValues()) {
                inputs.push_back(ref);
            }
            for (auto input : inputs) {
                for (auto parent = input; parent;
                     parent = App::GeoFeatureGroupExtension::getGroupOfObject(parent)) {
                    if (parent == &object) {
                        touch();
                        return;
                    }
                }
            }
        }
    );
}

void RegionPad::setupObject()
{
    Pad::setupObject();
    observeContextPlacements();
}

void RegionPad::onDocumentRestored()
{
    Pad::onDocumentRestored();
    observeContextPlacements();
}

Part::Feature* RegionPad::getBaseObject(bool silent) const
{
    return Operation.getValue() >= AddOp ? Feature::getBaseObject(silent) : nullptr;
}

Part::TopoShape RegionPad::getBaseTopoShape(bool silent) const
{
    auto shape = Feature::getBaseTopoShape(silent);
    toWorld(shape, getBaseObject(true));
    return shape;
}

void RegionPad::positionByPrevious()
{
    auto geo = dynamic_cast<App::GeoFeature*>(getBaseObject(true));
    if (!geo) {
        geo = dynamic_cast<App::GeoFeature*>(Profile.getValue());
    }
    if (geo) {
        Placement.setValue(geo->globalPlacement());
    }
}

TopoShape RegionPad::getTopoShapeVerifiedFace(
    bool silent,
    bool doFit,
    bool allowOpen,
    const App::DocumentObject* profile,
    const std::vector<std::string>& subs
) const
{
    auto shape = ProfileBased::getTopoShapeVerifiedFace(silent, doFit, allowOpen, profile, subs);
    toWorld(shape, profile ? profile : Profile.getValue());
    return shape;
}

TopoShape RegionPad::getTopoShapeSupportFace() const
{
    auto shape = ProfileBased::getTopoShapeSupportFace();
    toWorld(shape, Profile.getValue());
    return shape;
}

void RegionPad::getAxis(
    const App::DocumentObject* reference,
    const std::vector<std::string>& names,
    Base::Vector3d& base,
    Base::Vector3d& direction,
    ForbiddenAxis check
) const
{
    ProfileBased::getAxis(reference, names, base, direction, ForbiddenAxis::NoCheck);
    if (auto geo = dynamic_cast<const App::GeoFeature*>(reference)) {
        const auto parent = geo->globalPlacement() * geo->Placement.getValue().inverse();
        parent.multVec(base, base);
        parent.getRotation().multVec(direction, direction);
    }
    if (check == ForbiddenAxis::NotPerpendicularWithNormal
        && std::abs(direction.Dot(getProfileNormal())) < 1e-10) {
        throw Base::ValueError("The reference direction is perpendicular to the sketch normal.");
    }
}

Base::Vector3d RegionPad::getProfileNormal() const
{
    auto source = dynamic_cast<App::GeoFeature*>(Profile.getValue());
    if (!source) {
        throw Base::ValueError("Choose a sketch for Pad regions.");
    }
    Base::Vector3d normal;
    source->globalPlacement().getRotation().multVec(Base::Vector3d(0, 0, 1), normal);
    return normal;
}

void RegionPad::getUpToFaceFromLinkSub(TopoShape& shape, const App::PropertyLinkSub& link) const
{
    ProfileBased::getUpToFaceFromLinkSub(shape, link);
    toWorld(shape, link.getValue());
}

int RegionPad::getUpToShapeFromLinkSubList(TopoShape& shape, const App::PropertyLinkSubList& link) const
{
    std::vector<TopoShape> faces;
    for (const auto& item : link.getSubListValues()) {
        App::PropertyLinkSubList one;
        one.setValue(item.first, item.second);
        TopoShape part;
        ProfileBased::getUpToShapeFromLinkSubList(part, one);
        toWorld(part, item.first);
        faces.push_back(part);
    }
    if (faces.empty()) {
        return 0;
    }
    shape.makeElementCompound(faces);
    return shape.countSubShapes(TopAbs_FACE);
}

App::DocumentObjectExecReturn* RegionPad::execute()
{
    try {
        if (!Profile.getValue() || Profile.getSubValues().empty()) {
            if (CommittedKeys.getValues().empty()) {
                Shape.setValue(TopoShape());
                AddSubShape.setValue(TopoShape());
                ResultKeys.setValues(std::vector<std::string> {});
                return App::DocumentObject::StdReturn;
            }
            throw Base::ValueError("Select at least one closed sketch region.");
        }
        if (isInInListRecursive(Profile.getValue())) {
            throw Base::ValueError("The selected sketch depends on this Pad and would create a cycle.");
        }
        auto sketch = dynamic_cast<Sketcher::SketchObject*>(Profile.getValue());
        if (!sketch) {
            throw Base::ValueError("Choose one source sketch for region Pad.");
        }
        auto faces = getTopoShapeVerifiedFace().getSubTopoShapes(TopAbs_FACE);
        std::vector<std::string> signatures;
        const auto curves = regionCurves(sketch);
        for (const auto& face : faces) {
            signatures.push_back(boundaryKey(face, sketch, curves));
        }
        if (!RegionSignatures.getValues().empty()
            && sorted(signatures) != sorted(RegionSignatures.getValues())) {
            throw Base::ValueError(
                "Selected regions changed or became ambiguous. Edit Pad and reselect regions."
            );
        }
        if (RegionSignatures.getValues().empty()) {
            RegionSignatures.setValues(signatures);
        }
        const long operation = Operation.getValue();
        // The producer keeps Pad semantics for every operation: native extrusion
        // code negates reference-axis directions for subtractive features (the
        // Pocket convention), which would flip Remove once the panel writes its
        // direction reference. Only the result feature is subtractive.
        addSubType = Additive;
        double oldVolume = 0;
        if (operation >= AddOp) {
            auto base = getBaseObject();
            if (!Body::findBodyOf(base) || isInInListRecursive(base)) {
                throw Base::ValueError(
                    "Choose an existing target part that does not depend on this Pad."
                );
            }
            oldVolume = measure(getBaseTopoShape(), true);
        }
        else if (
            std::string(Type.getValueAsString()) == "UpToFirst"
            || std::string(Type.getValueAsString()) == "UpToLast"
            || (std::string(SideType.getValueAsString()) == "Two sides"
                && (std::string(Type2.getValueAsString()) == "UpToFirst"
                    || std::string(Type2.getValueAsString()) == "UpToLast"))
        ) {
            throw Base::ValueError("New Part needs an explicit up-to face/shape or a dimension.");
        }
        // Add reuses the native fuse. Remove and Intersect keep every solid of the
        // boolean so a split or empty result is reported instead of being reduced
        // to one solid.
        auto options = ExtrudeOptions(ExtrudeOption::MakeFace);
        if (operation <= AddOp) {
            options |= ExtrudeOption::MakeFuse;
        }
        auto ret = buildExtrusion(options);
        if (ret != App::DocumentObject::StdReturn) {
            Shape.setValue(TopoShape());
            ResultKeys.setValues(std::vector<std::string> {});
            return ret;
        }
        if (operation >= RemoveOp) {
            TopoShape combined(0, getDocument()->getStringHasher());
            combined.makeElementBoolean(
                operation == RemoveOp ? Part::OpCodes::Cut : Part::OpCodes::Common,
                // Same feature-local frame the native fuse uses for Add.
                {getBaseTopoShape().moved(getLocation().Inverted()), AddSubShape.getShape()},
                nullptr,
                FuzzyTolerance.getValue()
            );
            combined = refineShapeIfActive(combined);
            Shape.setValue(combined);
        }
        const auto& result = Shape.getShape();
        auto solids = result.getSubTopoShapes(TopAbs_SOLID);
        const double tolerance = std::max(1e-7, oldVolume * 1e-10);
        if (operation == RemoveOp && solids.empty()) {
            throw Base::ValueError("Remove would delete the whole target part.");
        }
        if (operation == IntersectOp && solids.empty()) {
            throw Base::ValueError("The extrusion does not overlap the target part.");
        }
        if (solids.empty() || !result.isValid()) {
            throw Base::ValueError("Selected regions did not produce valid solid parts.");
        }
        std::vector<std::string> keys;
        if (operation >= AddOp) {
            const double volume = measure(result, true);
            if (operation == AddOp
                && (solids.size() != 1 || volume <= oldVolume + tolerance)) {
                throw Base::ValueError("Add must add material to one connected target part. Use New Part for a detached result.");
            }
            if (operation == RemoveOp && volume >= oldVolume - tolerance) {
                throw Base::ValueError("Remove must cut material from the target part.");
            }
            if (operation == IntersectOp && volume >= oldVolume - tolerance) {
                throw Base::ValueError("Intersect keeps the whole target part; choose regions that trim it.");
            }
            if (solids.size() != 1) {
                throw Base::ValueError(
                    "The result splits the target into separate pieces. Use separate operations or New Part."
                );
            }
            keys.push_back(targetKey);
        }
        else {
            for (const auto& solid : solids) {
                std::vector<std::string> members;
                auto solidBounds = solid.getBoundBox();
                solidBounds.Enlarge(Precision::Confusion());
                for (std::size_t i = 0; i < faces.size(); ++i) {
                    if (!solidBounds.Intersect(faces[i].getBoundBox())) {
                        continue;
                    }
                    TopoShape overlap;
                    overlap.makeElementBoolean(Part::OpCodes::Common, {solid, faces[i]});
                    if (measure(overlap) > std::max(1e-10, measure(faces[i]) * 1e-8)) {
                        members.push_back(signatures[i]);
                    }
                }
                if (members.empty()) {
                    throw Base::ValueError(
                        "Could not identify a part's source regions. Reselect the regions."
                    );
                }
                keys.push_back(key(members));
            }
        }
        if (std::set<std::string>(keys.begin(), keys.end()).size() != keys.size()) {
            throw Base::ValueError(
                "Part identity is ambiguous. Use separate Pad operations for these regions."
            );
        }
        ResultKeys.setValues(keys);
        NeedsUpdate.setValue(sorted(keys) != sorted(CommittedKeys.getValues()));
        return App::DocumentObject::StdReturn;
    }
    catch (const Base::Exception& error) {
        Shape.setValue(TopoShape());
        ResultKeys.setValues(std::vector<std::string> {});
        std::string message = error.what();
        if (message.find("Sub shape not found") != std::string::npos) {
            message += ". Edit Pad and reselect the missing or changed regions.";
        }
        return new App::DocumentObjectExecReturn(message);
    }
    catch (const Standard_Failure& error) {
        Shape.setValue(TopoShape());
        ResultKeys.setValues(std::vector<std::string> {});
        return new App::DocumentObjectExecReturn(error.GetMessageString());
    }
}

std::vector<App::DocumentObject*> RegionPad::updateParts()
{
    if (!isValid() || Shape.getShape().isNull()) {
        throw Base::ValueError("Fix the Pad preview before updating parts.");
    }
    auto doc = getDocument();
    std::map<std::string, RegionPadResult*> existing;
    for (auto obj : doc->getObjects()) {
        auto result = dynamic_cast<RegionPadResult*>(obj);
        if (result && result->Source.getValue() == this) {
            existing[result->OutputKey.getValue()] = result;
        }
    }
    auto wanted = ResultKeys.getValues();
    auto target = Operation.getValue() >= AddOp ? Body::findBodyOf(getBaseObject()) : nullptr;
    for (const auto& entry : existing) {
        auto result = entry.second;
        auto body = Body::findBodyOf(result);
        if (std::find(wanted.begin(), wanted.end(), entry.first) != wanted.end()
            && (!target || target == body)) {
            continue;
        }
        for (auto consumer : result->getInList()) {
            if (consumer != body) {
                throw Base::ValueError("An output has downstream dependencies. Remove or reassign them before changing parts.");
            }
        }
        if (body && entry.first != targetKey) {
            for (auto member : body->Group.getValues()) {
                if (member != result) {
                    throw Base::ValueError("An output Body contains other features. Preserve them before changing parts.");
                }
            }
        }
    }
    if (target) {
        auto tip = target->Tip.getValue();
        bool ownsTip = false;
        for (const auto& entry : existing) {
            ownsTip |= Body::findBodyOf(entry.second) == target
                && entry.second->BaseFeature.getValue() == getBaseObject();
        }
        if (!ownsTip && tip != getBaseObject()) {
            throw Base::ValueError("The target history changed. Select the intended target again.");
        }
    }
    for (auto it = existing.begin(); it != existing.end();) {
        auto result = it->second;
        auto body = Body::findBodyOf(result);
        if (std::find(wanted.begin(), wanted.end(), it->first) == wanted.end()
            || (target && target != body)) {
            const auto bodyName = body ? std::string(body->getNameInDocument()) : "";
            if (body) {
                body->removeObject(result);
            }
            doc->removeObject(result->getNameInDocument());
            if (body && body != target && it->first != targetKey && body->Group.getValues().empty()) {
                doc->removeObject(bodyName.c_str());
            }
            it = existing.erase(it);
        }
        else {
            ++it;
        }
    }
    std::vector<App::DocumentObject*> outputs;
    for (const auto& name : wanted) {
        auto found = existing.find(name);
        auto result = found == existing.end() ? nullptr : found->second;
        if (!result) {
            auto body = target;
            if (!body) {
                body = static_cast<Body*>(doc->addObject("PartDesign::Body", "Part"));
                body->AllowCompound.setValue(false);
            }
            result = static_cast<RegionPadResult*>(
                doc->addObject("PartDesign::RegionPadResult", "PadResult")
            );
            result->Source.setValue(this);
            result->OutputKey.setValue(name);
            body->addObject(result);
        }
        outputs.push_back(result);
    }
    CommittedKeys.setValues(wanted);
    NeedsUpdate.setValue(false);
    return outputs;
}

PyObject* RegionPad::getPyObject()
{
    if (PythonObject.is(Py::_None())) {
        PythonObject = Py::Object(new RegionPadPy(this), true);
    }
    return Py::new_reference_to(PythonObject);
}

RegionPadResult::RegionPadResult()
{
    ADD_PROPERTY_TYPE(Source, (nullptr), "Pad", App::Prop_None, "Shared region Pad operation");
    Source.setScope(App::LinkScope::Global);
    ADD_PROPERTY_TYPE(OutputKey, (""), "Pad", App::Prop_ReadOnly, "Persistent part identity");
}

short RegionPadResult::mustExecute() const
{
    return Source.isTouched() || OutputKey.isTouched() ? 1 : FeatureAddSub::mustExecute();
}

App::DocumentObjectExecReturn* RegionPadResult::execute()
{
    auto source = dynamic_cast<RegionPad*>(Source.getValue());
    if (!source || !source->isValid() || source->Shape.getShape().isNull()) {
        return new App::DocumentObjectExecReturn(
            "The source Pad is invalid. Edit Pad to repair its regions or settings."
        );
    }
    if (source->NeedsUpdate.getValue()) {
        return new App::DocumentObjectExecReturn("Part outputs changed; edit Pad to update parts.");
    }
    const auto& keys = source->ResultKeys.getValues();
    auto it = std::find(keys.begin(), keys.end(), OutputKey.getValue());
    if (it == keys.end()) {
        return new App::DocumentObjectExecReturn("Part output is missing. Edit Pad to update parts.");
    }
    auto shape = source->Shape.getShape().getSubTopoShape(
        TopAbs_SOLID,
        static_cast<int>(it - keys.begin()) + 1
    );
    const long operation = source->Operation.getValue();
    // Patterns and mirrors replay AddSubShape as an additive or subtractive tool.
    // Intersect has no such tool, so it exposes none rather than a wrong one.
    addSubType = operation == RemoveOp ? Subtractive : Additive;
    auto tool = operation == IntersectOp ? TopoShape()
        : operation >= AddOp             ? source->AddSubShape.getShape().moved(source->getLocation())
                                         : shape;
    if (auto body = getFeatureBody(); body && operation >= AddOp) {
        auto inverse = body->globalPlacement().inverse().toMatrix();
        shape.transformShape(inverse, false);
        if (!tool.isNull()) {
            tool.transformShape(inverse, false);
        }
    }
    Base::Placement placement;
    placement.fromMatrix(shape.getTransform());
    Placement.setValue(placement);
    // Native patterns transform additive tools by the feature placement, so
    // AddSubShape must be in the feature's local coordinate system.
    if (!tool.isNull()) {
        tool.transformShape(placement.inverse().toMatrix(), false);
    }
    Shape.setValue(shape);
    AddSubShape.setValue(tool);
    return App::DocumentObject::StdReturn;
}
