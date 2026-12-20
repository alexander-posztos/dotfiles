#!/bin/sh
# Symlink every skill in this folder into ~/.agents/skills (shared across all harnesses).
cd "$(dirname "$0")"
mkdir -p ~/.agents/skills
for d in */; do
  [ -f "$d/SKILL.md" ] || continue
  ln -sfn "$PWD/$d" ~/.agents/skills/"$(basename "$d")"
done
