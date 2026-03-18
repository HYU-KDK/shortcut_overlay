#!/usr/bin/env python3
"""
ShortcutOverlay v2.0
macOS 앱 전환 시 메뉴바를 자동으로 읽어 단축키를 실시간 표시합니다.
- 1순위: macOS 메뉴바 자동 읽기 (어떤 앱이든 OK)
- 2순위: 내장 DB (메뉴에 없는 에디터 단축키 보완)
- 3순위: 사용자 커스텀 DB
"""

import tkinter as tk
from tkinter import messagebox
import json, subprocess, threading, time, ctypes
from pathlib import Path

# ── Command 키 감지 (CoreGraphics C 함수 — PyObjC 없이 동작) ──
try:
    _cg = ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
    _cg.CGEventSourceFlagsState.restype = ctypes.c_uint64
    _cg.CGEventSourceFlagsState.argtypes = [ctypes.c_int32]
    def _cmd_key_pressed():
        # kCGEventSourceStateHIDSystemState=1, NSEventModifierFlagCommand=1<<20
        return bool(_cg.CGEventSourceFlagsState(1) & (1 << 20))
except Exception:
    def _cmd_key_pressed(): return False

# ── 메뉴바 아이콘 (PyObjC) ────────────────────────────────────
try:
    import objc
    from AppKit import (
        NSStatusBar, NSVariableStatusItemLength,
        NSMenu, NSMenuItem, NSApplication,
        NSApplicationActivationPolicyAccessory,
        NSObject,
    )

    class _StatusBarDelegate(NSObject):
        _overlay = None

        def toggleWindow_(self, sender):
            if self._overlay:
                self._overlay.toggle_window()

        def quitApp_(self, sender):
            if self._overlay:
                self._overlay.root.quit()

    MENUBAR_OK = True
except ImportError:
    MENUBAR_OK = False

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
BUILTIN_DB = DATA_DIR / "builtin_shortcuts.json"
USER_DB    = DATA_DIR / "user_shortcuts.json"
DATA_DIR.mkdir(exist_ok=True)

