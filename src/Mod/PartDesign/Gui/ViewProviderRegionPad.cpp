// SPDX-License-Identifier: LGPL-2.1-or-later
#include <Gui/Command.h>
#include <Gui/Application.h>
#include <Gui/CommandT.h>
#include <Gui/Selection/Selection.h>
#include <Mod/PartDesign/App/FeatureRegionPad.h>
#include <Mod/Sketcher/App/SketchObject.h>
#include "ViewProviderRegionPad.h"

using namespace PartDesignGui;
PROPERTY_SOURCE(PartDesignGui::ViewProviderRegionPad, PartDesignGui::ViewProviderPad)
PROPERTY_SOURCE(PartDesignGui::ViewProviderRegionPadResult, PartDesignGui::ViewProvider)

bool ViewProviderRegionPad::setEdit(int mode)
{
    if (mode == 0) {
        savedSelection = Gui::Selection().getSelectionEx();
        // A saved sketch may still carry the old cached region set. Refresh it
        // before constructing the picker, including when editing an existing Pad.
        auto pad = getObject<PartDesign::RegionPad>();
        if (auto sketch = dynamic_cast<Sketcher::SketchObject*>(pad->Profile.getValue())) {
            sketch->MakeInternals.setValue(true);
            sketch->recomputeFeature();
        }
    }
    bool result = ViewProviderPad::setEdit(mode);
    if (result && mode == 0) {
        Selectable.setValue(false);
    }
    return result;
}

void ViewProviderRegionPad::restoreSelection()
{
    Gui::Selection().clearSelection();
    for (const auto& selection : savedSelection) {
        auto object = selection.getObject();
        if (!object) {
            continue;
        }
        const auto& subs = selection.getSubNames();
        if (subs.empty()) {
            Gui::Selection().addSelection(object->getDocument()->getName(), object->getNameInDocument());
        }
        else {
            for (const auto& sub : subs) {
                Gui::Selection().addSelection(
                    object->getDocument()->getName(),
                    object->getNameInDocument(),
                    sub.c_str()
                );
            }
        }
    }
}

void ViewProviderRegionPad::unsetEdit(int mode)
{
    Selectable.setValue(true);
    ViewProviderPad::unsetEdit(mode);
}

ViewProviderRegionPadResult::ViewProviderRegionPadResult()
{
    sPixmap = "PartDesign_Pad.svg";
}

bool ViewProviderRegionPadResult::setEdit(int mode)
{
    if (mode != 0) {
        return ViewProvider::setEdit(mode);
    }
    auto output = getObject<PartDesign::RegionPadResult>();
    auto source = output ? output->Source.getValue() : nullptr;
    auto view = dynamic_cast<ViewProviderRegionPad*>(
        Gui::Application::Instance->getViewProvider(source)
    );
    return view && view->setEdit(mode);
}

void ViewProviderRegionPadResult::unsetEdit(int mode)
{
    auto output = getObject<PartDesign::RegionPadResult>();
    auto source = output ? output->Source.getValue() : nullptr;
    auto view = dynamic_cast<ViewProviderRegionPad*>(
        Gui::Application::Instance->getViewProvider(source)
    );
    if (mode == 0 && view) {
        view->unsetEdit(mode);
    }
    else {
        ViewProvider::unsetEdit(mode);
    }
}

bool ViewProviderRegionPadResult::doubleClicked()
{
    auto output = getObject<PartDesign::RegionPadResult>();
    auto source = output ? output->Source.getValue() : nullptr;
    if (!source) {
        return false;
    }
    getDocument()->openCommand("Edit region Pad");
    Gui::cmdSetEdit(source, 0);
    return true;
}

void ViewProviderRegionPadResult::setupContextMenu(QMenu* menu, QObject* receiver, const char* member)
{
    addDefaultAction(menu, QObject::tr("Edit shared Pad"));
    ViewProvider::setupContextMenu(menu, receiver, member);
}
