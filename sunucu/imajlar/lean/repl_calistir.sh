#!/bin/sh
# Lean REPL'i elan/lake olmadan başlatır: stdin/stdout JSON komutları (her komut + boş satır).
export LEAN_PATH="$(cat /opt/lean_path)"
export PATH="/opt/lean-arac-zinciri/bin:$PATH"
cd /opt/mathlib4 || exit 1
exec /opt/repl/.lake/build/bin/repl
