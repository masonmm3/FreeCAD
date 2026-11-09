param(
    [Parameter(Mandatory = $true)] [string] $LibPack,
    [string] $BuildDirectory = (Join-Path $PSScriptRoot '..\build\hover-inference'),
    [int] $Jobs = 2
)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$LibPack = (Resolve-Path $LibPack).Path
if (-not (Test-Path -LiteralPath (Join-Path $LibPack 'FREECAD_LIBPACK_VERSION'))) {
    throw 'Specify an extracted FreeCAD LibPack (tested with 3.1.1.3 Release).'
}

# Focused development application: the existing Sketcher/Part/Part Design tools,
# import, materials, measurement, Start, and the resources they need.
$configure = @(
    '-S', $repoRoot, '-B', $BuildDirectory,
    '-G', 'Visual Studio 17 2022', '-A', 'x64', '-T', 'host=x64',
    "-DFREECAD_LIBPACK_DIR=$LibPack", '-DCMAKE_POLICY_VERSION_MINIMUM=3.5',
    '-DCMAKE_BUILD_TYPE=Release', '-DFREECAD_USE_PCH=ON', '-DFREECAD_RELEASE_PDB=OFF',
    '-DFREECAD_COPY_DEPEND_DIRS_TO_BUILD=ON', '-DFREECAD_COPY_LIBPACK_BIN_TO_BUILD=ON',
    '-DFREECAD_COPY_PLUGINS_BIN_TO_BUILD=ON', '-DFREECAD_3DCONNEXION_SUPPORT=None',
    '-DFREECAD_USE_MP_COMPILE_FLAG=OFF', '-DCMAKE_CXX_FLAGS=/DWIN32 /D_WINDOWS /MP4',
    '-DCMAKE_C_FLAGS=/DWIN32 /D_WINDOWS /MP4',
    '-DBUILD_FEM=OFF', '-DBUILD_FEM_NETGEN=OFF', '-DBUILD_MESH_PART=OFF',
    '-DBUILD_FLAT_MESH=OFF', '-DBUILD_CAM=OFF', '-DBUILD_TECHDRAW=OFF',
    '-DBUILD_REVERSEENGINEERING=OFF', '-DBUILD_SURFACE=OFF', '-DBUILD_ROBOT=OFF',
    '-DBUILD_ASSEMBLY=OFF', '-DBUILD_POINTS=OFF', '-DBUILD_BIM=OFF', '-DBUILD_DRAFT=OFF',
    '-DBUILD_INSPECTION=OFF', '-DBUILD_OPENSCAD=OFF', '-DBUILD_SPREADSHEET=OFF'
)
& cmake @configure
if ($LASTEXITCODE -ne 0) { throw 'FreeCAD configuration failed.' }

$targets = @(
    'SketcherGui', 'FreeCADMain', 'FreeCADMainCmd', 'FreeCADMainPy', 'FreeCADGuiPy',
    'PartDesignGui', 'ImportGui', 'MeasureGui', 'StartGui',
    'SketcherScripts', 'PartScripts', 'PartDesignScripts', 'MaterialScripts',
    'ImportScripts', 'MeasureScripts', 'StartScripts', 'WebScripts',
    'MaterialLib', 'FluidMaterialLib', 'AppearanceLib', 'PatternLib', 'MachiningLib',
    'MaterialModelLib', 'MaterialToolsLib', 'FreeCADGui_Resources',
    'PreferencePacks_data', 'PreferencePackTemplates_data', 'Stylesheets_data',
    'Show', 'Help', 'Plot', 'Idf', 'AddonManager', 'AddonManagerWidget',
    'AddonManagerIcons', 'AddonManagerLicenses', 'AddonManagerTranslations',
    'SketcherPointInference_tests_run'
)
& cmake --build $BuildDirectory --config Release --target @targets --parallel $Jobs -- /verbosity:minimal
if ($LASTEXITCODE -ne 0) { throw 'FreeCAD compilation or resource assembly failed.' }
& ctest --test-dir $BuildDirectory -C Release -R SketcherPointInference --output-on-failure
if ($LASTEXITCODE -ne 0) { throw 'Point-inference unit tests failed.' }
Write-Output "Application: $BuildDirectory\bin\FreeCAD.exe"
