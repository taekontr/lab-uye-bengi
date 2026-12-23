# syntax=docker/dockerfile:1
# Bengi Laboratuvarı Lean imajı: Lean 4 + Mathlib (önceden derlenmiş önbellekle) + leanprover-community/repl.
# Derleme (internet ve GitHub erişimi gerekir; ~15 dk, imaj ~6 GB):
#   docker build -t bengi-lab-lean laboratuvar/sunucu/imajlar/lean
# Sürüm değiştirmek için: --build-arg MATHLIB_SURUM=v4.xx.0 --build-arg REPL_SURUM=v4.xx.0 (ikisi aynı Lean sürümü olmalı)
# Servis kabı şöyle açar: docker run -i --rm --network none --read-only --tmpfs /tmp bengi-lab-lean
FROM debian:trixie-slim

ARG MATHLIB_SURUM=v4.19.0
ARG REPL_SURUM=v4.19.0
ENV DEBIAN_FRONTEND=noninteractive \
    ELAN_HOME=/opt/elan \
    PATH=/opt/elan/bin:$PATH

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git xz-utils \
 && rm -rf /var/lib/apt/lists/*

# elan (Lean sürüm yöneticisi); araç zinciri mathlib'in lean-toolchain dosyasından gelir
RUN curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -o /tmp/elan-init.sh \
 && sh /tmp/elan-init.sh -y --default-toolchain none --no-modify-path \
 && rm /tmp/elan-init.sh

# Mathlib: kaynak + önceden derlenmiş .olean önbelleği (lake exe cache get)
RUN git clone --depth 1 --branch "${MATHLIB_SURUM}" https://github.com/leanprover-community/mathlib4.git /opt/mathlib4
WORKDIR /opt/mathlib4
RUN lake exe cache get \
 && lake build Mathlib 2>&1 | tail -n 3

# REPL: Mathlib ile aynı araç zinciriyle derlenir
RUN git clone --depth 1 --branch "${REPL_SURUM}" https://github.com/leanprover-community/repl.git /opt/repl \
 && cp /opt/mathlib4/lean-toolchain /opt/repl/lean-toolchain \
 && cd /opt/repl && lake build

# Çalışma anında elan ve lake'e gerek kalmasın (salt okunur kök, ağ yok): LEAN_PATH ve araç zinciri yolu sabitlenir
RUN cd /opt/mathlib4 && lake env printenv LEAN_PATH > /opt/lean_path \
 && ln -s "/opt/elan/toolchains/$(ls /opt/elan/toolchains | head -n 1)" /opt/lean-arac-zinciri \
 && chmod -R a+rX /opt
COPY repl_calistir.sh /opt/repl_calistir.sh
RUN chmod 755 /opt/repl_calistir.sh

# Duman denetimi: REPL açılıyor, Mathlib yükleniyor, basit bir teorem kapanıyor
RUN printf '{"cmd": "import Mathlib\\ntheorem bengi_deneme : (2 : ℕ) + 2 = 4 := by norm_num"}\n\n' \
      | /opt/repl_calistir.sh > /tmp/duman.json \
 && grep -q '"env"' /tmp/duman.json \
 && ! grep -q '"severity": *"error"' /tmp/duman.json \
 && rm /tmp/duman.json

RUN useradd -m -u 1000 lean
USER 1000
WORKDIR /tmp
CMD ["/opt/repl_calistir.sh"]
