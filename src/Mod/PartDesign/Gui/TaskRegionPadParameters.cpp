// SPDX-License-Identifier: LGPL-2.1-or-later
#include <QComboBox>
#include <QDialogButtonBox>
#include <algorithm>
#include <sstream>
#include <QFormLayout>
#include <QHBoxLayout>
#include <QGridLayout>
#include <QLabel>
#include <QListWidget>
#include <QPushButton>
#include <QSignalBlocker>
#include <QTimer>
#include <QToolButton>
#include <QVBoxLayout>
#include <BRepClass_FaceClassifier.hxx>
#include <TopoDS.hxx>
#include <gp_Pnt.hxx>
#include <Inventor/events/SoMouseButtonEvent.h>
#include <Inventor/nodes/SoEventCallback.h>
#include <App/Document.h>
#include <Gui/Application.h>
#include <Gui/Command.h>
#include <Gui/Control.h>
#include <Gui/Document.h>
#include <Gui/View3DInventor.h>
#include <Gui/View3DInventorViewer.h>
#include <Gui/Selection/SelectionObject.h>
#include <Mod/PartDesign/App/Body.h>
#include <Mod/PartDesign/App/FeatureRegionPad.h>
#include <Mod/Sketcher/App/SketchObject.h>
#include <Mod/Part/Gui/ViewProvider.h>
#include "TaskRegionPadParameters.h"
#include "TaskPadParameters.h"
#include "ViewProviderRegionPad.h"

using namespace PartDesignGui;

