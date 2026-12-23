"""leanprover-community/repl protokolünü taklit eden sahte REPL (testler için).

Kurallar (komut metnine bakar): 'import Mathlib' → ortam; 'sorry' → uyarı + sorries; 'HATA' → hata mesajı;
'BEKLE' → sonsuza kadar bekler; '#print axioms X' → X 'kotu' içeriyorsa standart dışı aksiyom; 'CIK' → süreç kapanır.
"""
import json
import re
import sys
import time

env = -1


def oku():
    satirlar = []
    for satir in sys.stdin:
        if satir.strip() == "":
            if satirlar:
                return "".join(satirlar)
            continue
        satirlar.append(satir)
    return "".join(satirlar) if satirlar else None


while True:
    ham = oku()
    if ham is None:
        break
    k = json.loads(ham)
    cmd = k.get("cmd", "")
    if "env" in k and not (0 <= k["env"] <= env):
        cevap = {"message": f"Unknown environment {k['env']}"}
    elif "CIK" in cmd:
        sys.exit(3)
    elif "BEKLE" in cmd:
        time.sleep(3600)
        continue
    elif cmd.startswith("#print axioms"):
        mesajlar = []
        for ad in re.findall(r"#print axioms (\S+)", cmd):
            if "kotu" in ad:
                mesajlar.append({"severity": "info", "pos": {"line": 1, "column": 0},
                                 "data": f"'{ad}' depends on axioms: [propext, Classical.choice, Quot.sound, Lean.ofReduceBool]"})
            elif "yalin" in ad:
                mesajlar.append({"severity": "info", "pos": {"line": 1, "column": 0},
                                 "data": f"'{ad}' does not depend on any axioms"})
            else:
                mesajlar.append({"severity": "info", "pos": {"line": 1, "column": 0},
                                 "data": f"'{ad}' depends on axioms: [propext]"})
        env += 1
        cevap = {"env": env, "messages": mesajlar}
    else:
        env += 1
        cevap = {"env": env}
        if "HATA" in cmd:
            satir = next(i for i, s in enumerate(cmd.split("\n"), 1) if "HATA" in s)
            cevap["messages"] = [{"severity": "error", "pos": {"line": satir, "column": 2},
                                  "endPos": {"line": satir, "column": 6},
                                  "data": "unsolved goals\nx : ℕ\n⊢ x + 0 = x"}]
        elif "sorry" in cmd:
            cevap["messages"] = [{"severity": "warning", "pos": {"line": 2, "column": 0},
                                  "data": "declaration uses 'sorry'"}]
            cevap["sorries"] = [{"pos": {"line": 2, "column": 4}, "goal": "⊢ 1 + 1 = 2"}]
    sys.stdout.write(json.dumps(cevap, ensure_ascii=False, indent=2) + "\n\n")
    sys.stdout.flush()
