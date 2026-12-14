#!/bin/sh
set -e
cp -R "$(dirname "$0")/files/." .
chmod +x bin/* 2>/dev/null || true
