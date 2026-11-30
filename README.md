Performance Analytics for Computational Experiments (PACE)
================================================================================

Understanding computational performance of a complex coupled model like the 
Energy Exascale Earth System Model (E3SM) poses a singular challenge to domain 
and computational scientists. Toward that goal, we developed 
PACE (Performance Analytics for Computational Experiments) , 
a web-enabled framework to summarize performance data collected from E3SM 
experiments to derive insights and present them through a web portal.

The primary goal of PACE is to serve as a central hub of performance data 
to provide an executive summary of E3SM experiments' performance.

Documentation
--------------------------------------------------------------------------------

https://pace-docs.readthedocs.io

PNNL Compy archive upload
--------------------------------------------------------------------------------

See the [machine-specific upload reference](https://e3sm.atlassian.net/wiki/spaces/EPG/pages/5477335106/PACE+Collection+and+Upload+Reference#Machine-Specific-Processing%2FUploading-Table).

1. On the Compy host that will run cron, sign in as the cron account and set up the checkout and log directory. Both are outside `/compyfs/performance_archive`, where the job runs cleanup.

   ```sh
   mkdir -p /compyfs/pace_operations/logs
   git clone https://github.com/E3SM-Project/pace.git /compyfs/pace_operations/pace
   ```

   If PACE is already cloned on `master`, update it with `git -C /compyfs/pace_operations/pace pull --ff-only origin master` instead.

2. Choose an absolute path to a Python 3 interpreter with `requests` installed, such as the `bin/python` in your own virtual or Conda environment. Use the interpreter path itself, not a shell alias or `conda activate`. The wrapper does not load modules; the interpreter must work without interactive shell setup. The job also needs Perl, `/usr/bin/squeue`, and a private, readable `~/.pacecc` (mode `600`) for a PACE-authorized account. It uses the checked-in processor and uploader. The uploader needs HTTPS access to GitHub and PACE on a live run.

3. Check the environment with a minimal cron-like `PATH`. This checks local prerequisites without entering the archive, running the processor, or contacting PACE. Make sure any existing log file is writable too.

   ```sh
   PACE_PYTHON="$HOME/.venvs/pace/bin/python" # Replace with your interpreter path.
   env -i HOME="$HOME" PATH=/usr/bin:/bin PACE_PYTHON="$PACE_PYTHON" \
     /compyfs/pace_operations/pace/portal/utils/compy_pace.sh --check
   test -x /usr/bin/flock
   test -w /compyfs/pace_operations/logs && test -x /compyfs/pace_operations/logs
   test ! -e /compyfs/pace_operations/logs/compy-pace.log || \
     test -w /compyfs/pace_operations/logs/compy-pace.log
   ```

4. Before enabling the job, confirm the historical Jenkins midnight timezone and check Jenkins and other schedulers for a duplicate. Review the archive side effects: the helper recursively deletes files over 50 MiB, the Perl processor moves completed or failed jobs into a timestamped snapshot, and the helper moves that snapshot to a monthly directory under `/compyfs/OLD_PERF` after invoking the uploader. Confirm the cron account has the necessary archive permissions.

5. After operator approval, back up your personal Compy crontab and review the saved entries before editing. If `crontab -l` reports no crontab, confirm there is nothing to back up.

   ```sh
   backup=$(mktemp "$HOME/crontab.compy.XXXXXX") && crontab -l > "$backup" && printf 'Backup: %s\n' "$backup"
   ```

   Use `crontab -e` to merge the entry from [`portal/utils/compy-crontab.txt`](portal/utils/compy-crontab.txt) at the confirmed schedule. Set `PACE_PYTHON` in that entry to the same path used in preflight. `crontab <file>` replaces the entire account crontab; do not install the example as-is. Leave SimBoard’s separate crontab alone. Use the same `flock` command for approved manual runs so they cannot overlap cron on that host.

6. After the first approved run, check `/compyfs/pace_operations/logs/compy-pace.log` and confirm that a new Compy snapshot appears in PACE. Monitor the log: the uploader can exit successfully even if parsing failed or there was no new data. On failure, review the log, the deletion report, and any `performance_archive_compy_all_*` snapshot left in the active archive before retrying. Later runs skip those snapshots; confirm whether PACE received the data before re-uploading one.

Citation
--------------------------------------------------------------------------------
Please cite the PACE software using the following. 

DOI: https://doi.org/10.11578/dc.20230509.1

Chicago
```
Sreepathi, Sarat, KC, Gaurab, Mitchell, Zachary, and Kim, Youngsung. "Performance Analytics for Computational Experiments (PACE)." Computer software. 2023. https://github.com/E3SM-Project/pace. https://doi.org/10.11578/dc.20230509.1.
```
For your convenience, the following BibTeX entry is provided.

```
@misc{pace,
title = {{Performance Analytics for Computational Experiments (PACE)}},
author = {Sreepathi, Sarat and KC, Gaurab and Mitchell, Zachary and Kim, Youngsung},
abstractNote = {Performance Analytics for Computational Experiments (PACE) is an end-to-end performance monitoring infrastructure to summarize performance data collected from Department of Energy’s (DOE) climate model experiments to derive insights and present them through a web portal. PACE automatically captures provenance/timing data from simulations run on DOE supercomputers.},
doi = {10.11578/dc.20230509.1},
url = {https://doi.org/10.11578/dc.20230509.1},
howpublished = {[Computer Software] \url{https://doi.org/10.11578/dc.20230509.1}},
year = {2023},
month = {mar}
}
```