# ── 내장 DB (메뉴에 없는 앱 내부 단축키 보완용) ──────────────
BUILTIN_DATA = {
    "Code": {
        "icon": "💻",
        "categories": {
            "멀티커서 (메뉴에 없음)": [
                {"key": "⌥Click", "desc": "커서 추가"},
                {"key": "⌘⌥↑",   "desc": "위에 커서 추가"},
                {"key": "⌘⌥↓",   "desc": "아래에 커서 추가"},
                {"key": "⌘D",     "desc": "다음 동일 단어 선택"},
                {"key": "⌘⇧L",   "desc": "모든 동일 단어 선택"},
            ],
            "에디터 내부 (메뉴에 없음)": [
                {"key": "⌃Space", "desc": "자동완성 트리거"},
                {"key": "⌥↑",    "desc": "줄 위로 이동"},
                {"key": "⌥↓",    "desc": "줄 아래로 이동"},
                {"key": "⌘⇧K",   "desc": "줄 삭제"},
                {"key": "⌘K ⌘C", "desc": "줄 주석 처리"},
                {"key": "⌘K ⌘U", "desc": "줄 주석 해제"},
            ],
        }
    },
    "Figma": {
        "icon": "🎨",
        "categories": {
            "캔버스 도구 (메뉴에 없음)": [
                {"key": "V", "desc": "이동 도구"},
                {"key": "F", "desc": "프레임"},
                {"key": "R", "desc": "사각형"},
                {"key": "O", "desc": "원형"},
                {"key": "L", "desc": "선"},
                {"key": "T", "desc": "텍스트"},
                {"key": "P", "desc": "펜 도구"},
                {"key": "H", "desc": "손 도구"},
                {"key": "I", "desc": "스포이드"},
            ],
        }
    },
    "Notion": {
        "icon": "📝",
        "categories": {
            "기본 편집": [
                {"key": "⌘N",     "desc": "새 페이지"},
                {"key": "⌘⇧N",   "desc": "새 창"},
                {"key": "⌘D",     "desc": "블록 복제"},
                {"key": "⌘Z",     "desc": "실행 취소"},
                {"key": "⌘⇧Z",   "desc": "다시 실행"},
                {"key": "⌘/",     "desc": "명령 팔레트"},
                {"key": "⌘K",     "desc": "링크 삽입 / 이동"},
            ],
            "블록 변환": [
                {"key": "⌘⌥1",   "desc": "제목 1"},
                {"key": "⌘⌥2",   "desc": "제목 2"},
                {"key": "⌘⌥3",   "desc": "제목 3"},
                {"key": "⌘⌥4",   "desc": "할 일 목록"},
                {"key": "⌘⌥5",   "desc": "글머리 기호"},
                {"key": "⌘⌥6",   "desc": "번호 매기기"},
                {"key": "⌘⌥7",   "desc": "토글"},
                {"key": "⌘⌥8",   "desc": "코드 블록"},
                {"key": "⌘⌥9",   "desc": "인용"},
            ],
            "텍스트 서식": [
                {"key": "⌘B",     "desc": "굵게"},
                {"key": "⌘I",     "desc": "기울임"},
                {"key": "⌘U",     "desc": "밑줄"},
                {"key": "⌘⇧S",   "desc": "취소선"},
                {"key": "⌘E",     "desc": "인라인 코드"},
                {"key": "⌘⇧H",   "desc": "하이라이트"},
            ],
            "내비게이션": [
                {"key": "⌘P",     "desc": "빠른 검색"},
                {"key": "⌘[",     "desc": "뒤로"},
                {"key": "⌘]",     "desc": "앞으로"},
                {"key": "⌘⇧L",   "desc": "사이드바 토글"},
                {"key": "⌘\\",    "desc": "사이드바 열기/닫기"},
            ],
        }
    },
    "Terminal": {
        "icon": "⌨️",
        "categories": {
            "쉘 단축키 (메뉴에 없음)": [
                {"key": "⌃C", "desc": "프로세스 중단"},
                {"key": "⌃Z", "desc": "프로세스 일시 정지"},
                {"key": "⌃A", "desc": "줄 처음으로"},
                {"key": "⌃E", "desc": "줄 끝으로"},
                {"key": "⌃K", "desc": "커서 이후 삭제"},
                {"key": "⌃U", "desc": "줄 전체 삭제"},
                {"key": "⌃R", "desc": "명령어 히스토리 검색"},
                {"key": "⌃L", "desc": "화면 지우기"},
            ],
        }
    },
    "Slack": {
        "icon": "💬",
        "categories": {
            "내비게이션": [
                {"key": "⌘K",     "desc": "채널/DM 빠른 전환"},
                {"key": "⌘T",     "desc": "채널 검색"},
                {"key": "⌘[",     "desc": "뒤로"},
                {"key": "⌘]",     "desc": "앞으로"},
                {"key": "⌘⇧K",   "desc": "DM 목록"},
                {"key": "⌘⇧M",   "desc": "멘션 & 반응"},
                {"key": "⌘⇧S",   "desc": "저장된 항목"},
                {"key": "⌘⇧A",   "desc": "모든 읽지 않은 메시지"},
                {"key": "⌥↑",    "desc": "이전 채널"},
                {"key": "⌥↓",    "desc": "다음 채널"},
            ],
            "메시지 작성": [
                {"key": "⌘↩",    "desc": "메시지 전송"},
                {"key": "⌘B",     "desc": "굵게"},
                {"key": "⌘I",     "desc": "기울임"},
                {"key": "⌘⇧X",   "desc": "취소선"},
                {"key": "⌘⇧C",   "desc": "인라인 코드"},
                {"key": "⌘U",     "desc": "밑줄"},
                {"key": "⌘⇧7",   "desc": "번호 목록"},
                {"key": "⌘⇧8",   "desc": "글머리 기호"},
            ],
            "워크스페이스": [
                {"key": "⌘⇧\\",  "desc": "워크스페이스 전환"},
                {"key": "⌘,",     "desc": "환경설정"},
                {"key": "⌘⇧Y",   "desc": "상태 설정"},
                {"key": "⌘/",     "desc": "단축키 보기"},
            ],
        }
    },
    "Discord": {
        "icon": "🎮",
        "categories": {
            "내비게이션": [
                {"key": "⌘K",     "desc": "빠른 전환"},
                {"key": "⌥↑",    "desc": "이전 채널"},
                {"key": "⌥↓",    "desc": "다음 채널"},
                {"key": "⌘⇧M",   "desc": "음소거 토글"},
                {"key": "⌘⇧D",   "desc": "귀먹기 토글"},
            ],
            "메시지": [
                {"key": "↑",      "desc": "마지막 메시지 편집"},
                {"key": "⌘↩",    "desc": "줄바꿈"},
                {"key": "⌘F",     "desc": "채널 내 검색"},
                {"key": "⌘⇧F",   "desc": "전체 검색"},
            ],
            "통화": [
                {"key": "⌘⇧M",   "desc": "음소거"},
                {"key": "⌘⇧D",   "desc": "귀먹기"},
                {"key": "⌘⇧V",   "desc": "영상 통화"},
            ],
        }
    },
    "Zoom": {
        "icon": "📹",
        "categories": {
            "회의 중": [
                {"key": "⌘⇧A",   "desc": "음소거 토글"},
                {"key": "⌘⇧V",   "desc": "카메라 토글"},
                {"key": "⌘⇧S",   "desc": "화면 공유"},
                {"key": "⌘⇧H",   "desc": "채팅 토글"},
                {"key": "⌘⇧P",   "desc": "참가자 목록"},
                {"key": "⌘⇧R",   "desc": "녹화 시작/중지"},
                {"key": "⌘⇧F",   "desc": "전체화면 토글"},
                {"key": "⌘W",     "desc": "회의 나가기"},
                {"key": "Space",  "desc": "일시적 음소거 해제 (누르는 동안)"},
            ],
            "화면 공유 중": [
                {"key": "⌘⇧T",   "desc": "공유 일시 중지"},
                {"key": "⌘⇧S",   "desc": "공유 중지"},
                {"key": "⌘⇧A",   "desc": "주석 도구"},
            ],
        }
    },
    "Arc": {
        "icon": "🌐",
        "categories": {
            "탭 관리": [
                {"key": "⌘T",     "desc": "새 탭"},
                {"key": "⌘W",     "desc": "탭 닫기"},
                {"key": "⌘⇧T",   "desc": "닫은 탭 복원"},
                {"key": "⌘⇧]",   "desc": "다음 탭"},
                {"key": "⌘⇧[",   "desc": "이전 탭"},
                {"key": "⌘⇧D",   "desc": "스페이스에 고정"},
            ],
            "내비게이션": [
                {"key": "⌘L",     "desc": "주소창 포커스"},
                {"key": "⌘R",     "desc": "새로고침"},
                {"key": "⌘⇧R",   "desc": "강력 새로고침"},
                {"key": "⌘[",     "desc": "뒤로"},
                {"key": "⌘]",     "desc": "앞으로"},
                {"key": "⌘F",     "desc": "페이지 내 검색"},
            ],
            "Arc 전용": [
                {"key": "⌘⇧E",   "desc": "Easel 열기"},
                {"key": "⌘⇧N",   "desc": "시크릿 창"},
                {"key": "⌘S",     "desc": "사이드바 토글"},
                {"key": "⌃Tab",  "desc": "탭 전환"},
            ],
        }
    },
    "Google Chrome": {
        "icon": "🌍",
        "categories": {
            "탭": [
                {"key": "⌘T",     "desc": "새 탭"},
                {"key": "⌘W",     "desc": "탭 닫기"},
                {"key": "⌘⇧T",   "desc": "닫은 탭 복원"},
                {"key": "⌘⇧]",   "desc": "다음 탭"},
                {"key": "⌘⇧[",   "desc": "이전 탭"},
                {"key": "⌘1~8",  "desc": "탭 n번으로 이동"},
                {"key": "⌘9",     "desc": "마지막 탭"},
            ],
            "내비게이션": [
                {"key": "⌘L",     "desc": "주소창"},
                {"key": "⌘R",     "desc": "새로고침"},
                {"key": "⌘⇧R",   "desc": "강력 새로고침"},
                {"key": "⌘F",     "desc": "페이지 검색"},
                {"key": "⌘D",     "desc": "북마크 추가"},
            ],
            "개발자": [
                {"key": "⌘⌥I",   "desc": "개발자 도구"},
                {"key": "⌘⌥J",   "desc": "콘솔"},
                {"key": "⌘U",     "desc": "페이지 소스"},
            ],
        }
    },
    "Spotify": {
        "icon": "🎵",
        "categories": {
            "재생 제어": [
                {"key": "Space",  "desc": "재생/일시정지"},
                {"key": "⌘→",    "desc": "다음 곡"},
                {"key": "⌘←",    "desc": "이전 곡"},
                {"key": "⌘↑",    "desc": "볼륨 업"},
                {"key": "⌘↓",    "desc": "볼륨 다운"},
                {"key": "⌘⇧R",   "desc": "반복 토글"},
                {"key": "⌘⇧S",   "desc": "셔플 토글"},
            ],
            "내비게이션": [
                {"key": "⌘F",     "desc": "검색"},
                {"key": "⌘L",     "desc": "현재 곡으로 이동"},
                {"key": "⌘⌥F",   "desc": "필터"},
            ],
        }
    },
    "Obsidian": {
        "icon": "🔮",
        "categories": {
            "편집": [
                {"key": "⌘B",     "desc": "굵게"},
                {"key": "⌘I",     "desc": "기울임"},
                {"key": "⌘K",     "desc": "링크 삽입"},
                {"key": "⌘E",     "desc": "편집/미리보기 전환"},
                {"key": "⌘Z",     "desc": "실행 취소"},
                {"key": "⌘⇧Z",   "desc": "다시 실행"},
            ],
            "내비게이션": [
                {"key": "⌘O",     "desc": "빠른 파일 열기"},
                {"key": "⌘P",     "desc": "명령 팔레트"},
                {"key": "⌘⇧F",   "desc": "전체 검색"},
                {"key": "⌘[",     "desc": "뒤로"},
                {"key": "⌘]",     "desc": "앞으로"},
                {"key": "⌘⇧E",   "desc": "파일 탐색기 토글"},
                {"key": "⌘G",     "desc": "그래프 보기"},
            ],
            "노트 관리": [
                {"key": "⌘N",     "desc": "새 노트"},
                {"key": "⌘⇧N",   "desc": "새 창에서 노트"},
                {"key": "⌘W",     "desc": "현재 탭 닫기"},
            ],
        }
    },
    "Linear": {
        "icon": "📋",
        "categories": {
            "이슈": [
                {"key": "C",      "desc": "이슈 생성"},
                {"key": "⌘K",     "desc": "명령 팔레트"},
                {"key": "⌘⇧,",   "desc": "설정"},
                {"key": "F",      "desc": "즐겨찾기"},
                {"key": "1",      "desc": "긴급"},
                {"key": "2",      "desc": "높음"},
                {"key": "3",      "desc": "보통"},
                {"key": "4",      "desc": "낮음"},
            ],
            "내비게이션": [
                {"key": "G I",    "desc": "내 이슈"},
                {"key": "G T",    "desc": "팀"},
                {"key": "G P",    "desc": "프로젝트"},
                {"key": "G C",    "desc": "사이클"},
                {"key": "⌘[",     "desc": "뒤로"},
                {"key": "⌘]",     "desc": "앞으로"},
            ],
        }
    },
    "Cursor": {
        "icon": "🤖",
        "categories": {
            "AI 기능": [
                {"key": "⌘K",     "desc": "AI 편집 (인라인)"},
                {"key": "⌘L",     "desc": "AI 채팅 열기"},
                {"key": "⌘⇧L",   "desc": "채팅에 선택 추가"},
                {"key": "⌘I",     "desc": "Composer 열기"},
                {"key": "⌘.",     "desc": "다음 제안 수락"},
            ],
            "편집기 (VS Code 동일)": [
                {"key": "⌘P",     "desc": "파일 검색"},
                {"key": "⌘⇧P",   "desc": "명령 팔레트"},
                {"key": "⌘⇧F",   "desc": "전체 검색"},
                {"key": "⌘D",     "desc": "다음 동일 단어 선택"},
                {"key": "⌘⌥↓",   "desc": "아래에 커서 추가"},
                {"key": "⌘⌥↑",   "desc": "위에 커서 추가"},
                {"key": "⌥↓",    "desc": "줄 아래로 이동"},
                {"key": "⌥↑",    "desc": "줄 위로 이동"},
            ],
        }
    },
    "Figma": {
        "icon": "🎨",
        "categories": {
            "도구": [
                {"key": "V",      "desc": "이동 도구"},
                {"key": "F",      "desc": "프레임"},
                {"key": "R",      "desc": "사각형"},
                {"key": "O",      "desc": "원형"},
                {"key": "L",      "desc": "선"},
                {"key": "T",      "desc": "텍스트"},
                {"key": "P",      "desc": "펜 도구"},
                {"key": "H",      "desc": "손 도구"},
                {"key": "I",      "desc": "스포이드"},
                {"key": "K",      "desc": "크기 조절 도구"},
            ],
            "뷰": [
                {"key": "⌘0",     "desc": "100% 줌"},
                {"key": "⌘1",     "desc": "전체 보기"},
                {"key": "⌘2",     "desc": "선택 영역 맞추기"},
                {"key": "⌘+",     "desc": "확대"},
                {"key": "⌘-",     "desc": "축소"},
                {"key": "⌘⇧H",   "desc": "숨기기/보이기"},
                {"key": "⌘⇧L",   "desc": "레이어 패널"},
            ],
            "편집": [
                {"key": "⌘G",     "desc": "그룹화"},
                {"key": "⌘⇧G",   "desc": "그룹 해제"},
                {"key": "⌘⌥G",   "desc": "프레임으로 묶기"},
                {"key": "⌘D",     "desc": "복제"},
                {"key": "⌘⇧K",   "desc": "이미지 교체"},
                {"key": "⌘E",     "desc": "내보내기"},
            ],
        }
    },
    "Microsoft PowerPoint": {
        "icon": "📊",
        "categories": {
            "슬라이드": [
                {"key": "⌘N",     "desc": "새 프레젠테이션"},
                {"key": "⌘M",     "desc": "새 슬라이드"},
                {"key": "⌘D",     "desc": "슬라이드 복제"},
                {"key": "⌘⇧↑",   "desc": "슬라이드 위로 이동"},
                {"key": "⌘⇧↓",   "desc": "슬라이드 아래로 이동"},
                {"key": "⌦",      "desc": "슬라이드 삭제"},
            ],
            "텍스트 서식": [
                {"key": "⌘B",     "desc": "굵게"},
                {"key": "⌘I",     "desc": "기울임"},
                {"key": "⌘U",     "desc": "밑줄"},
                {"key": "⌘⇧>",   "desc": "글자 크게"},
                {"key": "⌘⇧<",   "desc": "글자 작게"},
                {"key": "⌘E",     "desc": "가운데 정렬"},
                {"key": "⌘L",     "desc": "왼쪽 정렬"},
                {"key": "⌘R",     "desc": "오른쪽 정렬"},
            ],
            "발표": [
                {"key": "⌘⇧↩",   "desc": "슬라이드 쇼 시작"},
                {"key": "↩",      "desc": "다음 슬라이드"},
                {"key": "⌫",      "desc": "이전 슬라이드"},
                {"key": "B",      "desc": "화면 검게"},
                {"key": "W",      "desc": "화면 하얗게"},
                {"key": "Esc",    "desc": "슬라이드 쇼 종료"},
            ],
            "개체": [
                {"key": "⌘G",     "desc": "그룹화"},
                {"key": "⌘⇧G",   "desc": "그룹 해제"},
                {"key": "⌘⇧H",   "desc": "가로 대칭"},
                {"key": "⌘⇧V",   "desc": "세로 대칭"},
                {"key": "Tab",    "desc": "다음 개체 선택"},
            ],
        }
    },
    "Microsoft Excel": {
        "icon": "📈",
        "categories": {
            "셀 편집": [
                {"key": "F2",     "desc": "셀 편집 모드"},
                {"key": "⌘↩",    "desc": "같은 셀 유지하며 입력"},
                {"key": "⌃D",     "desc": "아래 셀로 채우기"},
                {"key": "⌃R",     "desc": "오른쪽 셀로 채우기"},
                {"key": "⌘⇧:",   "desc": "현재 시간 입력"},
                {"key": "⌃;",     "desc": "현재 날짜 입력"},
                {"key": "⌘'",     "desc": "위 셀 값 복사"},
            ],
            "선택": [
                {"key": "⌘⇧*",   "desc": "현재 영역 선택"},
                {"key": "⌃Space", "desc": "열 전체 선택"},
                {"key": "⇧Space", "desc": "행 전체 선택"},
                {"key": "⌘A",     "desc": "전체 선택"},
                {"key": "⌘⇧End",  "desc": "마지막 셀까지 선택"},
            ],
            "수식": [
                {"key": "⌘⇧U",   "desc": "수식 입력줄 확장"},
                {"key": "F4",     "desc": "절대/상대 참조 전환 ($)"},
                {"key": "⌘⇧A",   "desc": "함수 인수 대화상자"},
                {"key": "⌃`",     "desc": "수식/값 표시 전환"},
                {"key": "⌥=",     "desc": "자동 합계 (SUM)"},
            ],
            "시트": [
                {"key": "⌃PageDown", "desc": "다음 시트"},
                {"key": "⌃PageUp",   "desc": "이전 시트"},
                {"key": "⌘⇧PageDown","desc": "시트 선택 확장"},
            ],
        }
    },
    "Microsoft Word": {
        "icon": "📝",
        "categories": {
            "텍스트 서식": [
                {"key": "⌘B",     "desc": "굵게"},
                {"key": "⌘I",     "desc": "기울임"},
                {"key": "⌘U",     "desc": "밑줄"},
                {"key": "⌘⇧D",   "desc": "이중 밑줄"},
                {"key": "⌘⇧>",   "desc": "글자 크게"},
                {"key": "⌘⇧<",   "desc": "글자 작게"},
                {"key": "⌘⇧K",   "desc": "소문자/대문자 변환"},
                {"key": "⌘Space", "desc": "서식 초기화"},
            ],
            "문단 정렬": [
                {"key": "⌘E",     "desc": "가운데 정렬"},
                {"key": "⌘L",     "desc": "왼쪽 정렬"},
                {"key": "⌘R",     "desc": "오른쪽 정렬"},
                {"key": "⌘J",     "desc": "양쪽 정렬"},
            ],
            "스타일": [
                {"key": "⌘⌥1",   "desc": "제목 1"},
                {"key": "⌘⌥2",   "desc": "제목 2"},
                {"key": "⌘⌥3",   "desc": "제목 3"},
                {"key": "⌘⇧N",   "desc": "기본 스타일"},
            ],
            "편집": [
                {"key": "⌘H",     "desc": "찾아 바꾸기"},
                {"key": "⌘G",     "desc": "페이지 이동"},
                {"key": "⌘⇧C",   "desc": "서식 복사"},
                {"key": "⌘⇧V",   "desc": "서식 붙여넣기"},
                {"key": "⌘⌥C",   "desc": "단어 수 확인"},
            ],
        }
    },
    "Microsoft Outlook": {
        "icon": "📧",
        "categories": {
            "메일": [
                {"key": "⌘N",     "desc": "새 메일"},
                {"key": "⌘R",     "desc": "답장"},
                {"key": "⌘⇧R",   "desc": "전체 답장"},
                {"key": "⌘J",     "desc": "전달"},
                {"key": "⌘⇧V",   "desc": "폴더로 이동"},
                {"key": "⌘⌦",    "desc": "메일 삭제"},
                {"key": "⌘⇧J",   "desc": "정크 메일로 이동"},
            ],
            "작성": [
                {"key": "⌘↩",    "desc": "전송"},
                {"key": "⌘⇧B",   "desc": "받는 사람/참조 전환"},
                {"key": "⌘K",     "desc": "링크 삽입"},
                {"key": "⌘B",     "desc": "굵게"},
                {"key": "⌘I",     "desc": "기울임"},
                {"key": "⌘U",     "desc": "밑줄"},
            ],
            "내비게이션": [
                {"key": "⌘1",     "desc": "메일"},
                {"key": "⌘2",     "desc": "캘린더"},
                {"key": "⌘3",     "desc": "연락처"},
                {"key": "⌘⌥F",   "desc": "검색"},
            ],
        }
    },
    "Microsoft Teams": {
        "icon": "👥",
        "categories": {
            "통화 중": [
                {"key": "⌘⇧M",   "desc": "음소거 토글"},
                {"key": "⌘⇧O",   "desc": "카메라 토글"},
                {"key": "⌘⇧H",   "desc": "통화 종료"},
                {"key": "⌘⇧E",   "desc": "화면 공유"},
                {"key": "⌘⇧R",   "desc": "녹화 시작/중지"},
                {"key": "⌘⇧P",   "desc": "참가자 목록"},
            ],
            "내비게이션": [
                {"key": "⌘⌥1",   "desc": "활동"},
                {"key": "⌘⌥2",   "desc": "채팅"},
                {"key": "⌘⌥3",   "desc": "팀"},
                {"key": "⌘⌥4",   "desc": "캘린더"},
                {"key": "⌘F",     "desc": "검색"},
                {"key": "⌘,",     "desc": "설정"},
            ],
            "메시지": [
                {"key": "⌘N",     "desc": "새 채팅"},
                {"key": "⌘↩",    "desc": "메시지 전송"},
                {"key": "⌘⇧X",   "desc": "취소선"},
                {"key": "⌘⇧C",   "desc": "인라인 코드"},
            ],
        }
    },
    "Telegram": {
        "icon": "✈️",
        "categories": {
            "채팅": [
                {"key": "⌘N",     "desc": "새 메시지"},
                {"key": "⌘F",     "desc": "검색"},
                {"key": "⌘⌥F",   "desc": "채팅 내 검색"},
                {"key": "⌘↩",    "desc": "전송"},
                {"key": "⌘⇧M",   "desc": "음소거"},
                {"key": "⌘⌫",    "desc": "채팅 삭제"},
            ],
            "내비게이션": [
                {"key": "⌘⌥↑",   "desc": "이전 채팅"},
                {"key": "⌘⌥↓",   "desc": "다음 채팅"},
                {"key": "⌘1",     "desc": "전체 채팅"},
                {"key": "⌘2",     "desc": "미디어"},
                {"key": "⌘K",     "desc": "채팅 검색"},
            ],
        }
    },
}

