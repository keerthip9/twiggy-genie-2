#!/usr/bin/env bash
set -e
uvicorn app.core:app --host 0.0.0.0 --port 8000
