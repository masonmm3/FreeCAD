// SPDX-License-Identifier: LGPL-2.1-or-later
#include <Base/Exception.h>
#include "FeatureRegionPad.h"
#include "RegionPadPy.h"
#include "RegionPadPy.cpp"

using namespace PartDesign;
std::string RegionPadPy::representation() const
{
    return "<PartDesign::RegionPad>";
}
PyObject* RegionPadPy::getCustomAttributes(const char*) const
{
    return nullptr;
}
int RegionPadPy::setCustomAttributes(const char*, PyObject*)
{
    return 0;
}

PyObject* RegionPadPy::updateParts(PyObject* args)
{
    if (!PyArg_ParseTuple(args, "")) {
        return nullptr;
    }
    try {
        Py::List list;
        for (auto obj : getRegionPadPtr()->updateParts()) {
            list.append(Py::Object(obj->getPyObject(), true));
        }
        return Py::new_reference_to(list);
    }
    catch (const Base::Exception& error) {
        PyErr_SetString(PyExc_RuntimeError, error.what());
        return nullptr;
    }
}
