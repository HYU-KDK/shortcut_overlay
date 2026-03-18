#!/usr/bin/env python3
"""
menu_reader.py
macOS 메뉴바를 AppleScript + Accessibility API로 읽어
어떤 앱이든 단축키를 자동 추출합니다.
"""

import subprocess
import json
import re
import threading
import time
from pathlib import Path

CACHE_DIR = Path(__file__).parent / "data" / "menu_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# 메뉴 읽기 AppleScript
# 앱 이름을 받아 전체 메뉴 구조를 JSON 형태 문자열로 반환
MENU_SCRIPT = '''
on run argv
    set appName to item 1 of argv
    set result to ""
    
    tell application "System Events"
        try
            tell process appName
                set menuBarItems to every menu bar item of menu bar 1
                repeat with menuBarItem in menuBarItems
                    set menuTitle to name of menuBarItem
                    -- 애플 메뉴( )는 건너뜀
                    if menuTitle is not "" then
                        try
                            tell menu bar item menuTitle of menu bar 1
                                set theMenu to menu menuTitle
                                set menuItems to every menu item of theMenu
                                repeat with menuItem in menuItems
                                    try
                                        set itemName to name of menuItem
                                        set itemKey to ""
                                        set itemMod to ""
                                        try
                                            set itemKey to value of attribute "AXMenuItemCmdChar" of menuItem
                                        end try
                                        try
                                            set modVal to value of attribute "AXMenuItemCmdModifiers" of menuItem
                                            -- modVal: 0=Cmd, 1=Shift+Cmd, 2=Opt+Cmd, 4=Ctrl+Cmd, 8=없음
                                            if modVal is 0 then
                                                set itemMod to "cmd"
                                            else if modVal is 1 then
                                                set itemMod to "shift+cmd"
                                            else if modVal is 2 then
                                                set itemMod to "opt+cmd"
                                            else if modVal is 3 then
                                                set itemMod to "shift+opt+cmd"
                                            else if modVal is 4 then
                                                set itemMod to "ctrl+cmd"
                                            else if modVal is 5 then
                                                set itemMod to "shift+ctrl+cmd"
                                            else if modVal is 24 then
                                                set itemMod to "shift"
                                            else
                                                set itemMod to "cmd"
                                            end if
                                        end try
                                        if itemKey is not "" and itemKey is not "missing value" and itemName is not "" and itemName is not "missing value" then
                                            set result to result & menuTitle & "|||" & itemName & "|||" & itemMod & "|||" & itemKey & "\\n"
                                        end if
                                    end try
                                end repeat
                            end tell
                        end try
                    end if
                end repeat
            end tell
        end try
    end tell
    return result
end run
'''

# 수정자 → 이모지 변환
MOD_MAP = {
    "cmd":           "⌘",
    "shift+cmd":     "⌘⇧",
    "opt+cmd":       "⌘⌥",
    "shift+opt+cmd": "⌘⌥⇧",
    "ctrl+cmd":      "⌘⌃",
    "shift+ctrl+cmd":"⌘⌃⇧",
    "shift":         "⇧",
    "opt":           "⌥",
    "ctrl":          "⌃",
}

# 특수 키 변환
SPECIAL_KEYS = {
    "\x08": "⌫",  # Backspace
    "\x7f": "⌦",  # Delete
    "\r":   "↩",  # Return
    "\t":   "⇥",  # Tab
    "\x1b": "⎋",  # Escape
    " ":    "Space",
    "\x03": "↩",
}


def _format_key(mod: str, key: str) -> str:
    """modifier + key → 보기 좋은 단축키 문자열"""
    mod_str = MOD_MAP.get(mod, "⌘")
    key_str = SPECIAL_KEYS.get(key, key.upper() if len(key) == 1 else key)
    return f"{mod_str}{key_str}"


