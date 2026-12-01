#!/bin/bash
# Purpose: Automate performance data upload to PACE
# Author: Sarat Sreepathi (sarat@ornl.gov)
# Adapted from E3SM-Project/E3SM_test_scripts/jenkins/compy_pace.sh

set -e -o pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
archive_processor="$script_dir/e3sm_perf_archive.perl"
pace_uploader="$script_dir/../../client/pace-upload3"
CIME_MACHINE=compy
PERF_ARCHIVE_DIR=/compyfs/performance_archive
OLD_PERF_ARCHIVE_DIR=/compyfs/OLD_PERF
PROJ_SPACE_TAG=all

archive_mode=${1:-}
if [[ $# -gt 1 || ( $# -eq 1 && $1 != --check && $1 != --dry-run ) ]]; then
    echo "Usage: $0 [--check | --dry-run]" >&2
    exit 2
fi

host=$(hostname)
if [[ $host != compy* || ! -x /usr/bin/squeue ]]; then
    echo "Run on a Compy host with /usr/bin/squeue available to the archive processor." >&2
    exit 1
fi

command -v perl >/dev/null || { echo "Perl is required." >&2; exit 1; }
for required_file in "$script_dir/pace_archive.sh" "$archive_processor"; do
    if [[ ! -r $required_file ]]; then
        echo "Cannot read $required_file" >&2
        exit 1
    fi
done

if [[ $archive_mode != --dry-run ]]; then
    if [[ ${PACE_PYTHON:-} != /* || ! -f $PACE_PYTHON || ! -x $PACE_PYTHON ]]; then
        echo "Set PACE_PYTHON to the absolute path of an executable Python 3 interpreter." >&2
        exit 1
    fi
    if ! "$PACE_PYTHON" -c 'import sys, requests; sys.exit(sys.version_info[0] != 3)'; then
        echo "PACE_PYTHON must run Python 3 with requests installed: $PACE_PYTHON" >&2
        exit 1
    fi
    if [[ ! -r $pace_uploader ]]; then
        echo "Cannot read $pace_uploader" >&2
        exit 1
    fi
    if [[ ! -f "$HOME/.pacecc" || ! -r "$HOME/.pacecc" ]]; then
        echo "A readable ~/.pacecc is required for unattended uploads." >&2
        exit 1
    fi
fi

if [[ $archive_mode == --check ]]; then
    echo "PACE cron prerequisites passed; no archive access or upload attempted."
    exit 0
fi

source "$script_dir/pace_archive.sh"
