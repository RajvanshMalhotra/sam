#!/usr/bin/env bash
# One-time HPC setup. Re-running skips anything already installed.
set -euo pipefail
source "$(dirname "$0")/env.sh"
mkdir -p "$SAM_LARGE" && chmod 700 "$SAM_LARGE"
cd "$SAM_LARGE"

# uv (user-local)
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh

# JDK 17 (the system java has no javac)
if [ ! -x "$JAVA_HOME/bin/javac" ]; then
  curl -L -o jdk17.tar.gz "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jdk/hotspot/normal/eclipse"
  mkdir -p jdk-17 && tar -xzf jdk17.tar.gz -C jdk-17 --strip-components=1 && rm jdk17.tar.gz
fi

# Android SDK (command-line only)
if [ ! -d "$ANDROID_HOME/platforms/android-35" ]; then
  if [ ! -x "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" ]; then
    mkdir -p "$ANDROID_HOME/cmdline-tools"
    curl -L -o clt.zip "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip"
    rm -rf "$ANDROID_HOME/cmdline-tools/cmdline-tools"
    unzip -q -o clt.zip -d "$ANDROID_HOME/cmdline-tools" && rm clt.zip
    mv "$ANDROID_HOME/cmdline-tools/cmdline-tools" "$ANDROID_HOME/cmdline-tools/latest"
  fi
  # process substitution, not a pipe: `yes` dying of SIGPIPE must not trip pipefail
  "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" --sdk_root="$ANDROID_HOME" --licenses < <(yes) >/dev/null
  "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" --sdk_root="$ANDROID_HOME" \
    "platform-tools" "platforms;android-35" "build-tools;35.0.0"
fi

# Gradle distribution (only used once to generate the wrapper)
if [ ! -x "$SAM_LARGE/gradle-8.11.1/bin/gradle" ]; then
  curl -L -o gradle.zip "https://services.gradle.org/distributions/gradle-8.11.1-bin.zip"
  unzip -q -o gradle.zip -d "$SAM_LARGE" && rm gradle.zip
fi

# Postgres 16 as a user process. (Rootless Podman can't unpack images here: no subuid mapping.)
# Unix socket only, inside the 700 SAM_LARGE dir, so other users of this shared host can't connect.
PG="$SAM_LARGE/pg"
if [ ! -x "$PG/bin/pg_ctl" ]; then
  /opt/anaconda3/bin/conda create -y -q -p "$PG" -c conda-forge "postgresql=16" >/dev/null
fi
if [ ! -d "$SAM_LARGE/pgdata" ]; then
  "$PG/bin/initdb" -D "$SAM_LARGE/pgdata" -U sam --auth=trust >/dev/null
fi
if ! "$PG/bin/pg_ctl" -D "$SAM_LARGE/pgdata" status >/dev/null 2>&1; then
  "$PG/bin/pg_ctl" -D "$SAM_LARGE/pgdata" -l "$SAM_LARGE/pg.log" -w \
    -o "-p 5433 -k $SAM_LARGE -c listen_addresses=''" start >/dev/null
fi
"$PG/bin/psql" -h "$SAM_LARGE" -p 5433 -U sam -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='sam'" | grep -q 1 \
  || "$PG/bin/createdb" -h "$SAM_LARGE" -p 5433 -U sam sam
echo "bootstrap ok: SAM_LARGE=$SAM_LARGE"