def read_menu_shortcuts(app_name: str, timeout: int = 8) -> dict:
    """
    AppleScript로 앱 메뉴바를 읽어 단축키 딕셔너리 반환.
    반환 형태:
    {
      "icon": "📱",
      "source": "menubar",
      "categories": {
        "파일": [{"key": "⌘N", "desc": "새 윈도우"}, ...],
        "편집": [...],
      }
    }
    """
    # 캐시 확인 (5분 유효)
    cache_file = CACHE_DIR / f"{app_name}.json"
    if cache_file.exists():
        age = time.time() - cache_file.stat().st_mtime
        if age < 300:
            with open(cache_file, encoding="utf-8") as f:
                return json.load(f)

    # AppleScript 실행
    try:
        result = subprocess.run(
            ["osascript", "-e", MENU_SCRIPT, app_name],
            capture_output=True, text=True, timeout=timeout
        )
        raw = result.stdout.strip()
    except subprocess.TimeoutExpired:
        return {"icon": "⏱️", "source": "menubar", "error": "timeout", "categories": {}}
    except Exception as e:
        return {"icon": "❌", "source": "menubar", "error": str(e), "categories": {}}

    if not raw:
        return {"icon": "📱", "source": "menubar", "categories": {}}

    # 파싱
    categories = {}
    for line in raw.splitlines():
        parts = line.strip().split("|||")
        if len(parts) != 4:
            continue
        menu_title, item_name, mod, key = parts
        if not key or not item_name:
            continue

        # 카테고리 한국어 매핑
        cat = MENU_KO.get(menu_title, menu_title)
        shortcut_str = _format_key(mod, key)

        categories.setdefault(cat, [])
        # 중복 제거
        if not any(s["key"] == shortcut_str for s in categories[cat]):
            categories[cat].append({"key": shortcut_str, "desc": item_name})

    data = {
        "icon": "📱",
        "source": "menubar",
        "categories": categories
    }

    # 캐시 저장
    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    return data


def clear_cache(app_name: str = None):
    """캐시 삭제 (앱 이름 없으면 전체)"""
    if app_name:
        f = CACHE_DIR / f"{app_name}.json"
        if f.exists():
            f.unlink()
    else:
        for f in CACHE_DIR.glob("*.json"):
            f.unlink()


def read_menu_async(app_name: str, callback):
    """
    백그라운드에서 메뉴 읽기 후 callback(app_name, data) 호출
    """
    def worker():
        data = read_menu_shortcuts(app_name)
        callback(app_name, data)

    t = threading.Thread(target=worker, daemon=True)
    t.start()


# 메뉴 이름 → 한국어
MENU_KO = {
    "File":         "파일",
    "Edit":         "편집",
    "View":         "보기",
    "Window":       "윈도우",
    "Help":         "도움말",
    "Format":       "포맷",
    "Insert":       "삽입",
    "Selection":    "선택",
    "Go":           "이동",
    "Navigate":     "탐색",
    "Run":          "실행",
    "Terminal":     "터미널",
    "Debug":        "디버그",
    "Source":       "소스",
    "Refactor":     "리팩터",
    "Tools":        "도구",
    "Extensions":   "확장",
    "Preferences":  "환경설정",
    "History":      "히스토리",
    "Bookmarks":    "북마크",
    "Tab":          "탭",
    "Text":         "텍스트",
    "Spelling":     "맞춤법",
    "Speech":       "받아쓰기",
    "Table":        "표",
    "Slide":        "슬라이드",
    "Arrange":      "정렬",
    "Share":        "공유",
    "Image":        "이미지",
    "Object":       "오브젝트",
    "Document":     "문서",
    "Pages":        "페이지",
    "Numbers":      "Numbers",
    "Keynote":      "Keynote",
    "Message":      "메시지",
    "Conversation": "대화",
    "Mailbox":      "사서함",
    "Mail":         "Mail",
    "Note":         "노트",
    "Folder":       "폴더",
    "Account":      "계정",
    "Layer":        "레이어",
    "Path":         "패스",
    "Filter":       "필터",
    "Color":        "색상",
    "Playback":     "재생",
    "Track":        "트랙",
    "Controls":     "컨트롤",
    "Develop":      "개발",
    "Plugins":      "플러그인",
    "Script":       "스크립트",
    "Data":         "데이터",
    "Chart":        "차트",
    "Map":          "맵",
    "Search":       "검색",
    "Profile":      "프로필",
    "Project":      "프로젝트",
    "Build":        "빌드",
    "Product":      "프로덕트",
    "Editor":       "에디터",
}


if __name__ == "__main__":
    # 테스트: python3 menu_reader.py <앱이름>
    import sys
    app = sys.argv[1] if len(sys.argv) > 1 else "Finder"
    print(f"'{app}' 메뉴 읽는 중...")
    data = read_menu_shortcuts(app)
    total = sum(len(v) for v in data["categories"].values())
    print(f"✅ {len(data['categories'])}개 카테고리, {total}개 단축키 발견\n")
    for cat, shortcuts in data["categories"].items():
        print(f"  [{cat}]")
        for s in shortcuts:
            print(f"    {s['key']:15} {s['desc']}")
