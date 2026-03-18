#!/bin/bash
# ShortcutOverlay 실행 스크립트

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "⌨️  ShortcutOverlay 시작 중..."
echo ""

# Python 확인
if ! command -v python3 &> /dev/null; then
    echo "❌ Python3이 설치되어 있지 않습니다."
    echo "   https://www.python.org 에서 설치해주세요."
    exit 1
fi

# tkinter 확인
if ! python3 -c "import tkinter" 2>/dev/null; then
    echo "⚠️  tkinter가 없습니다. 설치 시도 중..."
    if command -v brew &> /dev/null; then
        brew install python-tk
    else
        echo "❌ Homebrew가 없습니다. https://brew.sh 에서 설치 후"
        echo "   'brew install python-tk' 를 실행해주세요."
        exit 1
    fi
fi

# 접근성 권한 안내
echo "📋 앱 자동 감지를 위해 접근성 권한이 필요합니다."
echo "   시스템 설정 → 개인 정보 보호 및 보안 → 접근성"
echo "   → 터미널 추가 후 토글 ON"
echo ""
echo "✅ 앱 실행!"
echo "   (종료하려면 창을 닫거나 Ctrl+C)"
echo ""

cd "$SCRIPT_DIR"
python3 app.py
