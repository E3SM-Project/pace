#!/bin/bash
# Purpose: Automate performance data upload to PACE
# Author: Sarat Sreepathi (sarat@ornl.gov)
# Adapted from E3SM-Project/E3SM_test_scripts/jenkins/compy_pace.sh

set -e

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
archive_processor="$script_dir/e3sm_perf_archive.perl"
pace_uploader="$script_dir/../../client/pace-upload3"
CIME_MACHINE=compy
PERF_ARCHIVE_DIR=/compyfs/performance_archive
OLD_PERF_ARCHIVE_DIR=/compyfs/OLD_PERF
PROJ_SPACE_TAG=all

if [[ $# -gt 1 || ( $# -eq 1 && $1 != --check ) ]]; then
    echo "Usage: $0 [--check]" >&2
    exit 2
fi

host=$(hostname)
if [[ $host != compy* || ! -x /usr/bin/squeue ]]; then
    echo "Run on a Compy host with /usr/bin/squeue available to the archive processor." >&2
    exit 1
fi

# Cron does not normally initialize the module command.
if ! type module >/dev/null 2>&1; then
    if [[ -r /etc/profile.d/modules.sh ]]; then
        source /etc/profile.d/modules.sh
    elif [[ -r /etc/profile.d/lmod.sh ]]; then
        source /etc/profile.d/lmod.sh
    else
        echo "Cannot initialize environment modules; verify the Compy module setup." >&2
        exit 1
    fi
fi
module load python/anaconda3-2020.02

command -v perl >/dev/null || { echo "Perl is required." >&2; exit 1; }
python3 -c 'import requests'
for required_file in "$script_dir/pace_archive.sh" "$archive_processor" "$pace_uploader"; do
    if [[ ! -r $required_file ]]; then
        echo "Cannot read $required_file" >&2
        exit 1
    fi
done
if [[ ! -f "$HOME/.pacecc" || ! -r "$HOME/.pacecc" ]]; then
    echo "A readable ~/.pacecc is required for unattended uploads." >&2
    exit 1
fi

if [[ ${1:-} == --check ]]; then
    echo "PACE cron prerequisites passed; no archive access or upload attempted."
    exit 0
fi

source "$script_dir/pace_archive.sh"
