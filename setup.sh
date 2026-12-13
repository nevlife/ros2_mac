#!/usr/bin/env bash
# Set up and build everything from a fresh clone: ./setup.sh [step...]
# Steps, in order: brew venv src ext underlay ws mac. No argument runs all of them.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

step_brew() {
  brew bundle --no-upgrade --file "$ROOT/Brewfile"
  "$(brew --prefix rustup)/bin/rustup" toolchain install stable --profile minimal
}

step_venv() {
  [ -d .venv ] || "$(brew --prefix python@3.12)/bin/python3.12" -m venv .venv
  .venv/bin/pip install -q -r requirements-mac.txt
}

# Applies patches/<layer>/<repo>/*.patch to the checkout named <repo>; skips applied ones.
apply_patches() {
  local layer=$1 src=$1/src dir name repo patch
  for dir in patches/"$layer"/*/; do
    [ -d "$dir" ] || continue
    name=$(basename "$dir")
    for repo in "$src"/*/"$name"; do
      [ -d "$repo" ] || continue
      for patch in "$dir"*.patch; do
        if git -C "$repo" apply --reverse --check "$ROOT/$patch" 2>/dev/null; then
          continue
        fi
        git -C "$repo" apply "$ROOT/$patch"
        echo "setup.sh: applied $patch to $repo"
      done
    done
  done
}

step_src() {
  local layer list
  for layer in underlay ws mac; do
    case $layer in
      underlay) list=underlay.repos ;;
      ws) list=overlay.repos ;;
      mac) list=mac.repos ;;
    esac
    mkdir -p "$layer/src"
    .venv/bin/vcs import --recursive --input "$list" "$layer/src"
    apply_patches "$layer"
  done
}

step_ext() {
  ./ext.sh opencv
  ./ext.sh boost_python
}

steps=("$@")
[ ${#steps[@]} -gt 0 ] || steps=(brew venv src ext underlay ws mac)
for s in "${steps[@]}"; do
  echo "setup.sh: step $s"
  case $s in
    brew | venv | src | ext) "step_$s" ;;
    underlay | ws | mac) ./build.sh "$s" ;;
    *) echo "setup.sh: unknown step '$s'" >&2; exit 2 ;;
  esac
done
