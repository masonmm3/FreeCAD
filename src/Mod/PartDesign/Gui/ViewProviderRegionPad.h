// SPDX-License-Identifier: LGPL-2.1-or-later
#ifndef PARTDESIGN_GUI_VIEW_REGION_PAD_H
#define PARTDESIGN_GUI_VIEW_REGION_PAD_H
#include "ViewProviderPad.h"
#include <Gui/Selection/SelectionObject.h>

namespace PartDesignGui
{
class ViewProviderRegionPad: public ViewProviderPad
{
    PROPERTY_HEADER_WITH_OVERRIDE(PartDesignGui::ViewProviderRegionPad);

public:
    bool setEdit(int mode) override;
    void unsetEdit(int mode) override;
    void restoreSelection();

private:
    std::vector<Gui::SelectionObject> savedSelection;
};

class ViewProviderRegionPadResult: public ViewProvider
{
    PROPERTY_HEADER_WITH_OVERRIDE(PartDesignGui::ViewProviderRegionPadResult);

public:
    ViewProviderRegionPadResult();
    bool setEdit(int mode) override;
    void unsetEdit(int mode) override;
    bool doubleClicked() override;
    void setupContextMenu(QMenu*, QObject*, const char*) override;
};
}  // namespace PartDesignGui
#endif