TaskRegionPadParameters::TaskRegionPadParameters(ViewProvider* view, TaskPadParameters* params)
    : TaskFeatureParameters(view, nullptr, "PartDesign_Pad", tr("Operation and regions"))
    , Gui::SelectionObserver(false)
    , extrusion(params)
{
    auto pad = getObject<PartDesign::RegionPad>();
    auto doc = pad->getDocument();
    auto content = new QWidget;
    auto layout = new QVBoxLayout(content);
    auto form = new QFormLayout;
    operation = new QComboBox;
    operation->setObjectName(QStringLiteral("regionPadOperation"));
    operation->addItems({tr("New Part"), tr("Add"), tr("Remove"), tr("Intersect")});
    operation->setCurrentIndex(pad->Operation.getValue());
    form->addRow(tr("Operation"), operation);
    source = new QComboBox;
    source->setObjectName(QStringLiteral("regionPadSketch"));
    target = new QComboBox;
    target->setObjectName(QStringLiteral("regionPadTarget"));
    target->addItem(tr("Choose target part"), QString());
    for (auto obj : doc->getObjects()) {
        if (auto viewProvider = Gui::Application::Instance->getViewProvider(obj)) {
            visibility[obj->getNameInDocument()] = viewProvider->isShow();
        }
        if (auto sketch = dynamic_cast<Sketcher::SketchObject*>(obj)) {
            source->addItem(
                QString::fromUtf8(sketch->Label.getValue()),
                QString::fromUtf8(sketch->getNameInDocument())
            );
            if (sketch == pad->Profile.getValue()) {
                source->setCurrentIndex(source->count() - 1);
            }
        }
        if (auto body = dynamic_cast<PartDesign::Body*>(obj)) {
            auto tip = dynamic_cast<Part::Feature*>(body->Tip.getValue());
            if (pad->getBaseObject(true)
                && PartDesign::Body::findBodyOf(pad->getBaseObject(true)) == body) {
                tip = pad->getBaseObject(true);
            }
            auto owned = dynamic_cast<PartDesign::RegionPadResult*>(tip);
            if (owned && owned->Source.getValue() == pad) {
                tip = pad->getBaseObject(true);
            }
            if (tip && !pad->isInInListRecursive(tip) && !tip->Shape.getShape().isNull()
                && tip->Shape.getShape().hasSubShape(TopAbs_SOLID)) {
                target->addItem(
                    QString::fromUtf8(body->Label.getValue()),
                    QString::fromUtf8(tip->getNameInDocument())
                );
                if (tip == pad->getBaseObject(true)) {
                    target->setCurrentIndex(target->count() - 1);
                }
            }
        }
    }
    form->addRow(tr("Sketch"), source);
    form->addRow(tr("Target part"), target);
    targetLabel = form->labelForField(target);
    layout->addLayout(form);
    pick = new QToolButton;
    pick->setText(tr("Pick regions"));
    pick->setObjectName(QStringLiteral("regionPadPick"));
    pick->setCheckable(true);
    pick->setToolTip(tr("Click enclosed sketch areas to add or remove them. No Ctrl key is needed."));
    layout->addWidget(pick);
    regions = new QListWidget;
    regions->setObjectName(QStringLiteral("regionPadRegions"));
    regions->setSelectionMode(QAbstractItemView::ExtendedSelection);
    regions->setMaximumHeight(96);
    layout->addWidget(regions);
    auto buttons = new QGridLayout;
    int buttonIndex = 0;
    for (const auto& text : {tr("All"), tr("Profile"), tr("Remove"), tr("Clear")}) {
        auto button = new QPushButton(text);
        buttons->addWidget(button, buttonIndex / 2, buttonIndex % 2);
        ++buttonIndex;
        if (text == tr("All")) {
            button->setToolTip(tr("Select every bounded region, including regions inside holes."));
        }
        if (text == tr("Profile")) {
            button->setToolTip(tr("Select the sketch's filled profile, preserving holes."));
        }
        if (text == tr("All")) {
            connect(button, &QPushButton::clicked, this, [this] { selectAll(); });
        }
        else if (text == tr("Profile")) {
            connect(button, &QPushButton::clicked, this, [this] { selectAll(true); });
        }
        else if (text == tr("Clear")) {
            connect(button, &QPushButton::clicked, this, [this] { setRegions({}); });
        }
        else {
            connect(button, &QPushButton::clicked, this, [this] {
                std::vector<std::string> selected;
                for (int i = 0; i < regions->count(); ++i) {
                    if (!regions->item(i)->isSelected()) {
                        selected.push_back(
                            regions->item(i)->data(Qt::UserRole).toString().toStdString()
                        );
                    }
                }
                setRegions(selected);
            });
        }
    }
    layout->addLayout(buttons);
    status = new QLabel;
    status->setObjectName(QStringLiteral("regionPadStatus"));
    status->setWordWrap(true);
    layout->addWidget(status);
    groupLayout()->addWidget(content);
    refresh = new QTimer(this);
    refresh->setSingleShot(true);
    refresh->setInterval(60);
    connect(refresh, &QTimer::timeout, this, &TaskRegionPadParameters::refreshPreview);
    connect(source, qOverload<int>(&QComboBox::currentIndexChanged), this, [this] { changeSource(); });
    connect(target, qOverload<int>(&QComboBox::currentIndexChanged), this, [this] {
        changeOperation();
    });
    connect(operation, qOverload<int>(&QComboBox::currentIndexChanged), this, [this] {
        changeOperation();
    });
    connect(pick, &QToolButton::toggled, this, &TaskRegionPadParameters::setPicking);
    connect(extrusion, &TaskExtrudeParameters::referenceSelectionChanged, this, [this](bool active) {
        if (active) {
            pick->setChecked(false);
        }
    });
    attachSelection();
    target->setEnabled(pad->Operation.getValue() >= 1);
    target->setVisible(pad->Operation.getValue() >= 1);
    targetLabel->setVisible(pad->Operation.getValue() >= 1);
    refreshRegions();
    pick->setChecked(true);
    refresh->start();
    // Length/end-condition changes come from the existing native extrusion panel.
    auto timer = new QTimer(this);
    connect(timer, &QTimer::timeout, this, &TaskRegionPadParameters::showStatus);
    timer->start(150);
}

TaskRegionPadParameters::~TaskRegionPadParameters()
{
    setClickCallback(false);
    detachSelection();
}

