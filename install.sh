#!/usr/bin/env bash
# Ставит скилл unorouter-subagents для Claude Code (~/.claude/skills) и Codex (~/.agents/skills).
# Старую версию скилла, если была, сохраняет рядом с меткой времени. Ничего не скачивает.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)/skills/unorouter-subagents"
[ -f "$SRC/SKILL.md" ] || { echo "Не найден $SRC/SKILL.md — запустите install.sh из папки репозитория"; exit 1; }
STAMP="$(date +%Y%m%d-%H%M%S)"

for ROOT in "$HOME/.claude/skills" "$HOME/.agents/skills"; do
  DEST="$ROOT/unorouter-subagents"
  mkdir -p "$ROOT"
  if [ -e "$DEST" ]; then
    mv "$DEST" "$DEST.backup-$STAMP"
    echo "Старая версия сохранена: $DEST.backup-$STAMP"
  fi
  cp -R "$SRC" "$DEST"
  chmod +x "$DEST/scripts/uno.py"
  echo "Скилл установлен: $DEST"
done

echo
echo "Дальше: сохраните ключ UnoRouter (ввод скрытый):"
echo "  python3 ~/.claude/skills/unorouter-subagents/scripts/uno.py setup"
echo "и проверьте установку:"
echo "  python3 ~/.claude/skills/unorouter-subagents/scripts/uno.py doctor"
