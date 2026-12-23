# syntax=docker/dockerfile:1
# Bengi Laboratuvarı kum imajı: ağsız Python çalışma ortamı (Jupyter çekirdeği + bilim + CAD).
# Derleme: docker build -t bengi-lab-kum laboratuvar/sunucu/imajlar/kum
# Servis kabı şöyle açar: docker run -i --rm --network none --read-only --tmpfs /tmp ... -v <proje>:/calisma bengi-lab-kum
#
# Kurumsal bir vekil sunucunun arkasında derleniyorsa (yalnız geliştirme), sertifika gizli olarak verilebilir:
#   docker build --network host --build-arg HTTPS_PROXY=... --secret id=ekca,src=/yol/ca.crt -t bengi-lab-kum .
FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

# OCP (OpenCascade) ve VTK için OpenGL/X kütüphaneleri; ekransız çizim için OSMesa ve EGL.
# (Yalnız geliştirme: "ekca" gizlisi verilmişse apt geçici olarak HTTPS ve o sertifikayla çalışır; imajda kalmaz.)
RUN --mount=type=secret,id=ekca,required=false \
    if [ -f /run/secrets/ekca ]; then \
      cp /run/secrets/ekca /usr/local/share/ca-certificates/ekca.crt && update-ca-certificates >/dev/null \
      && sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources; \
    fi; \
    apt-get update \
 && apt-get install -y --no-install-recommends \
      libgl1 libglu1-mesa libegl1 libosmesa6 libxrender1 libxext6 libsm6 libx11-6 libxcursor1 libxft2 \
      libxinerama1 libxi6 libxrandr2 libglib2.0-0 libgomp1 libfontconfig1 fonts-dejavu-core \
      libnss3 libexpat1 \
 && rm -rf /var/lib/apt/lists/* \
 && if [ -f /usr/local/share/ca-certificates/ekca.crt ]; then \
      rm -f /usr/local/share/ca-certificates/ekca.crt && update-ca-certificates --fresh >/dev/null \
      && sed -i 's|https://deb.debian.org|http://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources; \
    fi

COPY gereksinimler.txt /opt/kum/gereksinimler.txt
RUN --mount=type=secret,id=ekca,required=false \
    if [ -f /run/secrets/ekca ]; then export PIP_CERT=/run/secrets/ekca; fi; \
    pip install --upgrade pip \
 && pip install -r /opt/kum/gereksinimler.txt \
 && python -m ipykernel install --sys-prefix --name python3 --display-name "Python 3 (kum)"

# Kum içi yardımcılar: çekirdek sunucusu ve CAD kütüphanesi (lab_cad)
COPY kum_sunucu.py /opt/kum/kum_sunucu.py
COPY lab_cad /opt/kum/lab_cad
COPY saglik.py /opt/kum/saglik.py

ENV PYTHONPATH=/opt/kum \
    MPLBACKEND=module://matplotlib_inline.backend_inline \
    PYVISTA_OFF_SCREEN=true \
    VTK_DEFAULT_OPENGL_WINDOW=vtkOSOpenGLRenderWindow \
    JAX_PLATFORMS=cpu \
    HOME=/tmp/ev \
    MPLCONFIGDIR=/tmp/ev/mpl

# Numba, Matplotlib yazı tipi önbelleği ve ilk içe aktarmalar derleme sırasında ısınsın; imaj gerçekten açılabiliyor mu
# diye de denetler (bir paket bozuksa derleme burada düşer).
RUN mkdir -p /tmp/ev && python /opt/kum/saglik.py && rm -rf /tmp/ev /tmp/*

RUN useradd -m -u 1000 kum
WORKDIR /calisma
CMD ["python", "/opt/kum/kum_sunucu.py", "--dizin", "/calisma"]
