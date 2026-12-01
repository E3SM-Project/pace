# Purpose: Automate performance data upload to PACE
# Author: Sarat Sreepathi (sarat@ornl.gov)
# Adapted from E3SM-Project/E3SM_test_scripts/util/pace_archive.sh
# Source from the machine wrapper after prerequisite checks, with errexit and pipefail enabled.

_pace_log() {
    local level=$1
    shift
    printf '%s %s %s%s\n' "$(date -u '+%FT%TZ')" "$level" "${archive_mode:+DRY RUN: }" "$*" >&2
}

_pace_stage() {
    local stage=$1 start=$SECONDS parent=$$ heartbeat status
    shift
    _pace_log INFO "$stage: started"
    (
        timer=
        trap 'if [[ -n $timer ]]; then kill "$timer" 2>/dev/null; fi; exit 0' TERM
        while kill -0 "$parent" 2>/dev/null; do
            sleep 60 &
            timer=$!
            wait "$timer"
            kill -0 "$parent" 2>/dev/null || break
            _pace_log INFO "$stage: still running ($((SECONDS - start))s elapsed)"
        done
    ) >&2 &
    heartbeat=$!

    if "$@"; then status=0; else status=$?; fi
    kill "$heartbeat" 2>/dev/null || :
    wait "$heartbeat" 2>/dev/null || :

    if (( status != 0 )); then
        _pace_log ERROR "$stage: failed (exit $status, $((SECONDS - start))s elapsed)"
    else
        _pace_log INFO "$stage: finished ($((SECONDS - start))s elapsed)"
    fi
    return "$status"
}

_pace_preview_sizes() {
    find . -type f -size +50M -printf '%s\n' |
        awk '{ bytes += $1 } END { printf "%d %s, %.0f bytes\n", NR, (NR == 1 ? "file" : "files"), bytes }'
}

_pace_report() {
    local report=$1
    shift
    "$@" > "$report"
}

_pace_prepare_batch() {
    _pace_report "$processor_log" perl "$archive_processor" --timestamp "$curdate" &&
        mv -- "$processor_log" large-files-removed.txt "$snapshot/"
}

_pace_upload() (
    cd -- "$snapshot" && "$PACE_PYTHON" -u "$pace_uploader" --perf-archive .
)

: "${PERF_ARCHIVE_DIR:?}" "${OLD_PERF_ARCHIVE_DIR:?}" "${archive_processor:?}"
run_start=$SECONDS
_pace_stage 'Open staging directory' cd -- "$PERF_ARCHIVE_DIR"

curdate=$(date '+%Y_%m_%d_%H_%M_%S')
curmonth=${curdate:0:4}-${curdate:5:2}
old_month="$OLD_PERF_ARCHIVE_DIR/$curmonth"
snapshot="performance_archive_${CIME_MACHINE}_${PROJ_SPACE_TAG}_${curdate}"
processor_log="e3sm_perf_archive_${CIME_MACHINE}_${curdate}_out.txt"

if [[ $archive_mode == --dry-run ]]; then
    if sizes=$(_pace_stage 'Scan for files over 50 MiB' _pace_preview_sizes); then
        _pace_log INFO "Would delete: $sizes"
    else
        status=$?
        _pace_log ERROR "Partial cleanup count: $sizes; eligibility scan did not run."
        exit "$status"
    fi
    if _pace_stage 'Check run eligibility before cleanup' perl "$archive_processor" --timestamp "$curdate" --dry-run; then
        _pace_log INFO "Planned local archive: $old_month/$snapshot"
    else
        status=$?
        _pace_log ERROR 'Eligibility preview incomplete; no batch was created.'
        exit "$status"
    fi
    _pace_log INFO "Preview finished ($((SECONDS - run_start))s elapsed). No files changed; authentication and upload not tested."
    return 0
fi

# Allow group write permission for generated files.
umask 002
mkdir -p -- "$old_month"
if [[ ! -w $old_month || ! -x $old_month ]]; then
    _pace_log ERROR "Cannot write snapshots to $old_month"
    exit 1
fi

# The performance archive should not contain files larger than 50 MiB.
if _pace_stage 'List files over 50 MiB' _pace_report large-files-removed.txt find . -type f -size +50M -exec ls -lh {} +; then
    _pace_log INFO 'Large file listing saved to large-files-removed.txt'
else
    status=$?
    _pace_log ERROR 'Listing is incomplete; deletion, processing, and upload did not run.'
    exit "$status"
fi
_pace_stage 'Delete files over 50 MiB' find . -type f -size +50M -exec rm {} +
_pace_stage "Prepare batch $snapshot (details: $processor_log)" _pace_prepare_batch
if _pace_stage 'Upload and parse batch' _pace_upload; then
    _pace_stage 'Move batch to the local archive' mv -- "$snapshot" "$old_month/"
else
    status=$?
    _pace_log ERROR "Batch left in staging for review: $PERF_ARCHIVE_DIR/$snapshot"
    exit "$status"
fi

_pace_log INFO "Archive job finished ($((SECONDS - run_start))s elapsed): $old_month/$snapshot"
