#!/bin/bash
# ────────────────────────────────────────────────
# ShortcutOverlay — macOS .app 빌드 스크립트
# 실행: bash build.sh
# ────────────────────────────────────────────────

set -e
cd "$(dirname "$0")"

echo ""
echo "⌨️  ShortcutOverlay .app 빌드 시작"
echo "──────────────────────────────────"

# ── 1. Python 확인 ──────────────────────────────
if ! command -v python3 &>/dev/null; then
  echo "❌ Python3가 없습니다."
  echo "   https://www.python.org 에서 설치 후 다시 실행하세요."
  exit 1
fi
echo "✅ Python: $(python3 --version)"

# ── 2. Homebrew 확인 ────────────────────────────
if ! command -v brew &>/dev/null; then
  echo ""
  echo "📦 Homebrew 설치 중 (최초 1회)..."
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
fi

# ── 3. tkinter 확인 ─────────────────────────────
if ! python3 -c "import tkinter" 2>/dev/null; then
  echo "📦 tkinter 설치 중..."
  brew install python-tk
fi

# ── 4. PyInstaller 확인 ─────────────────────────
if ! python3 -c "import PyInstaller" 2>/dev/null; then
  echo "📦 PyInstaller 설치 중..."
  pip3 install pyinstaller
fi

echo ""
echo "🔨 .app 빌드 중... (1~2분 소요)"
echo ""

# ── 5. 빌드 ─────────────────────────────────────
python3 -m PyInstaller ShortcutOverlay.spec \
  --noconfirm \
  --clean

# ── 6. 결과 확인 ─────────────────────────────────
APP="dist/ShortcutOverlay.app"
if [ -d "$APP" ]; then
  echo ""
  echo "────────────────────────────────────────"
  echo "✅ 빌드 성공!"
  echo ""
  echo "📁 앱 위치:"
  echo "   $(pwd)/dist/ShortcutOverlay.app"
  echo ""
  echo "👉 다음 단계:"
  echo "   1. dist 폴더 안의 ShortcutOverlay.app을"
  echo "      응용 프로그램 폴더로 복사하세요"
  echo "   2. 처음 실행 시 접근성 권한 허용 필요:"
  echo "      시스템 설정 → 개인정보 → 접근성"
  echo "      → ShortcutOverlay 추가 후 ON"
  echo ""

  # Finder에서 열기 (선택)
  read -p "지금 Finder에서 앱 폴더를 열까요? (y/n) " -n 1 -r
  echo ""
  if [[ $REPLY =~ ^[Yy]$ ]]; then
    open dist/
  fi
else
  echo "❌ 빌드 실패. 위 오류 메시지를 확인하세요."
  exit 1
fi
