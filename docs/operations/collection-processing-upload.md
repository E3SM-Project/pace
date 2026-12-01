# How PACE collects, processes, and uploads data

Scheduled uploads turn staged E3SM runs into a batch for PACE and keep a processed copy on the site filesystem.

```mermaid
flowchart TD
    subgraph runs["E3SM runs by users"]
        hooks["E3SM run hooks"] -->|Write timing and provenance| staging["Performance staging directory<br/>performance_archive"]
    end

    subgraph job["PACE scheduled upload job · cron or Slurm scrontab"]
        processor["Site archive processor"] -->|Group eligible runs| batch["Timestamped batch"]
        batch --> uploader["Python 3 uploader"]
    end

    subgraph pace["PACE service"]
        server["Parse uploaded data"] --> portal["Show experiments in the PACE portal"]
    end

    subgraph storage["Site filesystem · local retention"]
        archive["Performance archive directory<br/>OLD_PERF / YYYY-MM"]
    end

    staging -->|Read staged runs| processor
    uploader -->|Send batch| server
    job -->|Wrapper moves local batch and logs after upload step| archive
```

## 1. Collect run data

[E3SM’s run hooks](https://github.com/E3SM-Project/E3SM/blob/master/cime_config/customize/provenance.py) archive data when `SAVE_TIMING` is enabled, `SAVE_TIMING_DIR` exists, and the run’s project matches `SAVE_TIMING_DIR_PROJECTS`. The [machine configuration](https://github.com/E3SM-Project/E3SM/blob/master/cime_config/machines/config_machines.xml) sets site defaults. The project setting accepts comma-separated patterns; `.*` matches all projects, and an empty setting allows none.

- **Active archive (`PERF_ARCHIVE_DIR`):** Before the run, E3SM writes provenance to `<SAVE_TIMING_DIR>/performance_archive/<user>/<case>/<LID>`. After the run, it adds timing data and logs if that directory still exists. A staged entry can be incomplete.
- **Processed archive (`OLD_PERF_ARCHIVE_DIR`):** Holds batches grouped by month (`YYYY-MM`), usually under `<SAVE_TIMING_DIR>/OLD_PERF`. SimBoard should scan this archive, not active staging. Review retention as it grows.

## 2. Process the active archive

A site-specific job selects eligible executions and moves them into a timestamped batch. The checked-in NERSC and OLCF wrappers remove files over 50 MiB from the active archive and list them in `large-files-removed.txt`. Compy does not perform this cleanup. Review the deployed script before running it; it may differ from the examples below.

| Workflow | How it selects and groups executions |
| --- | --- |
| [Python processor](../../portal/utils/pace-process-perf-archive.py) (NERSC Perlmutter, OLCF Frontier) | Uses Slurm `sacct`. Leaves `PENDING`, `RESIZING`, `RUNNING`, and `REQUEUED` in place. Other statuses, including `UNKNOWN` and `FAILED`, are eligible. Groups data under `performance_archive_<timestamp>/<status>/<user>/<case>/`. |
| [Perl processor](../../portal/utils/e3sm_perf_archive.perl) (PNNL Compy, LCRC Chrysalis) | Looks for `CaseStatus.<execution>.gz` and checks that readable regular files have `.gz` names. Otherwise, checks the scheduler; on Compy and Chrysalis, empty `squeue` output or an invalid job ID makes the execution eligible. Moves eligible jobs for the local machine, preserving the user/case/execution layout. |

**Archived does not mean successful.** Both processors can move failed runs. Neither checks for a `case.run` success entry.

## 3. Upload and verify

The wrapper calls the [Python 3 uploader](../../client/pace-upload3) on the batch, keeps the logs with it, and moves the batch into `OLD_PERF_ARCHIVE_DIR/YYYY-MM`. A moved batch does not prove the upload or server-side parsing succeeded. Check the upload report and confirm the expected experiments appear in [PACE](https://pace.ornl.gov/).

- **Scheduled:** Follow the [operations runbook](archive-uploads.md) for `~/.pacecc`, preflight, and scheduling.
- **Manual:** [Set up `~/.pacecc`](archive-uploads.md#1-set-up-credentials) first. From a writable scratch directory, use Python 3 with `requests` installed. Point the uploader at your own experiment batch, not the shared active archive.

  ```sh
  python3 /path/to/pace/client/pace-upload3 --perf-archive /path/to/your/experiment-batch
  ```
