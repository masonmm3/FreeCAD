# SPDX-License-Identifier: LGPL-2.1-or-later

# Region Pad resolves persistent sketch geometry in the native backend. Load
# Sketcher before the dependent native library, including in console sessions.
import Sketcher
import _PartDesign

makeFilletArc = _PartDesign.makeFilletArc
