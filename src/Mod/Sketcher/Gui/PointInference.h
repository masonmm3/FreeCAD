// SPDX-License-Identifier: LGPL-2.1-or-later

#ifndef SKETCHERGUI_POINTINFERENCE_H
#define SKETCHERGUI_POINTINFERENCE_H

#include <algorithm>
#include <cmath>
#include <optional>
#include <vector>

namespace SketcherGui
{

// Kept independent of the GUI/solver so reference acquisition and axis selection
// can be tested without a running document or an OpenGL context.
class PointInference
{
public:
    struct Reference
    {
        int geometry;
        int position;
        double x;
        double y;
    };

    struct Alignment
    {
        double x;
        double y;
        std::optional<Reference> horizontal;
        std::optional<Reference> vertical;
    };

    void remember(Reference reference)
    {
        if (!std::isfinite(reference.x) || !std::isfinite(reference.y)) {
            return;
        }
        std::erase_if(points, [&](const auto& point) {
            return point.geometry == reference.geometry && point.position == reference.position;
        });
        points.push_back(reference);
        if (points.size() > 4) {
            points.erase(points.begin());
        }
    }

    template<typename Refresh>
    void refresh(Refresh update)
    {
        for (auto it = points.begin(); it != points.end();) {
            if (!update(*it) || !std::isfinite(it->x) || !std::isfinite(it->y)) {
                it = points.erase(it);
            }
            else {
                ++it;
            }
        }
    }

    Alignment align(double x, double y, double tolerance) const
    {
        Alignment result {x, y, {}, {}};
        if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(tolerance) || tolerance <= 0) {
            return result;
        }
        double horizontalDistance = tolerance;
        double verticalDistance = tolerance;
        for (const auto& point : points) {
            const double dx = std::abs(x - point.x);
            const double dy = std::abs(y - point.y);
            // Close to the point itself, a real coincident snap takes priority.
            if (dx <= tolerance && dy <= tolerance) {
                continue;
            }
            // Newer references win exact-distance ties.
            if (dy <= horizontalDistance) {
                horizontalDistance = dy;
                result.horizontal = point;
                result.y = point.y;
            }
            if (dx <= verticalDistance) {
                verticalDistance = dx;
                result.vertical = point;
                result.x = point.x;
            }
        }
        return result;
    }

    void clear()
    {
        points.clear();
    }

private:
    std::vector<Reference> points;
};

}  // namespace SketcherGui

#endif  // SKETCHERGUI_POINTINFERENCE_H