void TaskRegionPadParameters::setPicking(bool enabled)
{
    pick->setText(enabled ? tr("Picking regions…") : tr("Pick regions"));
    setClickCallback(enabled);
    if (enabled) {
        extrusion->setSelectionMode(TaskExtrudeParameters::None);
        if (auto pad = getObject<PartDesign::RegionPad>()) {
            if (auto provider = Gui::Application::Instance->getViewProvider(pad->Profile.getValue())) {
                provider->show();
            }
        }
    }
}

void TaskRegionPadParameters::changeSource()
{
    regionSelectionEdited = true;
    auto pad = getObject<PartDesign::RegionPad>();
    auto sketch = dynamic_cast<Sketcher::SketchObject*>(
        getAppDocument()->getObject(source->currentData().toString().toUtf8())
    );
    if (!sketch) {
        return;
    }
    sketch->MakeInternals.setValue(true);
    pad->Profile.setValue(sketch, std::vector<std::string> {});
    pad->RegionSignatures.setValues(std::vector<std::string> {});
    getAppDocument()->recompute();
    refreshRegions();
    pick->setChecked(true);
    refresh->start();
}

void TaskRegionPadParameters::changeOperation()
{
    auto pad = getObject<PartDesign::RegionPad>();
    pad->Operation.setValue(static_cast<long>(operation->currentIndex()));
    target->setEnabled(operation->currentIndex() >= 1);
    target->setVisible(operation->currentIndex() >= 1);
    targetLabel->setVisible(operation->currentIndex() >= 1);
    auto name = target->currentData().toString().toUtf8();
    pad->BaseFeature.setValue(
        operation->currentIndex() >= 1 ? getAppDocument()->getObject(name) : nullptr
    );
    refresh->start();
}

void TaskRegionPadParameters::selectAll(bool wholeProfile)
{
    regionSelectionEdited = true;
    // The same entry helper is used by command defaults and by the Profile button.
    auto pad = getObject<PartDesign::RegionPad>();
    auto sketch = pad->Profile.getValue();
    if (!sketch) {
        return;
    }
    std::ostringstream command;
    command << "import PartDesign.RegionPad; " << Gui::Command::getObjectCmd(pad)
            << ".RegionSignatures = []; " << Gui::Command::getObjectCmd(pad) << ".Profile = ("
            << Gui::Command::getObjectCmd(sketch) << ", PartDesign.RegionPad.regions("
            << Gui::Command::getObjectCmd(sketch)
            << ", whole_profile=" << (wholeProfile ? "True" : "False") << "))";
    Gui::Command::doCommand(Gui::Command::App, "%s", command.str().c_str());
    refreshRegions();
    refresh->start();
}

void TaskRegionPadParameters::setRegions(const std::vector<std::string>& names)
{
    regionSelectionEdited = true;
    auto pad = getObject<PartDesign::RegionPad>();
    pad->RegionSignatures.setValues(std::vector<std::string> {});
    pad->Profile.setValue(pad->Profile.getValue(), names);
    refreshRegions();
    refresh->start();
}

void TaskRegionPadParameters::refreshRegions()
{
    regions->clear();
    auto pad = getObject<PartDesign::RegionPad>();
    // A saved name can outlive its face after the sketch is edited; flag it so the
    // user knows to reselect instead of seeing a plausible-looking region entry.
    int faceCount = 0;
    if (auto sketch = dynamic_cast<Sketcher::SketchObject*>(pad->Profile.getValue())) {
        faceCount = static_cast<int>(sketch->InternalShape.getShape().countSubShapes(TopAbs_FACE));
    }
    for (const auto& name : pad->Profile.getSubValues()) {
        int index = 0;
        if (name.compare(0, 12, "InternalFace") == 0) {
            try {
                index = std::stoi(name.substr(12));
            }
            catch (const std::exception&) {
                index = 0;
            }
        }
        const auto label = index > 0 && index <= faceCount
            ? tr("Region %1").arg(index)
            : tr("Missing region: %1").arg(QString::fromStdString(name));
        auto item = new QListWidgetItem(label, regions);
        item->setData(Qt::UserRole, QString::fromStdString(name));
    }
}

