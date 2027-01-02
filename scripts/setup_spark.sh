#!/usr/bin/env bash
# Run once after download approval, from Ubuntu x86_64 or standard Linux CI.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .runtime/jars
mkdir -p .runtime/tmp
export TMPDIR="$PWD/.runtime/tmp"
if [[ ! -x .runtime/java/bin/java ]] && ! java -version 2>&1 | grep -q 'version "17\.'; then
    url=https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jre_x64_linux_hotspot_17.0.21.1_2.tar.gz
    stage=$(mktemp -d .runtime/jre.XXXXXX)
    curl -fsSL --retry 2 "$url" -o "$stage/java.tar.gz"
    echo "5a092a0bc21de4c3d855480edd7945be9cfe157b38cdb84dac280511893bb009  $stage/java.tar.gz" | sha256sum -c -
    mkdir "$stage/java"
    tar -xzf "$stage/java.tar.gz" --strip-components=1 -C "$stage/java"
    mv -T "$stage/java" .runtime/java
    unlink "$stage/java.tar.gz"
    rmdir "$stage"
fi
if [[ ! -x .venv-spark/bin/python ]]; then
    python3 -m venv .venv-spark
fi
if [[ -z "${GITHUB_ACTIONS:-}" ]]; then export PIP_NO_CACHE_DIR=1; fi
.venv-spark/bin/python -m pip install --index-url https://pypi.org/simple --require-hashes --disable-pip-version-check -q -r requirements-spark.txt
.venv-spark/bin/python -m pip check
jar() {
    local dest=".runtime/jars/$1-4.0.1.jar"
    if [[ ! -f "$dest" ]]; then
        curl -fsSL --retry 2 "https://repo.maven.apache.org/maven2/io/delta/$1/4.0.1/$1-4.0.1.jar" -o "$dest.part"
        echo "$2  $dest.part" | sha1sum -c -
        mv "$dest.part" "$dest"
    fi
    echo "$2  $dest" | sha1sum -c -
}
jar delta-spark_2.13 3e469898dc4ed083c735ae360beb063adcd12e9d
jar delta-storage ebc5384d953c1d70d0ce4ceee42892da74051a81
