# Scheduled PACE archive uploads

Run these steps as the account that will own the job. Confirm paths and permissions against the [site reference](https://e3sm.atlassian.net/wiki/spaces/EPG/pages/5477335106/PACE+Collection+and+Upload+Reference#Machine-Specific-Processing%2FUploading-Table); the examples are not complete crontabs.

| Site | Scheduler | Example |
| --- | --- | --- |
| PNNL Compy | `crontab` | [Compy](../../portal/utils/compy-crontab.txt) |
| NERSC Perlmutter | `scrontab` | [NERSC](../../portal/utils/nersc-scrontab.txt) · [site guide](https://docs.nersc.gov/jobs/workflow/scrontab/) |
| OLCF Frontier | `crontab` | [OLCF](../../portal/utils/olcf-crontab.txt) |

## 1. Set up credentials

Create a [classic GitHub personal access token](https://github.com/settings/tokens/new) with **all scopes unchecked**. The uploader only reads your GitHub login via [`GET /user`](https://docs.github.com/en/rest/users/users#get-the-authenticated-user); PACE checks upload access separately. Set an expiration and a renewal reminder.

Store the token in `~/.pacecc` in the scheduler account’s home directory:

```sh
(umask 077; touch "$HOME/.pacecc")
chmod 600 "$HOME/.pacecc"
nano "$HOME/.pacecc"
```

Add or update this section in the editor. Keep the token out of shell commands, crontabs, and logs.

```ini
[GITHUB]
username = YOUR_GITHUB_USERNAME
token = YOUR_GITHUB_TOKEN
```

## 2. Run preflight

Check the deployed script, interpreter, dependencies, and log path under the scheduler’s environment **without running the archive job**. The `--check` flag below is specific to Compy.

### PNNL Compy

On the host that will run cron, use an approved directory outside `/compyfs/performance_archive`. Make sure only trusted operators can write to the operations directory, checkout, and logs.

```sh
mkdir -p /compyfs/pace_operations/logs
git clone https://github.com/E3SM-Project/pace.git /compyfs/pace_operations/pace
```

If already cloned on `master`, run `git -C /compyfs/pace_operations/pace pull --ff-only origin master` instead of cloning.

Set `PACE_PYTHON` to an absolute Python 3 path with `requests` installed. Try `/usr/bin/python3` or use your own environment’s `bin/python`; the wrapper does not load modules or activate environments. It also needs Perl and `/usr/bin/squeue`. Live uploads need HTTPS access to GitHub and PACE.

```sh
PACE_PYTHON=/usr/bin/python3
env -i HOME="$HOME" PATH=/usr/bin:/bin PACE_PYTHON="$PACE_PYTHON" /compyfs/pace_operations/pace/portal/utils/compy_pace.sh --check
test -x /usr/bin/flock
logs=/compyfs/pace_operations/logs
test -w "$logs" && test -x "$logs"
test ! -e "$logs/compy-pace.log" || test -w "$logs/compy-pace.log"
```

`--check` does not touch the archive, upload, or validate the token. Run the checks one at a time; `test` is silent and returns nonzero on failure.

To preview the job, run:

```sh
/compyfs/pace_operations/pace/portal/utils/compy_pace.sh --dry-run
```

Dry run checks run eligibility in staging, queries Slurm as needed, and prints the planned destination. It uses the same eligibility rules as the live job but does not test upload. It creates no files or lock and does not contact GitHub or PACE. Don’t run it alongside a live job.

## 3. Enable the schedule after approval

1. Confirm the timezone and rule out duplicate jobs in Jenkins and other schedulers. On Compy, record the cron host, check for jobs on other hosts, and confirm the former Jenkins midnight timezone. Review archive permissions and side effects with the operator: the job groups eligible completed or failed runs into a snapshot and moves it under `/compyfs/OLD_PERF` after processing. The uploader packages the full contents of each selected experiment. Compy no longer deletes oversized files, so uploads can be larger.
2. Back up and review your schedule. If `-l` reports no schedule, confirm there is nothing to back up; resolve other errors before editing.

   ```sh
   scheduler=crontab  # Use scrontab on NERSC.
   backup=$(mktemp "$HOME/$scheduler.pace.XXXXXX") && "$scheduler" -l > "$backup" && printf 'Backup: %s\n' "$backup"
   ```

3. Use `"$scheduler" -e` to merge only the PACE entry and its job-specific options, then verify with `"$scheduler" -l`. Passing a file to either scheduler replaces the account’s entire schedule.
   - **Compy:** Follow the walkthrough below.
   - **NERSC:** Perlmutter uses UTC. Keep the `#SCRON` directives with the job line and check the Slurm account, time limit, and log path.

### Compy: add only the PACE job

1. On the approved Compy host, after preflight passes and you’ve backed up your schedule, open your personal crontab in Nano. Leave SimBoard’s separate crontab alone.

   ```sh
   VISUAL=nano EDITOR=nano crontab -e
   ```

2. Leave unrelated entries unchanged. If a PACE entry already exists, update it rather than adding a duplicate. Otherwise, paste the example below as **one line** at the end, without a leading `#`. Use `0 0` only if midnight in the crontab’s timezone is the confirmed schedule, and use the `PACE_PYTHON` path that passed preflight.

   ```cron
   0 0 * * * PACE_PYTHON=/usr/bin/python3 /usr/bin/flock -n /compyfs/pace_operations/logs/compy-pace.lock /compyfs/pace_operations/pace/portal/utils/compy_pace.sh >> /compyfs/pace_operations/logs/compy-pace.log 2>&1
   ```

3. In Nano, press **Ctrl+O**, **Enter**, then **Ctrl+X**. Run `crontab -l` and check that the previous entries are still there and the PACE job appears exactly once. Use the same `flock` command for approved manual runs on that host.

## 4. Verify the first run

On Compy, watch the UTC stage updates with `tail -n 30 -F /compyfs/pace_operations/logs/compy-pace.log`. Long stages log a heartbeat each minute. If `Prepare batch` fails, check the processor log named on the stage’s start line. Upload does not start.

A run with no eligible experiments reports `nothing uploaded`. After PACE accepts and parses a batch, check the upload report and confirm the expected experiments appear in [PACE](https://pace.ornl.gov/).

Before the first live run, check free staging space for a temporary copy and ZIP, and available memory for the buffered upload. PACE limits the entire upload request to 16 GiB, including form overhead. Dry run does not estimate upload size.

If packaging, transfer, or parsing fails, Compy leaves the batch in staging. A packaging failure can leave temporary copies or a partial ZIP. Cron does not retry stranded batches. Before an approved manual retry, check what PACE received and use a clean copy without leftover `pace-exps-*` copies or ZIP files.