std::string TaskRegionPadParameters::regionAt(const Base::Vector3d& globalPoint) const
{
    auto pad = getObject<PartDesign::RegionPad>();
    auto sketch = pad ? dynamic_cast<Sketcher::SketchObject*>(pad->Profile.getValue()) : nullptr;
    if (!sketch) {
        return {};
    }
    Base::Vector3d local;
    sketch->globalPlacement().inverse().multVec(globalPoint, local);
    // Selection points are rounded to float; accept only points on the sketch plane.
    if (std::abs(local.z) > 1e-4) {
        return {};
    }
    const gp_Pnt point(local.x, local.y, 0.0);
    int index = 0;
    for (const auto& face : sketch->InternalShape.getShape().getSubTopoShapes(TopAbs_FACE)) {
        ++index;
        BRepClass_FaceClassifier classifier(TopoDS::Face(face.getShape()), point, 1e-6);
        if (classifier.State() == TopAbs_IN) {
            return "InternalFace" + std::to_string(index);
        }
    }
    return {};
}

void TaskRegionPadParameters::onSelectionChanged(const Gui::SelectionChanges& event)
{
    if (updating || !pick->isChecked() || event.Type != Gui::SelectionChanges::AddSelection) {
        return;
    }
    if (swallowSelection) {
        // The press of this click already toggled its region.
        swallowSelection = false;
        updating = true;
        Gui::Selection().clearSelection();
        updating = false;
        return;
    }
    auto pad = getObject<PartDesign::RegionPad>();
    const auto selection = Gui::Selection().getSelectionEx();
    if (selection.empty()) {
        return;
    }
    const auto& last = selection.back();
    std::vector<std::string> picked;
    if (last.getObject() == pad->Profile.getValue()) {
        picked = last.getSubNames();
    }
    else if (auto region = regionAt(Base::Vector3d(event.x, event.y, event.z)); !region.empty()) {
        // A sketch drawn on a part face is coplanar with that face, and the face can
        // win the viewport pick. While picking, sketch regions take precedence.
        picked.push_back(region);
    }
    else {
        return;
    }
    toggleRegions(picked);
}

bool TaskRegionPadParameters::toggleRegions(const std::vector<std::string>& picked)
{
    auto pad = getObject<PartDesign::RegionPad>();
    auto names = pad->Profile.getSubValues();
    bool changed = false;
    for (const auto& sub : picked) {
        if (sub.compare(0, 12, "InternalFace") != 0) {
            continue;
        }
        auto it = std::find(names.begin(), names.end(), sub);
        if (it == names.end()) {
            names.push_back(sub);
        }
        else {
            names.erase(it);
        }
        changed = true;
    }
    if (changed) {
        updating = true;
        Gui::Selection().clearSelection();
        updating = false;
        setRegions(names);
    }
    return changed;
}

// Viewport clicks while picking. A sketch drawn on a part face is coplanar with
// that face (and with the tool preview), so which object the viewport pick
// reports varies from pixel to pixel: sometimes the face, sometimes an
// unselectable node, sometimes a preselection that never becomes a selection.
// Resolve the click against the sketch plane on button press instead, which
// the selection node always passes through, and swallow the selection the
// matching release produces.
void TaskRegionPadParameters::regionClickCallback(void* data, SoEventCallback* node)
{
    auto self = static_cast<TaskRegionPadParameters*>(data);
    const auto event = static_cast<const SoMouseButtonEvent*>(node->getEvent());
    if (event->getButton() != SoMouseButtonEvent::BUTTON1
        || event->getState() != SoButtonEvent::DOWN || !self->pick->isChecked()) {
        return;
    }
    self->swallowSelection = false;
    if (event->wasCtrlDown() || event->wasShiftDown() || event->wasAltDown()) {
        return;  // Modified clicks keep their usual meaning.
    }
    auto pad = self->getObject<PartDesign::RegionPad>();
    auto sketch = pad ? dynamic_cast<App::GeoFeature*>(pad->Profile.getValue()) : nullptr;
    auto viewer = static_cast<Gui::View3DInventorViewer*>(node->getUserData());
    if (!sketch || !viewer) {
        return;
    }
    SbVec3f rayStart, rayEnd;
    viewer->projectPointToLine(event->getPosition(), rayStart, rayEnd);
    const auto placement = sketch->globalPlacement();
    const Base::Vector3d origin = placement.getPosition();
    Base::Vector3d normal;
    placement.getRotation().multVec(Base::Vector3d(0, 0, 1), normal);
    const Base::Vector3d start(rayStart[0], rayStart[1], rayStart[2]);
    const Base::Vector3d direction = Base::Vector3d(rayEnd[0], rayEnd[1], rayEnd[2]) - start;
    const double denominator = direction * normal;
    if (std::abs(denominator) < 1e-12) {
        return;  // Looking along the sketch plane.
    }
    const auto hit = start + direction * (((origin - start) * normal) / denominator);
    if (auto region = self->regionAt(hit); !region.empty() && self->toggleRegions({region})) {
        self->swallowSelection = true;
        node->setHandled();
    }
}

