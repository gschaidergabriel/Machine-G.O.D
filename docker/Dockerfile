# Machine G.O.D. in a container: the container runs the installer once (into the /data volume), then the VM.
# Needs /dev/kvm from the host. Build from the repo root:  docker build -f docker/Dockerfile -t machine-god .
FROM debian:trixie-slim
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      qemu-system-x86 qemu-utils e2fsprogs fakeroot dpkg python3 python3-pil curl ca-certificates \
      zstd xz-utils openssl util-linux procps \
 && rm -rf /var/lib/apt/lists/*
COPY . /opt/machine-god/src
RUN ln -s /opt/machine-god/src/install.sh /usr/local/bin/machine-god-install
COPY docker/entrypoint.sh /usr/local/bin/machine-god-entrypoint
RUN chmod 755 /opt/machine-god/src/install.sh /usr/local/bin/machine-god-entrypoint
ENV HOME=/data/home MG_PREFIX=/data/machine-god
VOLUME /data
ENTRYPOINT ["machine-god-entrypoint"]
