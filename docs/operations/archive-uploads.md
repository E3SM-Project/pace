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

## 3. Enable the schedule after approval

1. Confirm the timezone and rule out duplicate jobs in Jenkins and other schedulers. On Compy, record the cron host, check for jobs on other hosts, and confirm the former Jenkins midnight timezone. Review archive permissions and side effects with the operator: the job deletes files over 50 MiB, groups completed or failed jobs into a snapshot, and moves it under `/compyfs/OLD_PERF`.
2. Back up and review your schedule. If `-l` reports no schedule, confirm there is nothing to back up; resolve other errors before editing.

   ```sh
   scheduler=crontab  # Use scrontab on NERSC.
   backup=$(mktemp "$HOME/$scheduler.pace.XXXXXX") && "$scheduler" -l > "$backup" && printf 'Backup: %s\n' "$backup"
   ```

3. Use `"$scheduler" -e` to merge only the PACE entry and its job-specific options, then verify with `"$scheduler" -l`. Passing a file to either scheduler replaces the account’s entire schedule.
   - **Compy:** Use your personal crontab, not SimBoard’s. Uncomment the job line only after confirming the schedule, and use the same `PACE_PYTHON` that passed preflight. Use the example’s `flock` command for approved manual runs on the same host.
   - **NERSC:** Perlmutter uses UTC. Keep the `#SCRON` directives with the job line and check the Slurm account, time limit, and log path.

## 4. Verify the first run

Check the job log and upload report, then confirm the expected experiments appear in [PACE](https://pace.ornl.gov/). The uploader can exit successfully even if parsing failed or there was no new data.

On Compy, run `tail -n 100 /compyfs/pace_operations/logs/compy-pace.log`. If the upload failed, locate the batch in the active or old archive. Cron does not retry stranded batches. Before an approved manual retry, check what PACE received and use a clean copy without any leftover `pace-exps-*` temporary copies or ZIP files.
