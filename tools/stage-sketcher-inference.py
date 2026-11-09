#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""Assemble the focused Windows build without shipping compiler toolchains."""
import argparse
import hashlib
import json
import shutil
import struct
import subprocess
from pathlib import Path


def imports(path):
    """Read normal and delay-loaded PE imports without external dependencies."""
    data = path.read_bytes()
    if data[:2] != b'MZ':
        return []
    pe = struct.unpack_from('<I', data, 0x3c)[0]
    if data[pe:pe + 4] != b'PE\0\0':
        return []
    sections, optional_size = struct.unpack_from('<H12xH', data, pe + 6)
    optional = pe + 24
    is64 = struct.unpack_from('<H', data, optional)[0] == 0x20b
    directories = optional + (112 if is64 else 96)
    image_base = struct.unpack_from('<Q' if is64 else '<I', data, optional + (24 if is64 else 28))[0]
    table = optional + optional_size

    def offset(rva):
        for index in range(sections):
            size, start, raw_size, raw = struct.unpack_from('<IIII', data, table + index * 40 + 8)
            if start <= rva < start + max(size, raw_size):
                return raw + rva - start
        raise ValueError(f'Invalid RVA {rva} in {path}')

    names = []
    for directory, stride, name_offset in ((1, 20, 12), (13, 32, 4)):
        rva, size = struct.unpack_from('<II', data, directories + directory * 8)
        if not rva or not size:
            continue
        cursor = offset(rva)
        while any(data[cursor:cursor + stride]):
            name_rva = struct.unpack_from('<I', data, cursor + name_offset)[0]
            if directory == 13 and not struct.unpack_from('<I', data, cursor)[0] & 1:
                name_rva -= image_base
            name_start = offset(name_rva)
            names.append(data[name_start:data.index(b'\0', name_start)].decode('ascii').lower())
            cursor += stride
    return names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--libpack', type=Path, required=True)
    parser.add_argument('--stage', type=Path, required=True)
    args = parser.parse_args()
    build, libpack, stage = args.build.resolve(), args.libpack.resolve(), args.stage.resolve()
    repo = Path(__file__).resolve().parent.parent
    if stage.exists():
        raise SystemExit('Use a new, empty staging path to avoid mixing builds.')
    if not (build / 'bin/FreeCAD.exe').is_file():
        raise SystemExit('Build FreeCADMain and the inference targets first.')
    stage.mkdir(parents=True)

    def ignore(folder, names):
        excluded = {'__pycache__', 'CMakeFiles', 'Release', 'INSTALL.dir', 'RUN_TESTS.dir'}
        return [name for name in names if name in excluded or name.endswith(('.pdb', '.lib', '.exp', '.ilk', '.pyc', '.vcxproj', '.filters'))]

    def copy_tree(source, destination):
        if source.exists():
            shutil.copytree(source, destination, ignore=ignore, dirs_exist_ok=True)

    for directory in ('Mod', 'Ext', 'data', 'doc'):
        copy_tree(build / directory, stage / directory)
    bin_dir = stage / 'bin'
    bin_dir.mkdir()
    # Retain Python packages (including their license metadata) for user macros.
    # CMake is a build tool, not an application dependency.
    for directory in ('Lib', 'DLLs', 'platforms', 'styles', 'imageformats', 'iconengines', 'sqldrivers', 'tls'):
        copy_tree(build / 'bin' / directory, bin_dir / directory)
    for path in list((bin_dir / 'Lib/site-packages').glob('cmake*')):
        if path.is_dir():
            shutil.rmtree(path)
    # Qt dynamically loads these plugins, so seed them along with Python modules.
    for path in (build / 'bin').glob('*.pyd'):
        shutil.copy2(path, bin_dir / path.name)
    for name in ('FreeCAD.exe', 'FreeCADCmd.exe', 'python.exe', 'pythonw.exe', 'qt.conf'):
        shutil.copy2(build / 'bin' / name, bin_dir / name)

    available = {p.name.lower(): p for p in (build / 'bin').glob('*.dll')}
    pending = [p for p in stage.rglob('*') if p.suffix.lower() in ('.pyd', '.dll', '.exe')]
    # OpenSSL is also loaded by filename rather than a static import table.
    for name in available:
        if name.startswith(('libssl-', 'libcrypto-', 'vcruntime140', 'msvcp140', 'concrt140')):
            shutil.copy2(available[name], bin_dir / available[name].name)
            pending.append(bin_dir / available[name].name)
    seen = set()
    external = set()
    while pending:
        binary = pending.pop()
        if binary in seen:
            continue
        seen.add(binary)
        for name in imports(binary):
            if name in available:
                destination = bin_dir / available[name].name
                if not destination.exists():
                    shutil.copy2(available[name], destination)
                    pending.append(destination)
            else:
                external.add(name)

    licenses = stage / 'licenses'
    licenses.mkdir()
    copy_tree(libpack / 'share/licenses', licenses / 'dependencies')
    for name in ('COPYING', 'LICENSE_LGPL_21.txt', 'OCCT_LGPL_EXCEPTION.txt', 'manifest.json'):
        if (libpack / name).is_file():
            shutil.copy2(libpack / name, licenses / name)
    shutil.copy2(repo / 'LICENSE', stage / 'LICENSE.txt')
    shutil.copy2(repo / 'docs/SketcherPointInference.md', stage / 'SketcherPointInference.md')
    shutil.copy2(repo / 'docs/RegionPad.md', stage / 'RegionPad.md')
    commit = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()
    (stage / 'README.txt').write_text(
        'FreeCAD Inference 1.1.4.3 (custom Windows x64 build)\n\n'
        'Includes Sketcher, Part, Part Design, Import, Material, Measure and Start.\n'
        'See SketcherPointInference.md for the hover-point drawing behavior.\n'
        'See RegionPad.md for region selection and New Part/Add in Pad.\n'
        'To update, close FreeCAD Inference and install into its existing folder.\n'
        'Uses your existing FreeCAD 1.1 user preferences and user-installed addons.\n'
        'This package installs alongside the standard FreeCAD application.\n\n'
        f'Source: https://github.com/masonmm3/FreeCAD/tree/{commit}\n'
        'Dependencies: https://github.com/FreeCAD/FreeCAD-LibPack/releases/tag/3.1.1.3\n'
        'FreeCAD license: LICENSE.txt; dependency notices: doc and licenses.\n', encoding='utf-8')
    manifest = {
        'commit': commit,
        'libpack': '3.1.1.3',
        'external_imports': sorted(external),
        'files': {},
    }
    for path in sorted(stage.rglob('*')):
        if path.is_file():
            manifest['files'][path.relative_to(stage).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    (stage / 'package-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    # Delete only installed files. Leave user-created files and nonempty folders.
    def nsis_path(path):
        return str(path.relative_to(stage)).replace('$', '$$').replace('"', '$\\"')
    lines = ['; Generated from the staged payload; never recursively delete an install directory.']
    for path in sorted(stage.rglob('*')):
        if path.is_file():
            lines.append(f'Delete "$INSTDIR\\{nsis_path(path)}"')
    for path in sorted((p for p in stage.rglob('*') if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        lines.append(f'RMDir "$INSTDIR\\{nsis_path(path)}"')
    stage.with_suffix('.uninstall.nsh').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({'stage': str(stage), 'files': len(manifest['files']), 'megabytes': round(sum(p.stat().st_size for p in stage.rglob('*') if p.is_file()) / 1024**2), 'external_imports': sorted(external)}, indent=2))


if __name__ == '__main__':
    main()
