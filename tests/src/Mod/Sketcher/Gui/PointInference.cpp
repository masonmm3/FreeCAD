// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>
#include <Mod/Sketcher/Gui/PointInference.h>
#include <limits>

using SketcherGui::PointInference;

TEST(PointInference, HoverThenMoveAwayAlignsHorizontally)
{
    PointInference inference;
    inference.remember({2, 1, 10., 20.});
    const auto result = inference.align(45., 20.3, .5);
    ASSERT_TRUE(result.horizontal);
    EXPECT_FALSE(result.vertical);
    EXPECT_EQ(result.horizontal->geometry, 2);
    EXPECT_DOUBLE_EQ(result.x, 45.);
    EXPECT_DOUBLE_EQ(result.y, 20.);
}

TEST(PointInference, VerticalAlignmentLeavesHeightFree)
{
    PointInference inference;
    inference.remember({3, 2, 12., 8.});
    const auto result = inference.align(12.2, 30., .5);
    ASSERT_TRUE(result.vertical);
    EXPECT_FALSE(result.horizontal);
    EXPECT_DOUBLE_EQ(result.x, 12.);
    EXPECT_DOUBLE_EQ(result.y, 30.);
}

TEST(PointInference, TwoReferencesCanLocateAThirdCorner)
{
    PointInference inference;
    inference.remember({2, 1, 10., 5.});
    inference.remember({3, 2, 40., 30.});
    const auto result = inference.align(10.2, 30.2, .5);
    ASSERT_TRUE(result.vertical);
    ASSERT_TRUE(result.horizontal);
    EXPECT_EQ(result.vertical->geometry, 2);
    EXPECT_EQ(result.horizontal->geometry, 3);
    EXPECT_DOUBLE_EQ(result.x, 10.);
    EXPECT_DOUBLE_EQ(result.y, 30.);
}

TEST(PointInference, NearbyVertexDoesNotBecomeTwoAlignmentConstraints)
{
    PointInference inference;
    inference.remember({2, 1, 10., 20.});
    const auto result = inference.align(10.1, 20.1, .5);
    EXPECT_FALSE(result.horizontal);
    EXPECT_FALSE(result.vertical);
}

TEST(PointInference, ClosestReferenceWinsAndNewestBreaksTies)
{
    PointInference inference;
    inference.remember({2, 1, 10., 20.});
    inference.remember({3, 1, 15., 20.4});
    EXPECT_EQ(inference.align(50., 20.3, .5).horizontal->geometry, 3);
    inference.remember({4, 1, 25., 20.4});
    EXPECT_EQ(inference.align(50., 20.3, .5).horizontal->geometry, 4);
}

TEST(PointInference, MostRecentFourReferencesAreRetained)
{
    PointInference inference;
    for (int i = 0; i < 5; ++i) {
        inference.remember({i, 1, double(i * 10), double(i * 10)});
    }
    EXPECT_FALSE(inference.align(100., 0., .5).horizontal);
    EXPECT_TRUE(inference.align(100., 40., .5).horizontal);
}

TEST(PointInference, RepeatedHoverRefreshesWithoutEvictingOtherReferences)
{
    PointInference inference;
    inference.remember({0, 1, 0., 10.});
    for (int i = 0; i < 8; ++i) {
        inference.remember({1, 1, 0., 20.});
    }
    EXPECT_TRUE(inference.align(100., 10., .5).horizontal);
}

TEST(PointInference, ReferenceCoordinatesRefreshAndDeletedReferencesDisappear)
{
    PointInference inference;
    inference.remember({0, 1, 10., 20.});
    inference.remember({1, 1, 10., 30.});
    inference.refresh([](auto& reference) {
        reference.y += 5.;
        return reference.geometry != 1;
    });
    EXPECT_TRUE(inference.align(100., 25., .5).horizontal);
    EXPECT_FALSE(inference.align(100., 35., .5).horizontal);
}

TEST(PointInference, ClearRemovesReferencesBetweenTools)
{
    PointInference inference;
    inference.remember({-1, 1, 0., 0.});
    inference.clear();
    EXPECT_FALSE(inference.align(20., 0., .5).horizontal);
}

TEST(PointInference, InvalidCoordinatesAndToleranceDoNotSnap)
{
    PointInference inference;
    const double invalid = std::numeric_limits<double>::quiet_NaN();
    inference.remember({0, 1, invalid, 0.});
    inference.remember({1, 1, 0., 0.});
    EXPECT_FALSE(inference.align(10., 0., 0.).horizontal);
    EXPECT_FALSE(inference.align(invalid, 0., .5).horizontal);
    EXPECT_FALSE(inference.align(10., 0., invalid).horizontal);
    EXPECT_FALSE(inference.align(10., 2., .5).horizontal);
}