void TaskRegionPadParameters::setClickCallback(bool enabled)
{
    if (clickViewer) {
        clickViewer->removeEventCallback(
            SoMouseButtonEvent::getClassTypeId(),
            regionClickCallback,
            this
        );
        clickViewer = nullptr;
    }
    if (!enabled) {
        return;
    }
    auto document = Gui::Application::Instance->getDocument(getAppDocument());
    auto view = document ? dynamic_cast<Gui::View3DInventor*>(document->getActiveView()) : nullptr;
    if (view) {
        clickViewer = view->getViewer();
        clickViewer->addEventCallback(SoMouseButtonEvent::getClassTypeId(), regionClickCallback, this);
    }
}

void TaskRegionPadParameters::cleanupOverlay()
{
    if (!overlayName.empty() && getAppDocument() && getAppDocument()->getObject(overlayName.c_str())) {
        getAppDocument()->removeObject(overlayName.c_str());
    }
    overlayName.clear();
}

void TaskRegionPadParameters::refreshPreview()
{
    auto pad = getObject<PartDesign::RegionPad>();
    getAppDocument()->recompute();
    showStatus();
    if (!pad->isValid() || pad->Shape.getShape().isNull()) {
        cleanupOverlay();
        return;
    }
    if (overlayName.empty()) {
        auto overlay = getAppDocument()->addObject("Part::Feature", "RegionSelectionPreview");
        overlayName = overlay->getNameInDocument();
        if (auto view = dynamic_cast<PartGui::ViewProviderPart*>(
                Gui::Application::Instance->getViewProvider(overlay)
            )) {
            view->Selectable.setValue(false);
            view->ShowInTree.setValue(false);
            view->ShapeAppearance.setDiffuseColor(Base::Color(0.15f, 0.55f, 1.0f));
            view->ShapeAppearance.setTransparency(0.45f);
        }
    }
    auto overlay = dynamic_cast<Part::Feature*>(getAppDocument()->getObject(overlayName.c_str()));
    overlay->Shape.setValue(pad->getTopoShapeVerifiedFace());
    if (auto view = Gui::Application::Instance->getViewProvider(overlay)) {
        view->show();
    }
}

