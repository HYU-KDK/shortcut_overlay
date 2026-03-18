# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec — macOS .app 번들 생성

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('data', 'data'),
        ('menu_reader.py', '.'),
    ],
    hiddenimports=[
        'tkinter', 'tkinter.ttk', 'tkinter.messagebox',
        'AppKit', 'Foundation', 'objc',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ShortcutOverlay',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,       # 터미널 창 숨김
    disable_windowed_traceback=False,
    argv_emulation=True, # macOS 앱처럼 동작
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ShortcutOverlay',
)

app = BUNDLE(
    coll,
    name='ShortcutOverlay.app',
    icon=None,           # 아이콘 없으면 기본 Python 아이콘 사용
    bundle_identifier='com.shortcutoverlay.app',
    info_plist={
        'NSPrincipalClass': 'NSApplication',
        'NSAppleEventsUsageDescription': '앱 전환 감지를 위해 접근성 권한이 필요합니다.',
        'NSAppleScriptEnabled': True,
        'CFBundleName': 'ShortcutOverlay',
        'CFBundleDisplayName': 'ShortcutOverlay',
        'CFBundleVersion': '2.0.0',
        'CFBundleShortVersionString': '2.0',
        'LSUIElement': False,
        'NSHighResolutionCapable': True,
    },
)
