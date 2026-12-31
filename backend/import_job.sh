#!/usr/bin/env bash
# The owb-import cron job (render.yaml): bring the database in step with the
# content/ it was deployed with. This used to be owb-api's pre-deploy, where
# it ran up to 25 of Render's 30 allowed minutes on every deploy, billed as
# pipeline minutes, and each new language added about a minute.
#
# Load any missing source texts, import the content/ files that changed and
# update the search entries that changed, then email the super admins if the
# import failed or left work (send_alerts), measure each language's content
# checks (precompute_checks) and fill the admin's counts (warm_admin).
# import_content stops starting files after BUDGET, search languages after
# SEARCH_BUDGET and writes nothing after the deadline; what is left waits for
# the next run, which starts where this one stopped. The deadline stays under the hourly schedule.
set -u
cd "$(dirname "$0")/.."

BUDGET=${OWB_IMPORT_BUDGET:-1800}
SEARCH_BUDGET=${OWB_IMPORT_SEARCH_BUDGET:-2700}
END=$(( $(date +%s) + ${OWB_IMPORT_DEADLINE:-3000} ))

# owb-api's pre-deploy applies migrations. Until it has, this job's code may
# expect tables the database doesn't have yet: skip this run.
if ! python backend/manage.py migrate --check >/dev/null 2>&1; then
  echo "Migrations not applied yet (owb-api applies them when it deploys); nothing imported this run."
  exit 0
fi

python backend/manage.py import_texts --missing || exit $?
python backend/manage.py import_content --if-texts-loaded --budget "$BUDGET" \
  --search-budget "$SEARCH_BUDGET" --deadline "$END" --separate-processes
status=$?
# Every review layer's approvals compared with what the import left, here
# rather than in the first reviewer's page. Never fails the job.
python backend/manage.py refresh_reviews || true
python backend/manage.py send_alerts
# Fix requests settled on GitHub since: readers told of merged changes, and
# messages whose fix was declined back in the inbox with a reply drafted.
# A declined fix causes no deploy, so this can't wait for one. Says so and
# stops without OWB_GITHUB_TOKEN; never fails the job.
python backend/manage.py sync_fixes || true
# Once a day, how often each chapter is read (Cloudflare Web Analytics), for
# the review queue's "most read first" order (staff/reads.py). Never fails
# the job; does nothing without the CF_* settings.
if [ "$(date -u +%H)" = "03" ]; then
  python backend/manage.py fetch_chapter_reads || true
fi
# Each reading language's content checks, measured and kept in the database
# (staff/checks.py), so the admin's Checks page opens on them rather than
# measuring for 10-15 seconds a language. Only languages whose content
# changed are measured (about 3-4 minutes when all have); warm_admin then
# finds them kept. Never fails the job.
python backend/manage.py precompute_checks --deadline "$END" || true
# The admin's slow pages (coverage, key terms, consistency, the review
# queues) opened once, so the first person in after an import doesn't wait
# for every count; quick when nothing changed. Never fails the job.
python backend/manage.py warm_admin --deadline "$END" || true
# The searches readers make most, asked ahead of them (translation/search.py
# keeps the answers): on this database a first search for a common word takes
# seconds. Up to ten minutes a run after entries changed, seconds otherwise.
# Never fails the job.
python backend/manage.py warm_search --budget 600 --deadline "$END" || true
exit $status