def load_builtin():
    if BUILTIN_DB.exists():
        with open(BUILTIN_DB, encoding="utf-8") as f:
            return json.load(f)
    with open(BUILTIN_DB, "w", encoding="utf-8") as f:
        json.dump(BUILTIN_DATA, f, ensure_ascii=False, indent=2)
    return BUILTIN_DATA

def load_user():
    if USER_DB.exists():
        with open(USER_DB, encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_user(data):
    with open(USER_DB, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def get_active_app():
    try:
        r = subprocess.run(
            ["osascript", "-e",
             'tell application "System Events" to get name of first process whose frontmost is true'],
            capture_output=True, text=True, timeout=2)
        return r.stdout.strip()
    except:
        return None

# ── 메뉴바 읽기 모듈 ──────────────────────────────────────────
try:
    from menu_reader import read_menu_async, clear_cache
    MENU_READER_OK = True
except ImportError:
    MENU_READER_OK = False
    def read_menu_async(app, cb): cb(app, {"categories": {}})
    def clear_cache(app=None): pass


# ── Command-mode 최소 오버레이 ────────────────────────────────
class CmdModeOverlay:
    """Command 키를 누르는 동안 표시되는 단축키 전용 오버레이.
    키보드 포커스를 빼앗지 않아 즉시 단축키 입력 가능."""

    def __init__(self, parent, c):
        self.win = tk.Toplevel(parent)
        self.win.wm_title("__shortcut_cmd_overlay__")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.93)
        self.win.configure(bg=c["bg"])
        self.win.withdraw()
        self.c = c
        self._visible = False

        sw = parent.winfo_screenwidth()
        self.win.geometry(f"320x560+{sw - 340}+60")
        self._build(c)

    def _build(self, c):
        self.hdr = tk.Label(
            self.win, text="", bg=c["card"], fg=c["text"],
            font=("SF Pro Display", 12, "bold"), anchor="w", padx=12, pady=7)
        self.hdr.pack(fill="x")
        tk.Frame(self.win, bg=c["border"], height=1).pack(fill="x")

        outer = tk.Frame(self.win, bg=c["bg"])
        outer.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(outer, bg=c["bg"], highlightthickness=0, bd=0)
        sb = tk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(fill="both", expand=True)

        self.content = tk.Frame(self.canvas, bg=c["bg"])
        self._cw = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.content.bind("<Configure>",
                          lambda e: self.canvas.configure(
                              scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfig(self._cw, width=e.width))
        self.canvas.bind("<MouseWheel>", self._scroll)
        self.content.bind("<MouseWheel>", self._scroll)

    def _scroll(self, e):
        if e.delta:
            self.canvas.yview_scroll(int(-1 * e.delta / 120), "units")
        elif e.num == 4:
            self.canvas.yview_scroll(-1, "units")
        elif e.num == 5:
            self.canvas.yview_scroll(1, "units")

    def _restore_focus(self, app_name):
        """이전 앱으로 키보드 포커스 복원"""
        if not app_name or not MENUBAR_OK:
            return
        try:
            from AppKit import NSWorkspace
            for app in NSWorkspace.sharedWorkspace().runningApplications():
                if app.localizedName() == app_name:
                    app.activateWithOptions_(1 << 1)  # NSApplicationActivateIgnoringOtherApps
                    break
        except Exception:
            pass

    def render(self, app_name, merged):
        c = self.c
        self.hdr.config(text=f"  {app_name}" if app_name else "  ShortcutOverlay")
        for w in self.content.winfo_children():
            w.destroy()

        if not merged:
            tk.Label(self.content, text="단축키 없음",
                     bg=c["bg"], fg=c["muted"],
                     font=("SF Pro Display", 11), pady=20).pack()
            return

        for cat_name, shortcuts in merged.items():
            ch = tk.Frame(self.content, bg=c["bg"])
            ch.pack(fill="x", padx=10, pady=(8, 2))
            tk.Label(ch, text=cat_name.upper(), font=("SF Pro Text", 9, "bold"),
                     bg=c["bg"], fg=c["cat"]).pack(side="left")
            tk.Frame(ch, bg=c["border"], height=1).pack(
                side="left", fill="x", expand=True, padx=(6, 0), pady=5)
            for s in shortcuts:
                row = tk.Frame(self.content, bg=c["card"])
                row.pack(fill="x", padx=10, pady=1)
                row.bind("<MouseWheel>", self._scroll)
                tk.Label(row, text=s.get("key", ""),
                         font=("SF Mono", 11, "bold"),
                         bg=c["key_bg"], fg=c["key_fg"],
                         padx=6, pady=2, relief="flat").pack(
                             side="left", padx=(8, 6), pady=3)
                tk.Label(row, text=s.get("desc", ""),
                         font=("SF Pro Text", 11),
                         bg=c["card"], fg=c["text"],
                         anchor="w").pack(side="left", fill="x", padx=(0, 8), pady=3)
        self.canvas.yview_moveto(0)

    def _raise_above_all(self):
        """NSApp.windows()를 순회해 오버레이 창 레벨을 NSStatusWindowLevel(25)로 설정"""
        try:
            from AppKit import NSApp
            for w in NSApp.windows():
                try:
                    if w.title() == "__shortcut_cmd_overlay__":
                        w.setLevel_(25)          # NSStatusWindowLevel
                        w.orderFrontRegardless()
                        return
                except Exception:
                    pass
        except Exception:
            pass

    def show(self, app_name, merged):
        self.render(app_name, merged)
        self.win.deiconify()
        self.win.attributes("-topmost", True)   # deiconify 후 재적용
        self._raise_above_all()
        self._visible = True
        # deiconify 후 포커스를 이전 앱으로 복원, 복원 후 창을 다시 위로
        def _restore_then_raise():
            self._restore_focus(app_name)
            self.win.after(30, self._raise_above_all)
        self.win.after(20, _restore_then_raise)

    def hide(self):
        if self._visible:
            self.win.withdraw()
            self._visible = False


# ── 메인 앱 ──────────────────────────────────────────────────
class ShortcutOverlay:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ShortcutOverlay")
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.95)
        self.root.configure(bg="#0f0f0f")
        self.root.geometry("390x640+40+80")
        self.root.resizable(True, True)
        self.root.minsize(340, 420)

        self.c = {
            "bg":     "#0f0f0f",
            "card":   "#1c1c1e",
            "accent": "#0a84ff",
            "text":   "#f2f2f7",
            "muted":  "#636366",
            "key_bg": "#2c2c2e",
            "key_fg": "#ffd60a",
            "cat":    "#8e8e93",
            "border": "#2c2c2e",
            "header": "#1c1c1e",
            "green":  "#30d158",
            "red":    "#ff453a",
            "orange": "#ff9f0a",
        }

        self.builtin      = load_builtin()
        self.user         = load_user()
        self.current_app  = None
        self.loading      = False
        self.pinned       = False
        self.monitoring   = True
        self.filter_text  = ""
        self.search_var   = tk.StringVar()
        self.search_var.trace("w", self._on_search)
        self.menu_cache   = {}

        self._build_ui()
        self.cmd_overlay = CmdModeOverlay(self.root, self.c)
        self._setup_menubar()
        self._setup_cmd_key_monitor()
        self._start_monitor()
        # 시작 시 메인 창 숨기기 — Command 키 오버레이만 사용
        self.root.withdraw()
        self.window_visible = False
        if MENUBAR_OK and hasattr(self, '_toggle_item'):
            self._toggle_item.setTitle_("단축키 보기")

    # ── UI ───────────────────────────────────────────────────
    def _build_ui(self):
        c = self.c

        hdr = tk.Frame(self.root, bg=c["header"], pady=10)
        hdr.pack(fill="x")

        row1 = tk.Frame(hdr, bg=c["header"])
        row1.pack(fill="x", padx=14)
        tk.Label(row1, text="⌨", font=("SF Pro Display", 17),
                 bg=c["header"], fg=c["accent"]).pack(side="left")
        tk.Label(row1, text=" ShortcutOverlay",
                 font=("SF Pro Display", 15, "bold"),
                 bg=c["header"], fg=c["text"]).pack(side="left")

        btns = tk.Frame(row1, bg=c["header"])
        btns.pack(side="right")
        for emoji, cmd in [("🔄", self._refresh), ("📌", self._toggle_pin),
                           ("✏️", self._open_editor)]:
            tk.Button(btns, text=emoji, font=("SF Pro Display", 13),
                      bg=c["header"], fg=c["muted"], relief="flat", bd=0,
                      cursor="hand2", command=cmd).pack(side="left", padx=3)

        row2 = tk.Frame(hdr, bg=c["header"])
        row2.pack(fill="x", padx=14, pady=(8, 2))
        self.app_icon_lbl = tk.Label(row2, text="⏳",
                                     font=("SF Pro Display", 20),
                                     bg=c["header"], fg=c["text"])
        self.app_icon_lbl.pack(side="left")
        self.app_name_lbl = tk.Label(row2, text="앱 전환을 기다리는 중...",
                                     font=("SF Pro Display", 13, "bold"),
                                     bg=c["header"], fg=c["text"])
        self.app_name_lbl.pack(side="left", padx=(6, 0))
        self.count_lbl = tk.Label(row2, text="",
                                  font=("SF Pro Text", 9),
                                  bg=c["header"], fg=c["muted"])
        self.count_lbl.pack(side="right")

        self.badge_lbl = tk.Label(hdr, text="",
                                  font=("SF Pro Text", 9),
                                  bg=c["header"], fg=c["muted"])
        self.badge_lbl.pack(anchor="w", padx=14)

        # 검색
        sf = tk.Frame(self.root, bg=c["key_bg"])
        sf.pack(fill="x", padx=12, pady=(8, 2))
        tk.Label(sf, text="🔍", bg=c["key_bg"], fg=c["muted"],
                 font=("SF Pro Display", 11)).pack(side="left", padx=(8,4), pady=6)
        self.search_entry = tk.Entry(sf, textvariable=self.search_var,
                                     bg=c["key_bg"], fg=c["text"],
                                     font=("SF Pro Text", 11), relief="flat",
                                     insertbackground=c["accent"])
        self.search_entry.pack(side="left", fill="x", expand=True, pady=6)
        self.search_entry.insert(0, "단축키 검색...")
        self.search_entry.bind("<FocusIn>",  self._clear_ph)
        self.search_entry.bind("<FocusOut>", self._set_ph)

        self.loading_lbl = tk.Label(self.root, text="",
                                    font=("SF Pro Text", 10),
                                    bg=c["bg"], fg=c["orange"])
        self.loading_lbl.pack(anchor="w", padx=14, pady=(4,0))

        # 스크롤 영역
        cont = tk.Frame(self.root, bg=c["bg"])
        cont.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(cont, bg=c["bg"], highlightthickness=0, bd=0)
        sb = tk.Scrollbar(cont, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.sf2 = tk.Frame(self.canvas, bg=c["bg"])
        self._cw = self.canvas.create_window((0,0), window=self.sf2, anchor="nw")
        self.sf2.bind("<Configure>",
                      lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfig(self._cw, width=e.width))
        self.canvas.bind_all("<MouseWheel>",       self._scroll)
        self.canvas.bind_all("<Shift-MouseWheel>", self._scroll_x)
        for seq in ("<Button-4>", "<Button-5>", "<Button-6>", "<Button-7>"):
            try:
                handler = self._scroll if seq in ("<Button-4>", "<Button-5>") else self._scroll_x
                self.canvas.bind_all(seq, handler)
            except Exception:
                pass

        tk.Frame(self.root, bg=c["border"], height=1).pack(fill="x")
        self.status_lbl = tk.Label(self.root, text="● 대기 중",
                                   font=("SF Pro Text", 9),
                                   bg=c["bg"], fg=c["muted"])
        self.status_lbl.pack(side="left", padx=12, pady=4)

    def _scroll(self, e):
        if e.num == 4:
            self.canvas.yview_scroll(-1, "units")
        elif e.num == 5:
            self.canvas.yview_scroll(1, "units")
        elif e.delta:
            # 트랙패드는 delta가 작으므로(±3~15), 120 단위 마우스 휠과 구분 처리
            if abs(e.delta) >= 120:
                self.canvas.yview_scroll(int(-1 * e.delta / 120), "units")
            else:
                self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def _scroll_x(self, e):
        if e.num == 6:
            self.canvas.xview_scroll(-1, "units")
        elif e.num == 7:
            self.canvas.xview_scroll(1, "units")
        elif e.delta:
            if abs(e.delta) >= 120:
                self.canvas.xview_scroll(int(-1 * e.delta / 120), "units")
            else:
                self.canvas.xview_scroll(-1 if e.delta > 0 else 1, "units")

    def _clear_ph(self, e):
        if self.search_entry.get() == "단축키 검색...":
            self.search_entry.delete(0, "end")
            self.search_entry.config(fg=self.c["text"])

    def _set_ph(self, e):
        if not self.search_entry.get():
            self.search_entry.insert(0, "단축키 검색...")
            self.search_entry.config(fg=self.c["muted"])

    def _on_search(self, *_):
        v = self.search_var.get()
        self.filter_text = "" if v == "단축키 검색..." else v.lower()
        if self.current_app:
            self._render(self.current_app)

    # ── 앱 전환 ──────────────────────────────────────────────
    def _switch_app(self, app_name: str):
        self.current_app = app_name
        self.app_name_lbl.config(text=app_name)
        self.app_icon_lbl.config(text="⏳")
        self.count_lbl.config(text="")
        self.badge_lbl.config(text="")
        self.status_lbl.config(text=f"● {app_name} 감지됨", fg=self.c["green"])

        if app_name in self.menu_cache:
            self._render(app_name)
            return

        self._set_loading(True)
        read_menu_async(app_name, self._on_menu_loaded)

    def _on_menu_loaded(self, app_name, menu_data):
        self.menu_cache[app_name] = menu_data
        self.root.after(0, self._after_loaded, app_name)

    def _after_loaded(self, app_name):
        self._set_loading(False)
        if app_name == self.current_app:
            self._render(app_name)

    def _set_loading(self, on: bool):
        self.loading = on
        if on:
            self._animate()
        else:
            self.loading_lbl.config(text="")

    def _animate(self):
        frames = ["  ◌ 메뉴바 읽는 중.", "  ◌ 메뉴바 읽는 중..", "  ◌ 메뉴바 읽는 중..."]
        idx = [0]
        def tick():
            if self.loading:
                self.loading_lbl.config(text=frames[idx[0] % 3])
                idx[0] += 1
                self.root.after(400, tick)
        tick()

    # ── 렌더링 ───────────────────────────────────────────────
    def _render(self, app_name: str):
        for w in self.sf2.winfo_children():
            w.destroy()

        merged = self._merge(app_name)

        # 소스 배지
        sources = []
        if app_name in self.menu_cache and self.menu_cache[app_name].get("categories"):
            sources.append("🔍 메뉴바 자동")
        if app_name in self.builtin:
            sources.append("📦 내장 DB")
        if app_name in self.user:
            sources.append("✏️ 사용자")
        self.badge_lbl.config(
            text="  " + "  ·  ".join(sources) if sources else "  데이터 없음",
            fg=self.c["accent"] if sources else self.c["red"])

        # 아이콘
        icon = "📱"
        for db in [self.user.get(app_name,{}), self.builtin.get(app_name,{})]:
            if db.get("icon"):
                icon = db["icon"]; break
        self.app_icon_lbl.config(text=icon)

        if not merged:
            self._render_empty(app_name)
            return

        shown = total = 0
        for cat_name, shortcuts in merged.items():
            filtered = shortcuts
            if self.filter_text:
                filtered = [s for s in shortcuts
                            if self.filter_text in s["key"].lower()
                            or self.filter_text in s["desc"].lower()]
            total += len(shortcuts)
            shown += len(filtered)
            if not filtered: continue

            ch = tk.Frame(self.sf2, bg=self.c["bg"])
            ch.pack(fill="x", padx=12, pady=(10,2))
            tk.Label(ch, text=cat_name.upper(), font=("SF Pro Text", 9, "bold"),
                     bg=self.c["bg"], fg=self.c["cat"]).pack(side="left")
            tk.Frame(ch, bg=self.c["border"], height=1).pack(
                side="left", fill="x", expand=True, padx=(8,0), pady=5)

            for s in filtered:
                row = tk.Frame(self.sf2, bg=self.c["card"], pady=7)
                row.pack(fill="x", padx=12, pady=2)
                tk.Label(row, text=s["key"], font=("SF Mono", 11, "bold"),
                         bg=self.c["key_bg"], fg=self.c["key_fg"],
                         padx=8, pady=3, relief="flat").pack(side="left", padx=(10,8))
                tk.Label(row, text=s["desc"], font=("SF Pro Text", 11),
                         bg=self.c["card"], fg=self.c["text"],
                         anchor="w").pack(side="left", fill="x", expand=True)

        self.count_lbl.config(
            text=f"{shown}/{total}" if self.filter_text else f"{total}개")
        self.canvas.yview_moveto(0)

    def _render_empty(self, app_name):
        f = tk.Frame(self.sf2, bg=self.c["bg"])
        f.pack(fill="x", padx=16, pady=40)
        tk.Label(f, text="❓", font=("SF Pro Display", 40),
                 bg=self.c["bg"], fg=self.c["muted"]).pack()
        tk.Label(f, text=f"'{app_name}'",
                 font=("SF Pro Display", 14, "bold"),
                 bg=self.c["bg"], fg=self.c["text"]).pack(pady=(8,4))
        tk.Label(f, text="메뉴바에 단축키가 없거나\n접근성 권한이 필요합니다.",
                 font=("SF Pro Text", 11),
                 bg=self.c["bg"], fg=self.c["muted"], justify="center").pack()
        tk.Label(f, text="시스템 설정 → 개인정보 → 접근성 → 터미널 ON",
                 font=("SF Pro Text", 10),
                 bg=self.c["bg"], fg=self.c["orange"], justify="center").pack(pady=(8,16))
        tk.Button(f, text="✏️ 직접 추가",
                  font=("SF Pro Text", 12),
                  bg=self.c["accent"], fg="white",
                  relief="flat", padx=16, pady=8,
                  cursor="hand2", command=self._open_editor).pack()

    def _merge(self, app_name: str) -> dict:
        merged = {}
        for db in [
            self.menu_cache.get(app_name, {}).get("categories", {}),
            self.builtin.get(app_name, {}).get("categories", {}),
            self.user.get(app_name, {}).get("categories", {}),
        ]:
            for cat, items in db.items():
                merged.setdefault(cat, []).extend(items)
        return merged

    # ── 앱 감지 루프 ─────────────────────────────────────────
    def _start_monitor(self):
        IGNORE = {"ShortcutOverlay", "Python", "python3", "osascript"}
        def loop():
            while self.monitoring:
                if not self.pinned:
                    app = get_active_app()
                    if app and app != self.current_app and app not in IGNORE:
                        self.root.after(0, self._switch_app, app)
                time.sleep(1.5)
        threading.Thread(target=loop, daemon=True).start()

    # ── 버튼 액션 ────────────────────────────────────────────
    def _refresh(self):
        if self.current_app:
            clear_cache(self.current_app)
            self.menu_cache.pop(self.current_app, None)
            self._switch_app(self.current_app)

    def _toggle_pin(self):
        self.pinned = not self.pinned
        self.status_lbl.config(
            text=f"📌 {self.current_app}에 고정됨" if self.pinned else "● 앱 감지 중",
            fg=self.c["accent"] if self.pinned else self.c["muted"])

    def _open_editor(self):
        EditorWindow(self.root, self.current_app, self.user,
                     self._on_user_updated, self.c)

    def _on_user_updated(self, new_user):
        self.user = new_user
        save_user(self.user)
        if self.current_app:
            self._render(self.current_app)

    # ── 메뉴바 아이콘 ────────────────────────────────────────
    def _setup_menubar(self):
        # 창 닫기(X) / Command+Q / Command+W → 종료 대신 숨기기
        self.root.protocol("WM_DELETE_WINDOW", self.toggle_window)
        try:
            self.root.createcommand("::tk::mac::Quit", self.toggle_window)
        except Exception:
            pass
        self.root.bind_all("<Command-w>", lambda e: self.toggle_window())
        self.window_visible = True

        if not MENUBAR_OK:
            return

        # 상태바 아이콘
        self._sb = NSStatusBar.systemStatusBar()
        self._si = self._sb.statusItemWithLength_(NSVariableStatusItemLength)
        self._si.setTitle_("⌨️")
        self._si.setHighlightMode_(True)

        # 메뉴
        menu = NSMenu.alloc().init()
        self._toggle_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "단축키 숨기기", "toggleWindow:", "")
        quit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "종료", "quitApp:", "")

        self._delegate = _StatusBarDelegate.alloc().init()
        self._delegate._overlay = self
        for item in [self._toggle_item, quit_item]:
            item.setTarget_(self._delegate)
        menu.addItem_(self._toggle_item)
        menu.addItem_(NSMenuItem.separatorItem())
        menu.addItem_(quit_item)
        self._si.setMenu_(menu)

    def _setup_cmd_key_monitor(self):
        """Command 키 상태 폴링 — 메인 스레드(tkinter after)에서 실행"""
        self._cmd_key_shown = False
        self._prev_cmd = False
        self.root.after(200, self._poll_cmd_key)

    def _poll_cmd_key(self):
        if not self.monitoring:
            return
        try:
            cmd_pressed = _cmd_key_pressed()
            if cmd_pressed != self._prev_cmd:
                self._prev_cmd = cmd_pressed
                if cmd_pressed:
                    self._cmd_key_shown = True
                    self._show_for_cmd()
                elif self._cmd_key_shown:
                    self._cmd_key_shown = False
                    self._hide_for_cmd()
        except Exception:
            pass
        self.root.after(50, self._poll_cmd_key)

    def _show_for_cmd(self):
        merged = self._merge(self.current_app) if self.current_app else {}
        self.cmd_overlay.show(self.current_app or "", merged)

    def _hide_for_cmd(self):
        self.cmd_overlay.hide()

    def toggle_window(self):
        if self.window_visible:
            self.root.withdraw()
            self.window_visible = False
            if MENUBAR_OK:
                self._toggle_item.setTitle_("단축키 보기")
        else:
            if MENUBAR_OK:
                NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            self.root.deiconify()
            self.root.lift()
            self.window_visible = True
            if MENUBAR_OK:
                self._toggle_item.setTitle_("단축키 숨기기")

    def run(self):
        self.root.mainloop()
        self.monitoring = False