void TaskRegionPadParameters::showStatus()
{
    auto pad = getObject<PartDesign::RegionPad>();
    if (!pad) {
        return;
    }
    auto view = Gui::Application::Instance->getViewProvider(pad);
    bool valid = pad->isValid() && !pad->Shape.getShape().isNull();
    auto base = pad->getBaseObject(true);
    const std::string targetName = base ? base->getNameInDocument() : "";
    if (!previewTarget.empty() && (previewTarget != targetName || !valid)) {
        auto previous = getAppDocument()->getObject(previewTarget.c_str());
        auto original = visibility.find(previewTarget);
        if (original != visibility.end() && original->second) {
            if (auto oldView = Gui::Application::Instance->getViewProvider(previous)) {
                oldView->show();
            }
        }
        previewTarget.clear();
    }
    if (valid && base) {
        if (auto baseView = Gui::Application::Instance->getViewProvider(base)) {
            baseView->hide();
        }
        previewTarget = targetName;
    }
    if (view) {
        if (valid) {
            view->show();
        }
        else {
            view->hide();
        }
    }
    if (!valid && pad->Profile.getSubValues().empty()) {
        status->setText(tr("Click enclosed sketch areas to select regions."));
    }
    else if (!valid) {
        status->setText(QString::fromStdString(pad->getStatusString()));
    }
    else if (pad->Operation.getValue() == 1) {
        status->setText(tr("Adds material to the selected target part."));
    }
    else if (pad->Operation.getValue() == 2) {
        status->setText(tr("Removes material from the selected target part."));
    }
    else if (pad->Operation.getValue() == 3) {
        status->setText(tr("Keeps only the target material inside the extrusion."));
    }
    else {
        status->setText(tr("%1 new part(s)").arg(pad->ResultKeys.getSize()));
    }
    if (valid && pad->NeedsUpdate.getValue() && !pad->CommittedKeys.getValues().empty()) {
        status->setText(
            status->text()
            + tr("\nPart outputs changed. Accept to update parts; dependent features will be protected.")
        );
    }
    // Do not allow the standard dialog to accept stale or invalid geometry.
    if (standardButtons && standardButtons->button(QDialogButtonBox::Ok)) {
        standardButtons->button(QDialogButtonBox::Ok)->setEnabled(valid);
    }
}

void TaskRegionPadParameters::apply()
{
    auto pad = getObject<PartDesign::RegionPad>();
    std::ostringstream command;
    command << Gui::Command::getObjectCmd(pad) << ".Operation = " << operation->currentIndex();
    Gui::Command::doCommand(Gui::Command::App, "%s", command.str().c_str());
    command.str("");
    const auto object = Gui::Command::getObjectCmd(pad);
    if (regionSelectionEdited) {
        command << object << ".RegionSignatures = []; ";
    }
    command << object << ".Profile = (" << Gui::Command::getObjectCmd(pad->Profile.getValue())
            << ", [";
    for (const auto& sub : pad->Profile.getSubValues()) {
        command << "'" << sub << "',";
    }
    command << "]); " << object << ".BaseFeature = ";
    if (auto base = pad->getBaseObject(true)) {
        command << Gui::Command::getObjectCmd(base);
    }
    else {
        command << "None";
    }
    Gui::Command::doCommand(Gui::Command::App, "%s", command.str().c_str());
}

void TaskRegionPadParameters::finish(bool accepted)
{
    setClickCallback(false);
    detachSelection();
    refresh->stop();
    cleanupOverlay();
    auto pad = getObject<PartDesign::RegionPad>();
    for (const auto& item : visibility) {
        auto obj = getAppDocument()->getObject(item.first.c_str());
        if (!obj) {
            continue;
        }
        if (auto view = Gui::Application::Instance->getViewProvider(obj)) {
            if (item.second) {
                view->show();
            }
            else {
                view->hide();
            }
        }
    }
    if (accepted) {
        for (auto obj : getAppDocument()->getObjects()) {
            auto result = dynamic_cast<PartDesign::RegionPadResult*>(obj);
            if (result && result->Source.getValue() == pad) {
                if (auto body = PartDesign::Body::findBodyOf(result)) {
                    if (body->Tip.getValue() == result) {
                        if (auto view = Gui::Application::Instance->getViewProvider(result)) {
                            view->show();
                        }
                    }
                    if (visibility.find(body->getNameInDocument()) == visibility.end()) {
                        if (auto view = Gui::Application::Instance->getViewProvider(body)) {
                            view->show();
                        }
                    }
                }
            }
        }
        if (auto view = Gui::Application::Instance->getViewProvider(pad->Profile.getValue())) {
            view->hide();
        }
        if (auto view = Gui::Application::Instance->getViewProvider(pad->getBaseObject(true))) {
            view->hide();
        }
    }
    if (auto view = Gui::Application::Instance->getViewProvider(pad)) {
        view->hide();
    }
    if (!accepted) {
        if (auto view = dynamic_cast<ViewProviderRegionPad*>(vp)) {
            view->restoreSelection();
        }
    }
}

#include "moc_TaskRegionPadParameters.cpp"
