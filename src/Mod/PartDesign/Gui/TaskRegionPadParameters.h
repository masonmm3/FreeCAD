// SPDX-License-Identifier: LGPL-2.1-or-later
#ifndef PARTDESIGN_GUI_TASK_REGION_PAD_H
#define PARTDESIGN_GUI_TASK_REGION_PAD_H
#include <Gui/Selection/Selection.h>
#include <map>
#include <QPointer>
#include "TaskFeatureParameters.h"

class QComboBox;
class QListWidget;
class QLabel;
class QToolButton;
class QTimer;
class QDialogButtonBox;

namespace PartDesignGui
{
class TaskPadParameters;
class TaskRegionPadParameters: public TaskFeatureParameters, public Gui::SelectionObserver
{
    Q_OBJECT
public:
    TaskRegionPadParameters(ViewProvider*, TaskPadParameters*);
    ~TaskRegionPadParameters() override;
    void apply() override;
    void finish(bool accepted);
    void cleanupOverlay();
    void showStatus();
    void setButtons(QDialogButtonBox* box)
    {
        standardButtons = box;
    }

private:
    void onSelectionChanged(const Gui::SelectionChanges&) override;
    void changeSource();
    void changeOperation();
    void selectAll(bool wholeProfile = false);
    void setRegions(const std::vector<std::string>&);
    void refreshRegions();
    void refreshPreview();
    void setPicking(bool);
    TaskPadParameters* extrusion;
    QComboBox* operation;
    QComboBox* source;
    QComboBox* target;
    QWidget* targetLabel;
    QListWidget* regions;
    QLabel* status;
    QToolButton* pick;
    QTimer* refresh;
    bool updating = false;
    bool regionSelectionEdited = false;
    std::string overlayName;
    std::string previewTarget;
    std::map<std::string, bool> visibility;
    QPointer<QDialogButtonBox> standardButtons;
};
}  // namespace PartDesignGui
#endif