# ── 편집기 창 ────────────────────────────────────────────────
class EditorWindow:
    def __init__(self, parent, app_name, user_db, callback, c):
        self.win = tk.Toplevel(parent)
        self.win.title("단축키 편집")
        self.win.geometry("480x520")
        self.win.configure(bg=c["bg"])
        self.win.attributes("-topmost", True)
        self.win.grab_set()
        self.app_name = app_name
        self.user_db  = user_db
        self.callback = callback
        self.c = c
        self._build()

    def _build(self):
        c = self.c
        hdr = tk.Frame(self.win, bg=c["header"], pady=14)
        hdr.pack(fill="x")
        tk.Label(hdr, text="✏️  단축키 편집",
                 font=("SF Pro Display", 14, "bold"),
                 bg=c["header"], fg=c["text"]).pack(padx=16, anchor="w")
        tk.Label(hdr, text="메뉴바에 없는 단축키를 직접 추가하세요",
                 font=("SF Pro Text", 10),
                 bg=c["header"], fg=c["muted"]).pack(padx=16, anchor="w")

        form = tk.Frame(self.win, bg=c["bg"], pady=8)
        form.pack(fill="x", padx=16)

        for label, attr, default in [
            ("앱 이름",        "app_e",  self.app_name or ""),
            ("카테고리",       "cat_e",  "나만의 단축키"),
            ("아이콘 (이모지)", "icon_e", "📱"),
        ]:
            tk.Label(form, text=label, font=("SF Pro Text", 10, "bold"),
                     bg=c["bg"], fg=c["muted"]).pack(anchor="w")
            e = tk.Entry(form, font=("SF Pro Text", 12),
                         bg=c["key_bg"], fg=c["text"],
                         relief="flat", insertbackground=c["accent"])
            e.pack(fill="x", pady=(2,8), ipady=6)
            e.insert(0, default)
            setattr(self, attr, e)

        tk.Label(form, text="단축키 목록 (키|설명, 한 줄에 하나)",
                 font=("SF Pro Text", 10, "bold"),
                 bg=c["bg"], fg=c["muted"]).pack(anchor="w")
        tk.Label(form, text="예) ⌘K|빠른 이동    ⌃R|히스토리 검색",
                 font=("SF Pro Text", 9),
                 bg=c["bg"], fg=c["cat"]).pack(anchor="w")
        self.text = tk.Text(form, font=("SF Mono", 11),
                            bg=c["key_bg"], fg=c["text"],
                            relief="flat", insertbackground=c["accent"], height=9)
        self.text.pack(fill="x", pady=(4,8))

        if self.app_name and self.app_name in self.user_db:
            d = self.user_db[self.app_name]
            self.icon_e.delete(0, "end")
            self.icon_e.insert(0, d.get("icon", "📱"))
            lines = [f"{s['key']}|{s['desc']}"
                     for cat, items in d.get("categories",{}).items()
                     for s in items]
            self.text.insert("1.0", "\n".join(lines))

        bf = tk.Frame(self.win, bg=c["bg"], pady=8)
        bf.pack(fill="x", padx=16)
        tk.Button(bf, text="저장", font=("SF Pro Text", 12, "bold"),
                  bg=c["accent"], fg="white", relief="flat",
                  padx=20, pady=8, cursor="hand2",
                  command=self._save).pack(side="right", padx=4)
        tk.Button(bf, text="취소", font=("SF Pro Text", 12),
                  bg=c["key_bg"], fg=c["text"], relief="flat",
                  padx=20, pady=8, cursor="hand2",
                  command=self.win.destroy).pack(side="right", padx=4)

    def _save(self):
        app  = self.app_e.get().strip()
        cat  = self.cat_e.get().strip() or "나만의 단축키"
        icon = self.icon_e.get().strip() or "📱"
        raw  = self.text.get("1.0", "end").strip()
        if not app:
            messagebox.showwarning("오류", "앱 이름을 입력하세요.", parent=self.win)
            return
        shortcuts = [{"key": k.strip(), "desc": d.strip()}
                     for line in raw.splitlines() if "|" in line
                     for k, d in [line.split("|", 1)]]
        self.user_db.setdefault(app, {"icon": icon, "categories": {}})
        self.user_db[app]["icon"] = icon
        self.user_db[app]["categories"][cat] = shortcuts
        self.callback(self.user_db)
        self.win.destroy()


if __name__ == "__main__":
    ShortcutOverlay().run()
