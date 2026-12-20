# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

# Include all public generated and sample seasons
datas = [
    ('seasons/1977', 'seasons/1977'),
    ('seasons/1983', 'seasons/1983'),
    ('seasons/2024', 'seasons/2024'),
    ('seasons/2025', 'seasons/2025'),
    ('seasons/2026', 'seasons/2026'),
    ('config/team-tendencies', 'config/team-tendencies'),
    ('CHART_ATTRIBUTION.md', '.'),
    # Include the MIT LICENSE and README files
    ('LICENSE', '.'),
    ('README.md', '.'),
    ('docs/images', 'docs/images'),
    ('docs/*.md', 'docs'),
]

a = Analysis(
    ['paydirt/__main__.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='paydirt',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='paydirt',
)
