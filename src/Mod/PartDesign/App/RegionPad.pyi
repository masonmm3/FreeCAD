from Base.Metadata import export
from PartDesign.Feature import Feature

@export(Include="Mod/PartDesign/App/FeatureRegionPad.h",
        FatherInclude="Mod/PartDesign/App/FeaturePy.h")
class RegionPad(Feature):
    """A region-selected extrusion with independent Body outputs."""

    def updateParts(self) -> list:
        """Reconcile outputs outside recompute, inside a document transaction.

        Returns the output features; recompute the document afterwards.
        Rejects removal of outputs that have downstream dependencies.
        """
        ...
