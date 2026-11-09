// SPDX-License-Identifier: LGPL-2.1-or-later
#ifndef PARTDESIGN_FEATURE_REGION_PAD_H
#define PARTDESIGN_FEATURE_REGION_PAD_H

#include "FeaturePad.h"
#include <boost/signals2/connection.hpp>

namespace PartDesign
{
// A body-independent producer. The existing Pad extrusion engine is shared,
// while explicit target selection replaces the legacy sketch-support fallback.
class PartDesignExport RegionPad: public Pad
{
    PROPERTY_HEADER_WITH_OVERRIDE(PartDesign::RegionPad);

public:
    RegionPad();
    App::PropertyEnumeration Operation;
    App::PropertyStringList RegionSignatures;
    App::PropertyStringList ResultKeys;
    App::PropertyStringList CommittedKeys;
    App::PropertyBool NeedsUpdate;

    short mustExecute() const override;
    void setupObject() override;
    App::DocumentObjectExecReturn* execute() override;
    Part::Feature* getBaseObject(bool silent = false) const override;
    Part::TopoShape getBaseTopoShape(bool silent = false) const override;
    void positionByPrevious() override;
    Part::TopoShape getTopoShapeVerifiedFace(
        bool silent = false,
        bool doFit = true,
        bool allowOpen = false,
        const App::DocumentObject* profile = nullptr,
        const std::vector<std::string>& subs = {}
    ) const override;
    Part::TopoShape getTopoShapeSupportFace() const override;
    Base::Vector3d getProfileNormal() const override;

    // Only call from a document transaction, outside recompute. Preflights all
    // removals before touching existing outputs. Recompute never changes objects.
    std::vector<App::DocumentObject*> updateParts();
    PyObject* getPyObject() override;
    const char* getViewProviderName() const override
    {
        return "PartDesignGui::ViewProviderRegionPad";
    }

protected:
    void onDocumentRestored() override;
    SingleSolidRuleMode singleSolidRuleMode() const override
    {
        return Disabled;
    }
    void getUpToFaceFromLinkSub(TopoShape&, const App::PropertyLinkSub&) const override;
    int getUpToShapeFromLinkSubList(TopoShape&, const App::PropertyLinkSubList&) const override;
    void getAxis(
        const App::DocumentObject*,
        const std::vector<std::string>&,
        Base::Vector3d&,
        Base::Vector3d&,
        ForbiddenAxis
    ) const override;

private:
    void observeContextPlacements();
    boost::signals2::scoped_connection contextChanges;
};

class PartDesignExport RegionPadResult: public FeatureAddSub
{
    PROPERTY_HEADER_WITH_OVERRIDE(PartDesign::RegionPadResult);

public:
    RegionPadResult();
    App::PropertyLink Source;
    App::PropertyString OutputKey;
    short mustExecute() const override;
    App::DocumentObjectExecReturn* execute() override;
    const char* getViewProviderName() const override
    {
        return "PartDesignGui::ViewProviderRegionPadResult";
    }
};
}  // namespace PartDesign
#endif
