# Purpose: Automate performance data upload to PACE
# Author: Sarat Sreepathi (sarat@ornl.gov)
# Adapted from E3SM-Project/E3SM_test_scripts/util/pace_archive.sh
# Source from the machine wrapper after prerequisite checks, with errexit enabled.

# Allow group write permission for generated files.
umask 002

echo "Begin PACE archiving."
cd -- "$PERF_ARCHIVE_DIR"

curdate=$(date '+%Y_%m_%d_%H_%M_%S')
curmonth=${curdate:0:4}-${curdate:5:2}
old_month="$OLD_PERF_ARCHIVE_DIR/$curmonth"
mkdir -p -- "$old_month"
if [[ ! -w $old_month || ! -x $old_month ]]; then
    echo "Cannot write snapshots to $old_month" >&2
    exit 1
fi

# Performance archives should not contain large files (empirical threshold of 50 MiB).
echo "Large file list:"
find . -type f -size +50M -exec ls -lh {} + > large-files-removed.txt
find . -type f -size +50M -exec rm {} +

snapshot="performance_archive_${CIME_MACHINE}_${PROJ_SPACE_TAG}_${curdate}"
processor_log="e3sm_perf_archive_${CIME_MACHINE}_${curdate}_out.txt"
perl "$archive_processor" --timestamp "$curdate" > "$processor_log"
mv -- "$processor_log" large-files-removed.txt "$snapshot/"
# Keep uploader reports and temporary files out of the active archive's top level.
(
    cd -- "$snapshot"
    "$PACE_PYTHON" "$pace_uploader" --perf-archive .
)
mv -- "$snapshot" "$old_month/"

echo "Completed PACE archiving."
